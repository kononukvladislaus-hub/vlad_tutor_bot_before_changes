#!/usr/bin/env python3
"""Точечные правки ключей Демидовой + AI-разборы вместо official.

Для перечисленных (variant, task) отключает зависимость от парсера книги:
перезаписывает book_task_solutions как solution_source=ai через generate_solution_body.

Также правит BookTask.answer (и JSON-ключи / books/*.json) по явному списку.

Примеры:
  python scripts/fix_demidova_ai_overrides.py --dry-run
  python scripts/fix_demidova_ai_overrides.py --year 2026 --keys-only
  python scripts/fix_demidova_ai_overrides.py --year 2026 --variants 1-9 --sleep 0.3
  python scripts/fix_demidova_ai_overrides.py --variants 3,5
"""

from __future__ import annotations

import argparse
import importlib
import json
import re
import sys
import time
from pathlib import Path
from types import ModuleType

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env")

from database import (  # noqa: E402
    BookAuthor,
    BookTask,
    BookTaskSolution,
    SessionLocal,
    SolutionSource,
    TaskSubject,
)
from services.llm import (  # noqa: E402
    generate_solution_body,
    normalize_task_content_for_llm,
)

BOOKS_DIR = ROOT / "books"

# Заполняются в main() из модуля года.
YEAR = 2025
KEYS_PATHS: list[Path] = []
AI_SOLUTION_TASKS: dict[int, tuple[int, ...]] = {}
AI_TEXT_REBUILD: dict[int, tuple[int, ...]] = {}
KEY_FIXES: dict[tuple[int, int], str] = {}
TEXT_FIXES: dict[tuple[int, int], str] = {}


def _configure_year(year: int) -> None:
    global YEAR, KEYS_PATHS, AI_SOLUTION_TASKS, AI_TEXT_REBUILD, KEY_FIXES, TEXT_FIXES
    mod = _load_year_module(year)
    YEAR = year
    KEYS_PATHS = _keys_paths(year)
    AI_SOLUTION_TASKS = dict(mod.AI_SOLUTION_TASKS)
    AI_TEXT_REBUILD = dict(getattr(mod, "AI_TEXT_REBUILD", {}) or {})
    KEY_FIXES = dict(mod.KEY_FIXES)
    TEXT_FIXES = dict(getattr(mod, "TEXT_FIXES", {}) or {})


TASK_TEXT_POLISH_SYSTEM = """
Ты — редактор условий задач ЕГЭ по физике (Демидова).
Перед тобой сырой/шумный текст условия. Восстанови чистое читаемое условие:
- корректный русский язык, формулы в LaTeX ($...$ / $$...$$);
- сохрани числа, физический смысл и ссылки на рисунки вида ![…](…);
- не добавляй решение, ответ, комментарии и обёртки ```;
- верни ТОЛЬКО текст условия.
""".strip()


def _load_year_module(year: int) -> ModuleType:
    if year == 2025:
        return importlib.import_module("services.demidova_ai_overrides")
    if year == 2026:
        return importlib.import_module("services.demidova_2026_ai_overrides")
    raise SystemExit(f"Неподдерживаемый год: {year}")


def _keys_paths(year: int) -> list[Path]:
    base = ROOT / "data" / "books"
    if year == 2025:
        return [
            base / "answer_keys_part2_demidova_2025.json",
            base / "answer_keys_part2_demidova_2025_v16_v30.json",
        ]
    return [base / f"answer_keys_part2_demidova_{year}.json"]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Правки ключей Демидовой + AI-разборы вместо official"
    )
    parser.add_argument(
        "--year",
        type=int,
        default=2025,
        choices=[2025, 2026],
        help="Год сборника (по умолчанию 2025)",
    )
    parser.add_argument(
        "--variants",
        default=None,
        help="Ограничить варианты: 3,5 или 3-6 (по умолчанию все из списка)",
    )
    parser.add_argument(
        "--keys-only",
        action="store_true",
        help="Только правки BookTask.answer / JSON, без LLM",
    )
    parser.add_argument(
        "--solutions-only",
        action="store_true",
        help="Только AI-разборы (ключи уже применены)",
    )
    parser.add_argument(
        "--texts-only",
        action="store_true",
        help="Только пересборка/правки текстов условий",
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--sleep",
        type=float,
        default=0.4,
        help="Пауза между LLM-запросами (сек)",
    )
    return parser.parse_args()


def _parse_variants(raw: str | None) -> set[int] | None:
    if not raw:
        return None
    values: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            values.update(range(int(a), int(b) + 1))
        else:
            values.add(int(part))
    return values


def _update_keys_json(fixes: dict[tuple[int, int], str]) -> int:
    changed = 0
    for path in KEYS_PATHS:
        if not path.exists():
            # Создаём файл для нового года, если его ещё нет.
            if YEAR == 2026:
                payload: dict = {}
            else:
                continue
        else:
            payload = json.loads(path.read_text(encoding="utf-8"))
        local = 0
        for (variant, task), answer in fixes.items():
            bucket = payload.setdefault(str(variant), {})
            if not isinstance(bucket, dict):
                continue
            key = str(task)
            if str(bucket.get(key, "")).strip() == answer:
                continue
            bucket[key] = answer
            local += 1
        if local:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            print(f"  JSON {path.name}: обновлено {local}")
            changed += local
    return changed


