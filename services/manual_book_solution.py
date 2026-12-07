"""Ручная запись выверенного разбора BookTask.

Эталонный ключ = BookTask.answer (уже в БД).
По умолчанию скрипт/эндпоинт только пишет разбор и помечает задачу
проверенной, не требуя и не перезаписывая ответ.
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from database import BookAuthor, BookTask, BookTaskSolution, SolutionSource

ROOT = Path(__file__).resolve().parents[1]
BOOKS_DIR = ROOT / "books"
STATIC_SOLUTIONS_DIR = ROOT / "static" / "media" / "books" / "demidova"
KEYS_PATH_BY_YEAR = {
    2026: ROOT / "data" / "books" / "answer_keys_part2_demidova_2026.json",
    2025: ROOT / "data" / "books" / "answer_keys_part2_demidova_2025.json",
}
VERIFIED_PATH_BY_YEAR = {
    2026: ROOT / "data" / "books" / "verified_solutions_demidova_2026.json",
    2025: ROOT / "data" / "books" / "verified_solutions_demidova_2025.json",
}

SOLUTION_FILE_RE = re.compile(r"^v(?P<variant>\d+)_t(?P<task>\d+)\.md$", re.IGNORECASE)


@dataclass
class ManualSolutionResult:
    book_task_id: int
    variant: int
    task: int
    book_year: int
    answer: str
    previous_answer: str | None
    answer_updated: bool
    answer_source: str
    solution_source: str
    solution_chars: int
    image_web_path: str | None
    synced_book_json: bool
    synced_keys_json: bool
    verified_registry: str
    dry_run: bool

    def as_dict(self) -> dict:
        return asdict(self)


def _book_json_path(book_year: int, variant: int) -> Path:
    return BOOKS_DIR / f"demidova_{book_year}_v{variant}.json"


def _media_url_for_image(book_year: int, filename: str) -> str:
    return f"/media/books/demidova/{book_year}/{filename}"


def _ensure_image_markdown(solution_text: str, web_path: str) -> str:
    marker = f"]({web_path})"
    if marker in solution_text:
        return solution_text
    block = f"![рисунок]({web_path})"
    text = (solution_text or "").rstrip()
    if not text:
        return block
    return f"{text}\n\n{block}\n"


def copy_solution_image(
    *,
    image_path: Path,
    book_year: int,
    variant: int,
    task: int,
) -> tuple[Path, str]:
    src = image_path.expanduser().resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Файл изображения не найден: {src}")
    dest_dir = STATIC_SOLUTIONS_DIR / str(book_year)
    dest_dir.mkdir(parents=True, exist_ok=True)
    suffix = src.suffix.lower() or ".png"
    filename = f"v{variant}_t{task}_solution{suffix}"
    dest = dest_dir / filename
    shutil.copy2(src, dest)
    return dest, _media_url_for_image(book_year, filename)


def sync_book_json_answer(
    *,
    book_year: int,
    variant: int,
    task: int,
    answer: str,
) -> bool:
    path = _book_json_path(book_year, variant)
    if not path.exists():
        return False
    payload = json.loads(path.read_text(encoding="utf-8"))
    variants = payload.get("variants") or []
    updated = False
    for block in variants:
        if int(block.get("variant_number", -1)) != int(variant):
            continue
        for item in block.get("tasks") or []:
            if int(item.get("task_number", -1)) != int(task):
                continue
            item["answer"] = answer
            updated = True
            break
    if updated:
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return updated


def sync_part2_keys_json(
    *,
    book_year: int,
    variant: int,
    task: int,
    answer: str,
) -> bool:
    path = KEYS_PATH_BY_YEAR.get(book_year)
    if path is None:
        return False
    payload: dict = {}
    if path.exists():
        payload = json.loads(path.read_text(encoding="utf-8"))
    bucket = payload.setdefault(str(variant), {})
    bucket[str(task)] = answer
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return True


def mark_verified(
    *,
    book_year: int,
    variant: int,
    task: int,
    answer: str,
    book_task_id: int,
) -> Path:
    path = VERIFIED_PATH_BY_YEAR.get(
        book_year,
        ROOT / "data" / "books" / f"verified_solutions_demidova_{book_year}.json",
    )
    payload: dict = {}
    if path.exists():
        payload = json.loads(path.read_text(encoding="utf-8"))
    key = f"{variant}:{task}"
    payload[key] = {
        "variant": variant,
        "task": task,
        "book_task_id": book_task_id,
        "answer": answer,
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "source": SolutionSource.MANUAL.value,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


def _answer_from_keys_json(book_year: int, variant: int, task: int) -> str | None:
    path = KEYS_PATH_BY_YEAR.get(book_year)
    if path is None or not path.exists():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    raw = (payload.get(str(variant)) or {}).get(str(task))
    return str(raw).strip() if raw else None


def _answer_from_book_json(book_year: int, variant: int, task: int) -> str | None:
    path = _book_json_path(book_year, variant)
    if not path.exists():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    for block in payload.get("variants") or []:
        if int(block.get("variant_number", -1)) != int(variant):
            continue
        for item in block.get("tasks") or []:
            if int(item.get("task_number", -1)) != int(task):
                continue
            raw = str(item.get("answer") or "").strip()
            return raw or None
    return None


def get_book_task(
    session: Session,
    *,
    variant: int,
    task: int,
    book_year: int = 2026,
    book_author: BookAuthor = BookAuthor.DEMIDOVA,
) -> BookTask:
    row = (
        session.query(BookTask)
        .filter(
            BookTask.book_author == book_author,
            BookTask.book_year == book_year,
            BookTask.variant_number == int(variant),
            BookTask.task_number == int(task),
        )
        .one_or_none()
    )
    if row is None:
        raise LookupError(
            f"BookTask не найден: {book_author.value} {book_year} "
            f"вариант {variant}, задача {task}"
        )
    return row


def resolve_reference_answer(
    session: Session,
    *,
    variant: int,
    task: int,
    book_year: int = 2026,
    book_author: BookAuthor = BookAuthor.DEMIDOVA,
    explicit_answer: str | None = None,
) -> tuple[BookTask, str, str, bool]:
    """Вернуть (row, answer, source, answer_updated).

    source: explicit | db | keys_json | book_json
    answer_updated: True только если передан явный --answer, отличный от текущего.
    """
    row = get_book_task(
        session,
        variant=variant,
        task=task,
        book_year=book_year,
        book_author=book_author,
    )
    current = (row.answer or "").strip()

    if explicit_answer is not None and str(explicit_answer).strip():
        answer = str(explicit_answer).strip()
        return row, answer, "explicit", answer != current

    if current:
        return row, current, "db", False

    from_keys = _answer_from_keys_json(book_year, variant, task)
    if from_keys:
        return row, from_keys, "keys_json", True

    from_book = _answer_from_book_json(book_year, variant, task)
    if from_book:
        return row, from_book, "book_json", True

    raise ValueError(
        f"В БД нет эталона для {book_author.value} {book_year} "
        f"v{variant} t{task}. Укажите --answer только если нужно задать ключ."
    )


def set_manual_book_solution(
    session: Session,
    *,
    variant: int,
    task: int,
    solution_text: str,
    answer: str | None = None,
    book_year: int = 2026,
    book_author: BookAuthor = BookAuthor.DEMIDOVA,
    image_path: Path | None = None,
    sync_json: bool = True,
    sync_keys: bool = True,
    dry_run: bool = False,
) -> ManualSolutionResult:
    """Записать разбор. answer=None → взять ключ из БД, не затирать его."""
    solution_clean = (solution_text or "").strip()
    if not solution_clean and image_path is None:
        raise ValueError("Нужен текст решения (--solution / --solution-file) или --image")

    row, answer_clean, answer_source, answer_updated = resolve_reference_answer(
        session,
        variant=variant,
        task=task,
        book_year=book_year,
        book_author=book_author,
        explicit_answer=answer,
    )

    image_web_path: str | None = None
    final_solution = solution_clean
    if image_path is not None:
        if dry_run:
            image_web_path = _media_url_for_image(
                book_year, f"v{variant}_t{task}_solution{image_path.suffix or '.png'}"
            )
        else:
            _, image_web_path = copy_solution_image(
                image_path=image_path,
                book_year=book_year,
                variant=variant,
                task=task,
            )
        final_solution = _ensure_image_markdown(final_solution, image_web_path)

    previous_answer = (row.answer or None)
    synced_book = False
    synced_keys = False
    verified_path = VERIFIED_PATH_BY_YEAR.get(
        book_year,
        ROOT / "data" / "books" / f"verified_solutions_demidova_{book_year}.json",
    )

    if not dry_run:
        # Ключ трогаем только при явной правке или если в БД его не было.
        if answer_updated or not (row.answer or "").strip():
            row.answer = answer_clean

        sol = (
            session.query(BookTaskSolution)
            .filter(BookTaskSolution.book_task_id == row.id)
            .one_or_none()
        )
        if sol is None:
            session.add(
                BookTaskSolution(
                    book_task_id=row.id,
                    solution_text=final_solution,
                    solution_source=SolutionSource.MANUAL.value,
                )
            )
        else:
            sol.solution_text = final_solution
            sol.solution_source = SolutionSource.MANUAL.value
        session.commit()

        # JSON/keys синхронизируем только если эталон реально меняли.
        if answer_updated or answer_source in {"keys_json", "book_json"}:
            if sync_json:
                synced_book = sync_book_json_answer(
                    book_year=book_year,
                    variant=variant,
                    task=task,
                    answer=answer_clean,
                )
            if sync_keys:
                synced_keys = sync_part2_keys_json(
                    book_year=book_year,
                    variant=variant,
                    task=task,
                    answer=answer_clean,
                )

        verified_path = mark_verified(
            book_year=book_year,
            variant=variant,
            task=task,
            answer=answer_clean,
            book_task_id=row.id,
        )

    return ManualSolutionResult(
        book_task_id=row.id,
        variant=int(variant),
        task=int(task),
        book_year=book_year,
        answer=answer_clean,
        previous_answer=previous_answer,
        answer_updated=answer_updated,
        answer_source=answer_source,
        solution_source=SolutionSource.MANUAL.value,
        solution_chars=len(final_solution),
        image_web_path=image_web_path,
        synced_book_json=synced_book,
        synced_keys_json=synced_keys,
        verified_registry=str(verified_path),
        dry_run=dry_run,
    )


def import_solutions_dir(
    session: Session,
    *,
    directory: Path,
    book_year: int = 2025,
    book_author: BookAuthor = BookAuthor.DEMIDOVA,
    sync_json: bool = True,
    sync_keys: bool = True,
    dry_run: bool = False,
) -> list[ManualSolutionResult]:
    """Залить все vN_tM.md из папки, ответы брать только из БД."""
    directory = directory.expanduser().resolve()
    if not directory.is_dir():
        raise FileNotFoundError(f"Нет папки: {directory}")

    results: list[ManualSolutionResult] = []
    files = sorted(directory.glob("v*_t*.md"))
    if not files:
        raise FileNotFoundError(f"В {directory} нет файлов vN_tM.md")

    for path in files:
        match = SOLUTION_FILE_RE.match(path.name)
        if not match:
            continue
        variant = int(match.group("variant"))
        task = int(match.group("task"))
        results.append(
            set_manual_book_solution(
                session,
                variant=variant,
                task=task,
                solution_text=path.read_text(encoding="utf-8"),
                answer=None,
                book_year=book_year,
                book_author=book_author,
                sync_json=sync_json,
                sync_keys=sync_keys,
                dry_run=dry_run,
            )
        )
    return results
