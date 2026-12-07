#!/usr/bin/env python3
"""Подставляет эталонные ответы заданий 1–20 (v1–20) из таблицы ключей PDF в JSON и БД."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

from check_answers import answers_equal, load_part1_keys, variant_json_path
from database import Base, SessionLocal, sync_engine
from parsers.book_parser import import_book_file

load_dotenv()

PART1_TASKS = range(1, 21)
VARIANTS = range(1, 21)


def json_files_for_variants() -> list[Path]:
    seen: set[Path] = set()
    for variant in VARIANTS:
        seen.add(variant_json_path(variant))
    return sorted(seen)


def load_part1_keys_v1_20() -> dict[int, dict[int, str]]:
    all_keys = load_part1_keys()
    return {v: {t: all_keys[v][t] for t in PART1_TASKS if t in all_keys[v]} for v in VARIANTS}


def fix_json_file(path: Path, keys: dict[int, dict[int, str]], *, dry_run: bool) -> list[str]:
    data = json.loads(path.read_text(encoding="utf-8"))
    changes: list[str] = []

    for variant in data.get("variants", []):
        variant_number = int(variant.get("variant_number", 0))
        if variant_number not in keys:
            continue

        ref = keys[variant_number]
        for task in variant.get("tasks", []):
            task_number = int(task.get("task_number", 0))
            if task_number not in ref:
                continue

            old = str(task.get("answer") or "").strip()
            new = ref[task_number]
            if answers_equal(old, new, task_number):
                continue

            changes.append(
                f"v{variant_number} t{task_number}: {old!r} -> {new!r}"
            )
            if not dry_run:
                task["answer"] = new

    if changes and not dry_run:
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    return changes


def import_files(paths: list[Path]) -> None:
    db = SessionLocal()
    try:
        for path in paths:
            import_book_file(db, path)
    finally:
        db.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Исправить ответы части 1 (v1–20) по ключам PDF")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Только показать изменения, не писать файлы и БД",
    )
    parser.add_argument(
        "--skip-import",
        action="store_true",
        help="Обновить JSON, но не импортировать в bot.db",
    )
    args = parser.parse_args()

    keys = load_part1_keys_v1_20()
    files = json_files_for_variants()
    all_changes: list[tuple[Path, list[str]]] = []
    modified_files: list[Path] = []

    for path in files:
        changes = fix_json_file(path, keys, dry_run=args.dry_run)
        if changes:
            all_changes.append((path, changes))
            if not args.dry_run:
                modified_files.append(path)

    total = sum(len(c) for _, c in all_changes)
    print(f"Файлов затронуто: {len(all_changes)}")
    print(f"Ответов к исправлению: {total}")
    for path, changes in all_changes:
        print(f"\n{path.relative_to(ROOT)} ({len(changes)}):")
        for line in changes[:5]:
            print(f"  {line}")
        if len(changes) > 5:
            print(f"  ... ещё {len(changes) - 5}")

    if args.dry_run:
        print("\n[DRY-RUN] JSON и БД не изменены.")
        return 0

    if not modified_files:
        print("\nИзменений не требуется.")
        return 0

    if args.skip_import:
        print("\nJSON обновлены, импорт пропущен (--skip-import).")
        return 0

    Base.metadata.create_all(sync_engine)
    print("\nИмпорт в bot.db...")
    import_files(modified_files)
    print("[DONE]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