def _update_book_json(variant: int, task_number: int, answer: str) -> bool:
    path = BOOKS_DIR / f"demidova_{YEAR}_v{variant}.json"
    if not path.exists():
        return False
    payload = json.loads(path.read_text(encoding="utf-8"))
    changed = False
    for block in payload.get("variants", []):
        if int(block.get("variant_number", 0)) != variant:
            continue
        for task in block.get("tasks", []):
            if int(task.get("task_number", 0)) != task_number:
                continue
            if str(task.get("answer") or "").strip() != answer:
                task["answer"] = answer
                changed = True
    if changed:
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return changed


def _update_book_json_text(variant: int, task_number: int, text: str) -> bool:
    path = BOOKS_DIR / f"demidova_{YEAR}_v{variant}.json"
    if not path.exists():
        return False
    payload = json.loads(path.read_text(encoding="utf-8"))
    changed = False
    for block in payload.get("variants", []):
        if int(block.get("variant_number", 0)) != variant:
            continue
        for task in block.get("tasks", []):
            if int(task.get("task_number", 0)) != task_number:
                continue
            if str(task.get("text") or "").strip() != text.strip():
                task["text"] = text.strip()
                changed = True
    if changed:
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return changed


def apply_key_fixes(
    *,
    variants: set[int] | None,
    dry_run: bool,
) -> int:
    db = SessionLocal()
    fixed = 0
    try:
        for (variant, task_number), answer in sorted(KEY_FIXES.items()):
            if variants is not None and variant not in variants:
                continue
            task = (
                db.query(BookTask)
                .filter(
                    BookTask.book_author == BookAuthor.DEMIDOVA,
                    BookTask.book_year == YEAR,
                    BookTask.variant_number == variant,
                    BookTask.task_number == task_number,
                )
                .one_or_none()
            )
            if task is None:
                print(f"  MISSING BookTask v{variant} t{task_number}")
                continue
            old = (task.answer or "").strip()
            if old == answer:
                print(f"  keep v{variant} t{task_number}: {answer!r}")
                continue
            print(f"  key v{variant} t{task_number}: {old!r} → {answer!r}")
            if not dry_run:
                task.answer = answer
                _update_book_json(variant, task_number, answer)
            fixed += 1
        if not dry_run and fixed:
            db.commit()
            _update_keys_json(
                {
                    k: v
                    for k, v in KEY_FIXES.items()
                    if variants is None or k[0] in variants
                }
            )
    finally:
        db.close()
    return fixed


def _strip_code_fence(text: str) -> str:
    body = (text or "").strip()
    if body.startswith("```"):
        body = re.sub(r"^```(?:\w+)?\s*", "", body)
        body = re.sub(r"\s*```$", "", body).strip()
    return body


def polish_task_text(raw_html: str, *, task_number: int) -> str:
    from services.llm import _chat_completion

    plain = normalize_task_content_for_llm(raw_html)
    user = (
        f"Задача №{task_number}. Исходный текст условия:\n\n{plain}\n\n"
        "Верни только исправленный текст условия."
    )
    return _strip_code_fence(
        _chat_completion(
            system_prompt=TASK_TEXT_POLISH_SYSTEM,
            user_content=user,
            temperature=0.1,
        )
    )


def apply_text_fixes(
    *,
    variants: set[int] | None,
    dry_run: bool,
) -> int:
    """Явное восстановление текстов условий (без LLM)."""
    db = SessionLocal()
    done = 0
    try:
        for (variant, task_number), text in sorted(TEXT_FIXES.items()):
            if variants is not None and variant not in variants:
                continue
            task = (
                db.query(BookTask)
                .filter(
                    BookTask.book_author == BookAuthor.DEMIDOVA,
                    BookTask.book_year == YEAR,
                    BookTask.variant_number == variant,
                    BookTask.task_number == task_number,
                )
                .one_or_none()
            )
            if task is None:
                print(f"  MISSING text BookTask v{variant} t{task_number}")
                continue
            old = (task.content_html or "").strip()
            if old == text.strip():
                print(f"  keep-text v{variant} t{task_number}")
                continue
            print(f"  text-fix v{variant} t{task_number} ({len(old)}→{len(text)} chars)")
            if not dry_run:
                task.content_html = text.strip()
                _update_book_json_text(variant, task_number, text.strip())
            done += 1
        if not dry_run and done:
            db.commit()
    finally:
        db.close()
    return done


