#!/usr/bin/env python3
"""Миграция: исправить опечатки единиц в BookTask.answer (не решения).

Сверяет единицу эталонного ответа с искомой величиной по тексту условия.
Примеры: масса с «Н» → «кг», показания вольтметра с «Ом» → «В».

Примеры:
  python scripts/fix_book_task_answer_units.py --dry-run
  python scripts/fix_book_task_answer_units.py --author demidova --year 2025
  python scripts/fix_book_task_answer_units.py --also-keys
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env")

from database import BookAuthor, BookTask, SessionLocal  # noqa: E402
from services.answer_unit_fix import maybe_fix_answer_unit  # noqa: E402

KEYS_PART2 = ROOT / "data" / "books" / "answer_keys_part2_demidova_2025.json"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Исправить опечатки единиц в BookTask.answer по смыслу условия"
    )
    parser.add_argument(
        "--author",
        default="demidova",
        choices=[a.value for a in BookAuthor],
        help="Автор сборника (по умолчанию demidova)",
    )
    parser.add_argument("--year", type=int, default=None, help="Год сборника (все, если не задан)")
    parser.add_argument(
        "--variants",
        default=None,
        help="Варианты: 2 или 1-5 или 1,2,5",
    )
    parser.add_argument(
        "--part2-only",
        action="store_true",
        help="Только задания №21–26",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Показать правки без записи в БД",
    )
    parser.add_argument(
        "--also-keys",
        action="store_true",
        help="Также поправить data/books/answer_keys_part2_demidova_2025.json",
    )
    parser.add_argument(
        "--also-book-json",
        action="store_true",
        help="Поправить books/demidova_{year}_vN.json для затронутых вариантов",
    )
    return parser.parse_args()


def _parse_variants(raw: str | None) -> list[int] | None:
    if not raw:
        return None
    values: list[int] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            left, right = part.split("-", 1)
            values.extend(range(int(left), int(right) + 1))
        else:
            values.append(int(part))
    return sorted(set(values))


def _fix_keys_json(fixes: list[tuple[int, int, str, str]]) -> int:
    if not KEYS_PART2.exists():
        print(f"Ключи не найдены: {KEYS_PART2}")
        return 0
    payload = json.loads(KEYS_PART2.read_text(encoding="utf-8"))
    changed = 0
    for variant, task_number, _old, new in fixes:
        bucket = payload.get(str(variant))
        if not isinstance(bucket, dict):
            continue
        key = str(task_number)
        if key in bucket and str(bucket[key]).strip() != new:
            bucket[key] = new
            changed += 1
    if changed:
        KEYS_PART2.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return changed


def _fix_book_json(year: int, variant: int, task_number: int, new_answer: str) -> bool:
    path = ROOT / "books" / f"demidova_{year}_v{variant}.json"
    if not path.exists():
        return False
    payload = json.loads(path.read_text(encoding="utf-8"))
    changed = False
    for variant_block in payload.get("variants", []):
        if int(variant_block.get("variant_number", 0)) != variant:
            continue
        for task in variant_block.get("tasks", []):
            if int(task.get("task_number", 0)) != task_number:
                continue
            if str(task.get("answer") or "").strip() != new_answer:
                task["answer"] = new_answer
                changed = True
    if changed:
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return changed


def main() -> int:
    args = parse_args()
    author = BookAuthor(args.author)
    variants = _parse_variants(args.variants)

    db = SessionLocal()
    try:
        query = db.query(BookTask).filter(BookTask.book_author == author)
        if args.year is not None:
            query = query.filter(BookTask.book_year == args.year)
        if variants is not None:
            query = query.filter(BookTask.variant_number.in_(variants))
        if args.part2_only:
            query = query.filter(BookTask.task_number >= 21, BookTask.task_number <= 26)

        rows = query.order_by(
            BookTask.book_year,
            BookTask.variant_number,
            BookTask.task_number,
        ).all()

        applied: list[tuple[int, int, int, str, str]] = []
        for task in rows:
            fix = maybe_fix_answer_unit(
                task.answer,
                content_html=task.content_html,
            )
            if not fix:
                continue
            print(
                f"{task.book_year} v{task.variant_number} t{task.task_number} "
                f"{fix.old_answer!r} → {fix.new_answer!r} ({fix.reason})"
            )
            if not args.dry_run:
                task.answer = fix.new_answer
            applied.append(
                (
                    task.book_year,
                    task.variant_number,
                    task.task_number,
                    fix.old_answer,
                    fix.new_answer,
                )
            )

        if not args.dry_run and applied:
            db.commit()

        print(
            f"{'Будет исправлено' if args.dry_run else 'Исправлено'}: "
            f"{len(applied)} из {len(rows)} задач"
        )

        if args.also_keys and applied and not args.dry_run:
            key_fixes = [
                (variant, task_number, old, new)
                for year, variant, task_number, old, new in applied
                if year == 2025
            ]
            n = _fix_keys_json(key_fixes)
            print(f"Ключи JSON: обновлено записей {n} → {KEYS_PART2}")

        if args.also_book_json and applied and not args.dry_run:
            n_books = 0
            for year, variant, task_number, _old, new in applied:
                if _fix_book_json(year, variant, task_number, new):
                    n_books += 1
            print(f"books/*.json: обновлено задач {n_books}")

        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
