#!/usr/bin/env python3
"""Валидация ответов ИИ (DeepSeek) по эталонам задач сборников Демидовой и Ященко.

Скрипт загружает задачи из bot.db (таблица book_tasks), для каждой с эталонным
ответом вызывает services.llm.generate_solution_body, извлекает «Итоговый ответ»
и сравнивает с эталоном через database.answers_match (учитывает запятую/точку,
минусы, перечисления цифр).

Примеры:
  # Пробный прогон (1 задача)
  python scripts/validate_ai_book_answers.py --limit 1

  # Только Демидова 2026, варианты 12–14, часть 1
  python scripts/validate_ai_book_answers.py \\
    --author demidova --year 2026 --variants 12,13,14 --part1-only

  # Ященко 2025, с паузой и сохранением прогресса
  python scripts/validate_ai_book_answers.py \\
    --author yashchenko --year 2025 --sleep 0.5 \\
    --output data/books/ai_answer_mismatches.json

  # Продолжить прерванный прогон
  python scripts/validate_ai_book_answers.py --resume
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env")

from database import (  # noqa: E402
    BookAuthor,
    BookTask,
    Database,
    answers_match,
    book_task_public_id,
    format_fipi_answer,
)
from services.llm import (  # noqa: E402
    LLMNotConfiguredError,
    LLMServiceError,
    extract_final_answer,
    generate_solution_body,
    html_to_plain_text,
)

DEFAULT_OUTPUT = ROOT / "data" / "books" / "ai_answer_mismatches.json"
DEFAULT_CHECKPOINT = ROOT / "data" / "books" / ".ai_answer_validation_checkpoint.json"


@dataclass
class TaskRef:
    id: int
    public_id: int
    author: str
    year: int
    variant: int
    task_number: int
    subject: str
    answer: str
    content_html: str


@dataclass
class Mismatch:
    id: int
    public_id: int
    author: str
    year: int
    variant: int
    task_number: int
    subject: str
    reference_answer: str
    ai_answer: str | None
    match: bool
    reason: str
    task_text_preview: str
    ai_solution_preview: str | None = None
    checked_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


def _parse_int_list(raw: str | None) -> list[int] | None:
    if not raw:
        return None
    values: list[int] = []
    for chunk in raw.replace(";", ",").split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "-" in chunk:
            start_s, end_s = chunk.split("-", 1)
            start, end = int(start_s), int(end_s)
            values.extend(range(start, end + 1))
        else:
            values.append(int(chunk))
    return values


def _topic_name(task: TaskRef) -> str:
    author = "Демидова" if task.author == BookAuthor.DEMIDOVA.value else "Ященко"
    subject = "физика" if task.subject == "physics" else "математика"
    return (
        f"{author} {task.year} ({subject}), "
        f"вариант {task.variant}, задание {task.task_number}"
    )


def _preview(text: str, limit: int = 240) -> str:
    compact = " ".join((text or "").split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 1] + "…"


async def load_tasks(
    db: Database,
    *,
    authors: list[BookAuthor] | None,
    years: list[int] | None,
    variants: list[int] | None,
    task_numbers: list[int] | None,
    part1_only: bool,
    require_answer: bool,
) -> list[TaskRef]:
    query = select(BookTask).order_by(
        BookTask.book_author,
        BookTask.book_year,
        BookTask.variant_number,
        BookTask.task_number,
    )
    if authors:
        query = query.where(BookTask.book_author.in_(authors))
    if years:
        query = query.where(BookTask.book_year.in_(years))
    if variants:
        query = query.where(BookTask.variant_number.in_(variants))
    if task_numbers:
        query = query.where(BookTask.task_number.in_(task_numbers))
    if part1_only:
        query = query.where(BookTask.task_number <= 20)

    tasks: list[TaskRef] = []
    async for session in db.get_session():
        rows = (await session.execute(query)).scalars().all()
        for row in rows:
            answer = (row.answer or "").strip()
            if require_answer and not answer:
                continue
            tasks.append(
                TaskRef(
                    id=int(row.id),
                    public_id=book_task_public_id(int(row.id)),
                    author=row.book_author.value,
                    year=int(row.book_year),
                    variant=int(row.variant_number),
                    task_number=int(row.task_number),
                    subject=row.subject.value,
                    answer=answer,
                    content_html=row.content_html or "",
                )
            )
    return tasks


def load_checkpoint(path: Path) -> dict:
    if not path.exists():
        return {"checked_ids": [], "mismatches": [], "errors": [], "stats": {}}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"checked_ids": [], "mismatches": [], "errors": [], "stats": {}}


def save_checkpoint(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def validate_one(task: TaskRef, *, save_solution_preview: bool) -> Mismatch | dict:
    """Returns Mismatch on fail/error-ish mismatch, or success dict."""
    text = html_to_plain_text(task.content_html)
    if not text.strip():
        return Mismatch(
            id=task.id,
            public_id=task.public_id,
            author=task.author,
            year=task.year,
            variant=task.variant,
            task_number=task.task_number,
            subject=task.subject,
            reference_answer=task.answer,
            ai_answer=None,
            match=False,
            reason="empty_task_text",
            task_text_preview="",
        )

    try:
        solution = generate_solution_body(text, _topic_name(task))
    except LLMNotConfiguredError:
        raise
    except LLMServiceError as exc:
        return Mismatch(
            id=task.id,
            public_id=task.public_id,
            author=task.author,
            year=task.year,
            variant=task.variant,
            task_number=task.task_number,
            subject=task.subject,
            reference_answer=task.answer,
            ai_answer=None,
            match=False,
            reason=f"llm_error: {exc}",
            task_text_preview=_preview(text),
        )

    ai_answer = extract_final_answer(solution)
    if not ai_answer:
        return Mismatch(
            id=task.id,
            public_id=task.public_id,
            author=task.author,
            year=task.year,
            variant=task.variant,
            task_number=task.task_number,
            subject=task.subject,
            reference_answer=task.answer,
            ai_answer=None,
            match=False,
            reason="no_final_answer_parsed",
            task_text_preview=_preview(text),
            ai_solution_preview=_preview(solution, 400) if save_solution_preview else None,
        )

    matched = answers_match(ai_answer, task.answer)
    if matched:
        return {
            "id": task.id,
            "match": True,
            "ai_answer": ai_answer,
            "reference_answer": task.answer,
        }

    return Mismatch(
        id=task.id,
        public_id=task.public_id,
        author=task.author,
        year=task.year,
        variant=task.variant,
        task_number=task.task_number,
        subject=task.subject,
        reference_answer=format_fipi_answer(task.answer) or task.answer,
        ai_answer=ai_answer,
        match=False,
        reason="answer_mismatch",
        task_text_preview=_preview(text),
        ai_solution_preview=_preview(solution, 400) if save_solution_preview else None,
    )


def write_report(path: Path, *, mismatches: list[dict], stats: dict, meta: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "meta": meta,
        "stats": stats,
        "mismatches": mismatches,
    }
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Валидация ответов ИИ по эталонам book_tasks (Демидова / Ященко)",
    )
    parser.add_argument(
        "--author",
        choices=["demidova", "yashchenko", "all"],
        default="all",
        help="Фильтр по автору сборника (по умолчанию оба)",
    )
    parser.add_argument(
        "--year",
        type=str,
        default=None,
        help="Год(ы), через запятую или диапазон: 2025,2026 или 2025-2026",
    )
    parser.add_argument(
        "--variants",
        type=str,
        default=None,
        help="Номера вариантов: 1,2,12-14",
    )
    parser.add_argument(
        "--tasks",
        type=str,
        default=None,
        help="Номера заданий внутри варианта: 1,2,19-20",
    )
    parser.add_argument(
        "--part1-only",
        action="store_true",
        help="Только задания 1–20 (числовые/кодовые ответы ФИПИ)",
    )
    parser.add_argument("--limit", type=int, default=None, help="Максимум задач в этом запуске")
    parser.add_argument("--offset", type=int, default=0, help="Пропустить первые N задач выборки")
    parser.add_argument(
        "--sleep",
        type=float,
        default=0.3,
        help="Пауза между запросами к LLM (сек)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"JSON с расхождениями (по умолчанию {DEFAULT_OUTPUT})",
    )
    parser.add_argument(
        "--checkpoint",
        type=Path,
        default=DEFAULT_CHECKPOINT,
        help="Файл прогресса для --resume",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Продолжить с чекпоинта (пропустить уже проверенные id)",
    )
    parser.add_argument(
        "--reset-checkpoint",
        action="store_true",
        help="Игнорировать и перезаписать чекпоинт",
    )
    parser.add_argument(
        "--include-solution-preview",
        action="store_true",
        help="Сохранять короткий фрагмент решения ИИ в отчёт о расхождениях",
    )
    parser.add_argument(
        "--include-empty-answers",
        action="store_true",
        help="Не пропускать задачи без эталонного ответа",
    )
    return parser


async def async_main(args: argparse.Namespace) -> int:
    authors: list[BookAuthor] | None
    if args.author == "all":
        authors = [BookAuthor.DEMIDOVA, BookAuthor.YASHCHENKO]
    else:
        authors = [BookAuthor(args.author)]

    years = _parse_int_list(args.year)
    variants = _parse_int_list(args.variants)
    task_numbers = _parse_int_list(args.tasks)

    database_url = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./bot.db")
    db = Database(database_url)

    try:
        tasks = await load_tasks(
            db,
            authors=authors,
            years=years,
            variants=variants,
            task_numbers=task_numbers,
            part1_only=args.part1_only,
            require_answer=not args.include_empty_answers,
        )
    finally:
        await db.close()

    if args.offset:
        tasks = tasks[args.offset :]
    if args.limit is not None:
        tasks = tasks[: args.limit]

    checkpoint = (
        {"checked_ids": [], "mismatches": [], "errors": [], "stats": {}}
        if args.reset_checkpoint or not args.resume
        else load_checkpoint(args.checkpoint)
    )
    checked_ids = {int(x) for x in checkpoint.get("checked_ids") or []}
    mismatches: list[dict] = list(checkpoint.get("mismatches") or [])
    error_rows: list[dict] = list(checkpoint.get("errors") or [])

    pending = [task for task in tasks if task.id not in checked_ids]
    total = len(tasks)
    skipped = total - len(pending)

    print(
        f"Задач в выборке: {total} "
        f"(к проверке: {len(pending)}, уже в чекпоинте: {skipped})"
    )
    if not pending:
        print("Нечего проверять.")
        return 0

    ok_count = int((checkpoint.get("stats") or {}).get("matched", 0))
    fail_count = len(mismatches)
    started = time.time()

    try:
        for index, task in enumerate(pending, start=1):
            label = (
                f"{task.author} {task.year} "
                f"v{task.variant} t{task.task_number} (id={task.id})"
            )
            print(f"[{index}/{len(pending)}] {label} …", flush=True)

            result = validate_one(
                task,
                save_solution_preview=args.include_solution_preview,
            )
            checked_ids.add(task.id)

            if isinstance(result, dict) and result.get("match"):
                ok_count += 1
                print(
                    f"  OK  ИИ={result['ai_answer']!r}  "
                    f"эталон={result['reference_answer']!r}"
                )
            else:
                assert isinstance(result, Mismatch)
                fail_count += 1
                row = asdict(result)
                mismatches.append(row)
                if result.reason.startswith("llm_error"):
                    error_rows.append(row)
                print(
                    f"  FAIL ({result.reason})  "
                    f"ИИ={result.ai_answer!r}  эталон={result.reference_answer!r}"
                )

            stats = {
                "matched": ok_count,
                "mismatched": fail_count,
                "checked": len(checked_ids),
                "selection_total": total,
                "errors": len(error_rows),
            }
            checkpoint = {
                "checked_ids": sorted(checked_ids),
                "mismatches": mismatches,
                "errors": error_rows,
                "stats": stats,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            save_checkpoint(args.checkpoint, checkpoint)
            write_report(
                args.output,
                mismatches=mismatches,
                stats=stats,
                meta={
                    "generated_at": datetime.now(timezone.utc).isoformat(),
                    "filters": {
                        "author": args.author,
                        "year": args.year,
                        "variants": args.variants,
                        "tasks": args.tasks,
                        "part1_only": args.part1_only,
                        "limit": args.limit,
                        "offset": args.offset,
                    },
                },
            )

            if args.sleep > 0 and index < len(pending):
                time.sleep(args.sleep)

    except LLMNotConfiguredError as exc:
        print(f"Ошибка конфигурации LLM: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nПрервано. Прогресс сохранён в чекпоинте.", file=sys.stderr)
        return 130

    elapsed = time.time() - started
    checked_now = len(pending)
    print()
    print("=== Итог ===")
    print(f"Проверено в этом запуске: {checked_now} за {elapsed:.1f} с")
    print(f"Совпало:     {ok_count}")
    print(f"Расхождений: {fail_count}")
    print(f"Ошибок LLM:  {len(error_rows)}")
    print(f"Отчёт:       {args.output}")
    print(f"Чекпоинт:    {args.checkpoint}")
    return 1 if fail_count else 0


def main() -> None:
    args = build_parser().parse_args()
    raise SystemExit(asyncio.run(async_main(args)))


if __name__ == "__main__":
    main()