def rebuild_task_texts(
    *,
    variants: set[int] | None,
    dry_run: bool,
    sleep_s: float,
) -> int:
    db = SessionLocal()
    done = 0
    try:
        for variant, tasks in sorted(AI_TEXT_REBUILD.items()):
            if variants is not None and variant not in variants:
                continue
            for task_number in tasks:
                task = (
                    db.query(BookTask)
                    .filter(
                        BookTask.book_author == BookAuthor.DEMIDOVA,
                        BookTask.book_year == YEAR,
                        BookTask.variant_number == variant,
                        BookTask.task_number == task_number,
                    )
                    .one_or_none()
                )
                if task is None:
                    print(f"  MISSING text target v{variant} t{task_number}")
                    continue
                print(f"  text-AI v{variant} t{task_number}…")
                if dry_run:
                    done += 1
                    continue
                new_text = polish_task_text(
                    task.content_html or "",
                    task_number=task_number,
                )
                if not new_text or len(new_text) < 20:
                    print("    пустой ответ модели — пропуск")
                    continue
                # Сохраняем как HTML-совместимый текст (как в импорте книг).
                task.content_html = new_text
                _update_book_json_text(variant, task_number, new_text)
                done += 1
                if sleep_s > 0:
                    time.sleep(sleep_s)
        if not dry_run and done:
            db.commit()
    finally:
        db.close()
    return done


def generate_ai_solutions(
    *,
    variants: set[int] | None,
    dry_run: bool,
    sleep_s: float,
) -> tuple[int, int]:
    db = SessionLocal()
    ok = 0
    errors = 0
    try:
        for variant, tasks in sorted(AI_SOLUTION_TASKS.items()):
            if variants is not None and variant not in variants:
                continue
            for task_number in tasks:
                task = (
                    db.query(BookTask)
                    .filter(
                        BookTask.book_author == BookAuthor.DEMIDOVA,
                        BookTask.book_year == YEAR,
                        BookTask.variant_number == variant,
                        BookTask.task_number == task_number,
                    )
                    .one_or_none()
                )
                if task is None:
                    print(f"  MISSING solution target v{variant} t{task_number}")
                    errors += 1
                    continue
                topic = (
                    f"Сборник demidova, вариант {variant}, задание №{task_number}"
                )
                print(
                    f"  AI-solution v{variant} t{task_number} "
                    f"(key={task.answer!r})…"
                )
                if dry_run:
                    ok += 1
                    continue
                try:
                    body = generate_solution_body(
                        normalize_task_content_for_llm(task.content_html or ""),
                        topic,
                        reference_answer=task.answer,
                        exam_part=2,
                        subject=TaskSubject.PHYSICS,
                        # Итог модели из разбора; без жёсткого затирания шаблоном ключа
                        # сверх обычного Self-Consistency / sync части 2.
                        sync_final_answer=True,
                    )
                except Exception as exc:  # noqa: BLE001
                    errors += 1
                    print(f"    ERROR: {type(exc).__name__}: {exc}")
                    continue

                row = (
                    db.query(BookTaskSolution)
                    .filter(BookTaskSolution.book_task_id == task.id)
                    .one_or_none()
                )
                if row is not None and row.solution_source in {
                    SolutionSource.OFFICIAL.value,
                    SolutionSource.MANUAL.value,
                }:
                    print(
                        f"    skip v{task.variant_number} t{task.task_number}: "
                        f"protected source={row.solution_source}"
                    )
                    continue
                if row is None:
                    db.add(
                        BookTaskSolution(
                            book_task_id=task.id,
                            solution_text=body,
                            solution_source=SolutionSource.AI.value,
                        )
                    )
                else:
                    row.solution_text = body
                    row.solution_source = SolutionSource.AI.value
                db.commit()
                ok += 1
                if sleep_s > 0:
                    time.sleep(sleep_s)
    finally:
        db.close()
    return ok, errors


def main() -> int:
    args = parse_args()
    _configure_year(args.year)
    variants = _parse_variants(args.variants)
    do_keys = not args.solutions_only and not args.texts_only
    do_texts = not args.keys_only and not args.solutions_only
    do_sols = not args.keys_only and not args.texts_only
    if args.texts_only:
        do_keys = False
        do_sols = False
        do_texts = True
    if args.solutions_only:
        do_keys = False
        do_texts = False
        do_sols = True
    if args.keys_only:
        do_texts = False
        do_sols = False

    print(f"=== Демидова {YEAR}: AI-overrides ===")
    if do_keys:
        print("Правки ключей…")
        n = apply_key_fixes(variants=variants, dry_run=args.dry_run)
        print(f"  ключей изменено: {n}")
    if do_texts:
        print("Явные правки текстов условий…")
        n_fix = apply_text_fixes(variants=variants, dry_run=args.dry_run)
        print(f"  текстов (TEXT_FIXES): {n_fix}")
        print("Пересборка текстов условий (AI)…")
        n = rebuild_task_texts(
            variants=variants, dry_run=args.dry_run, sleep_s=args.sleep
        )
        print(f"  текстов (AI): {n}")
    if do_sols:
        print("Генерация AI-разборов (вместо official)…")
        ok, err = generate_ai_solutions(
            variants=variants, dry_run=args.dry_run, sleep_s=args.sleep
        )
        print(f"  solutions ok={ok}, errors={err}")
        return 0 if err == 0 else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
