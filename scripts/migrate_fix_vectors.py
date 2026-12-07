#!/usr/bin/env python3
"""Удаление \\vec / \\overrightarrow из bot.db и JSON-книг."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from database import BookTask, BookTaskSolution, SessionLocal, Task, TaskSolution
from parsers.vector_latex import strip_vectors_in_text


def migrate_field(value: str | None) -> tuple[str | None, bool]:
    if value is None:
        return None, False
    normalized = strip_vectors_in_text(value)
    return normalized, normalized != value


def migrate_json_file(path: Path, dry_run: bool) -> int:
    data = json.loads(path.read_text(encoding="utf-8"))
    changed = 0

    variants = data.get("variants")
    if isinstance(variants, dict):
        for variant in variants.values():
            if not isinstance(variant, dict):
                continue
            for key, raw in list(variant.items()):
                if not isinstance(raw, str):
                    continue
                normalized, field_changed = migrate_field(raw)
                if field_changed:
                    variant[key] = normalized
                    changed += 1
    elif isinstance(variants, list):
        for variant in variants:
            if not isinstance(variant, dict):
                continue
            for task in variant.get("tasks", []):
                if not isinstance(task, dict):
                    continue
                for field in ("text", "answer"):
                    raw = task.get(field)
                    if raw is None:
                        continue
                    normalized, field_changed = migrate_field(raw)
                    if field_changed:
                        task[field] = normalized
                        changed += 1
                solution = task.get("solution")
                if isinstance(solution, str):
                    normalized, field_changed = migrate_field(solution)
                    if field_changed:
                        task["solution"] = normalized
                        changed += 1

    if changed and not dry_run:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return changed


def main() -> None:
    parser = argparse.ArgumentParser(description="Убрать векторные стрелки из bot.db и JSON")
    parser.add_argument("--dry-run", action="store_true", help="Только показать статистику")
    parser.add_argument(
        "--json-only",
        action="store_true",
        help="Обработать только JSON (books/, data/books/)",
    )
    args = parser.parse_args()

    json_stats = {"files": 0, "fields": 0}
    for pattern in ("books/*.json", "data/books/*.json"):
        for path in sorted(ROOT.glob(pattern)):
            try:
                fields = migrate_json_file(path, args.dry_run)
            except (json.JSONDecodeError, OSError) as exc:
                print(f"[SKIP] {path.relative_to(ROOT)}: {exc}")
                continue
            if fields:
                json_stats["files"] += 1
                json_stats["fields"] += fields
                print(f"{'[DRY]' if args.dry_run else '[JSON]'} {path.relative_to(ROOT)}: {fields}")

    if args.json_only:
        print("[JSON]", json_stats)
        return

    db = SessionLocal()
    stats = {"book_tasks": 0, "book_solutions": 0, "tasks": 0, "task_solutions": 0}

    try:
        for task in db.query(BookTask).all():
            changed = False
            for field in ("content_html", "answer"):
                raw = getattr(task, field)
                normalized, field_changed = migrate_field(raw)
                if field_changed:
                    setattr(task, field, normalized)
                    changed = True
            if changed:
                stats["book_tasks"] += 1

        for solution in db.query(BookTaskSolution).all():
            normalized, changed = migrate_field(solution.solution_text)
            if changed:
                solution.solution_text = normalized
                stats["book_solutions"] += 1

        for task in db.query(Task).all():
            changed = False
            for field in ("content_html", "answer"):
                raw = getattr(task, field)
                normalized, field_changed = migrate_field(raw)
                if field_changed:
                    setattr(task, field, normalized)
                    changed = True
            if changed:
                stats["tasks"] += 1

        for solution in db.query(TaskSolution).all():
            normalized, changed = migrate_field(solution.solution_text)
            if changed:
                solution.solution_text = normalized
                stats["task_solutions"] += 1

        if args.dry_run:
            db.rollback()
            print("[DRY-RUN DB]", stats)
        else:
            db.commit()
            print("[DONE DB]", stats)
    finally:
        db.close()

    print("[JSON]", json_stats)


if __name__ == "__main__":
    main()
