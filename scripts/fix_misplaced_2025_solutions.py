#!/usr/bin/env python3
"""Исправление ошибочной заливки решений 2025 в Demidova 2026.

Сценарий:
  1) Откатывает ответы/ручные разборы 2026 для вариантов 3–4
     (ключи из KEY_FIXES; manual-решения удаляются; JSON синхронизируется).
  2) Заливает Markdown из scripts/solutions_2025/ в BookTask 2025
     (source=manual, ответы из answer_keys / books JSON).

Примеры:
  .venv/bin/python scripts/fix_misplaced_2025_solutions.py --dry-run
  .venv/bin/python scripts/fix_misplaced_2025_solutions.py
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from database import (  # noqa: E402
    BookAuthor,
    BookTask,
    BookTaskSolution,
    SessionLocal,
    SolutionSource,
)
from services.demidova_2026_ai_overrides import KEY_FIXES  # noqa: E402
from services.manual_book_solution import (  # noqa: E402
    set_manual_book_solution,
    sync_book_json_answer,
    sync_part2_keys_json,
)

SOLUTIONS_DIR = ROOT / "scripts" / "solutions_2025"
VERIFIED_2026 = ROOT / "data" / "books" / "verified_solutions_demidova_2026.json"
KEYS_2025 = ROOT / "data" / "books" / "answer_keys_part2_demidova_2025.json"
BOOKS_2025_DIR = ROOT / "books"

# Задачи, которые случайно залили в 2026 (по verified registry / истории терминала).
CONTAMINATED_2026: tuple[tuple[int, int], ...] = (
    (3, 22),
    (3, 23),
    (3, 24),
    (3, 25),
    (4, 23),
    (4, 24),
    (4, 25),
    (4, 26),
)

FILE_RE = re.compile(r"^v(?P<variant>\d+)_t(?P<task>\d+)\.md$", re.IGNORECASE)


def _load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _answer_2025(variant: int, task: int) -> str:
    keys = _load_json(KEYS_2025)
    raw = (keys.get(str(variant)) or {}).get(str(task))
    if raw:
        return str(raw).strip()

    book_path = BOOKS_2025_DIR / f"demidova_2025_v{variant}.json"
    payload = _load_json(book_path)
    for block in payload.get("variants") or []:
        if int(block.get("variant_number", -1)) != variant:
            continue
        for item in block.get("tasks") or []:
            if int(item.get("task_number", -1)) == task:
                ans = str(item.get("answer") or "").strip()
                if ans:
                    return ans
    raise LookupError(f"Нет эталона 2025 для v{variant} t{task}")


def _answer_2026(variant: int, task: int) -> str:
    fixed = KEY_FIXES.get((variant, task))
    if fixed:
        return fixed.strip()
    raise LookupError(
        f"Нет KEY_FIXES для 2026 v{variant} t{task} — нечем откатывать ответ"
    )


def restore_2026(*, dry_run: bool) -> list[dict]:
    db = SessionLocal()
    results: list[dict] = []
    try:
        for variant, task in CONTAMINATED_2026:
            answer = _answer_2026(variant, task)
            row = (
                db.query(BookTask)
                .filter(
                    BookTask.book_author == BookAuthor.DEMIDOVA,
                    BookTask.book_year == 2026,
                    BookTask.variant_number == variant,
                    BookTask.task_number == task,
                )
                .one_or_none()
            )
            if row is None:
                results.append(
                    {
                        "action": "restore_2026",
                        "variant": variant,
                        "task": task,
                        "status": "missing_task",
                    }
                )
                continue

            sol = (
                db.query(BookTaskSolution)
                .filter(BookTaskSolution.book_task_id == row.id)
                .one_or_none()
            )
            prev_answer = row.answer
            prev_source = sol.solution_source if sol else None
            deleted_manual = bool(
                sol is not None and sol.solution_source == SolutionSource.MANUAL.value
            )

            info = {
                "action": "restore_2026",
                "variant": variant,
                "task": task,
                "book_task_id": row.id,
                "previous_answer": prev_answer,
                "restored_answer": answer,
                "previous_source": prev_source,
                "deleted_manual_solution": deleted_manual,
                "dry_run": dry_run,
            }

            if not dry_run:
                row.answer = answer
                if deleted_manual and sol is not None:
                    db.delete(sol)
                db.commit()
                sync_book_json_answer(
                    book_year=2026, variant=variant, task=task, answer=answer
                )
                sync_part2_keys_json(
                    book_year=2026, variant=variant, task=task, answer=answer
                )
            results.append(info)

        if not dry_run and VERIFIED_2026.exists():
            verified = _load_json(VERIFIED_2026)
            changed = False
            for variant, task in CONTAMINATED_2026:
                key = f"{variant}:{task}"
                if key in verified:
                    del verified[key]
                    changed = True
            if changed:
                VERIFIED_2026.write_text(
                    json.dumps(verified, ensure_ascii=False, indent=2, sort_keys=True)
                    + "\n",
                    encoding="utf-8",
                )
    finally:
        db.close()
    return results


def import_2025(*, dry_run: bool) -> list[dict]:
    if not SOLUTIONS_DIR.is_dir():
        raise FileNotFoundError(f"Нет папки {SOLUTIONS_DIR}")

    files = sorted(SOLUTIONS_DIR.glob("v*_t*.md"))
    if not files:
        raise FileNotFoundError(f"В {SOLUTIONS_DIR} нет файлов vN_tM.md")

    db = SessionLocal()
    results: list[dict] = []
    try:
        for path in files:
            match = FILE_RE.match(path.name)
            if not match:
                results.append(
                    {
                        "action": "import_2025",
                        "file": path.name,
                        "status": "skip_bad_name",
                    }
                )
                continue
            variant = int(match.group("variant"))
            task = int(match.group("task"))
            answer = _answer_2025(variant, task)
            solution = path.read_text(encoding="utf-8").strip()
            if dry_run:
                results.append(
                    {
                        "action": "import_2025",
                        "file": path.name,
                        "variant": variant,
                        "task": task,
                        "answer": answer,
                        "solution_chars": len(solution),
                        "dry_run": True,
                    }
                )
                continue

            result = set_manual_book_solution(
                db,
                variant=variant,
                task=task,
                answer=None,
                solution_text=solution,
                book_year=2025,
                book_author=BookAuthor.DEMIDOVA,
                sync_json=True,
                sync_keys=True,
            )
            results.append(
                {
                    "action": "import_2025",
                    "file": path.name,
                    **result.as_dict(),
                }
            )
    finally:
        db.close()
    return results


def verify() -> dict:
    """Сводка после правок для контроля."""
    db = SessionLocal()
    try:
        out: dict = {"2026_contaminated": [], "2025_imported": []}
        for variant, task in CONTAMINATED_2026:
            expected = _answer_2026(variant, task)
            row = (
                db.query(BookTask)
                .filter(
                    BookTask.book_author == BookAuthor.DEMIDOVA,
                    BookTask.book_year == 2026,
                    BookTask.variant_number == variant,
                    BookTask.task_number == task,
                )
                .one()
            )
            sol = (
                db.query(BookTaskSolution)
                .filter(BookTaskSolution.book_task_id == row.id)
                .one_or_none()
            )
            out["2026_contaminated"].append(
                {
                    "variant": variant,
                    "task": task,
                    "answer": row.answer,
                    "expected": expected,
                    "answer_ok": (row.answer or "").strip() == expected,
                    "solution_source": sol.solution_source if sol else None,
                    "manual_gone": sol is None
                    or sol.solution_source != SolutionSource.MANUAL.value,
                }
            )

        for path in sorted(SOLUTIONS_DIR.glob("v*_t*.md")):
            match = FILE_RE.match(path.name)
            if not match:
                continue
            variant = int(match.group("variant"))
            task = int(match.group("task"))
            expected = _answer_2025(variant, task)
            text = path.read_text(encoding="utf-8").strip()
            row = (
                db.query(BookTask)
                .filter(
                    BookTask.book_author == BookAuthor.DEMIDOVA,
                    BookTask.book_year == 2025,
                    BookTask.variant_number == variant,
                    BookTask.task_number == task,
                )
                .one()
            )
            sol = (
                db.query(BookTaskSolution)
                .filter(BookTaskSolution.book_task_id == row.id)
                .one_or_none()
            )
            out["2025_imported"].append(
                {
                    "variant": variant,
                    "task": task,
                    "answer": row.answer,
                    "expected": expected,
                    "answer_ok": (row.answer or "").strip() == expected,
                    "solution_source": sol.solution_source if sol else None,
                    "solution_matches_file": bool(
                        sol and sol.solution_text.strip() == text
                    ),
                }
            )
        return out
    finally:
        db.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Откат ошибочных решений 2025→2026 и заливка в 2025"
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--skip-restore-2026",
        action="store_true",
        help="Не откатывать 2026",
    )
    parser.add_argument(
        "--skip-import-2025",
        action="store_true",
        help="Не заливать solutions_2025 в 2025",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Только проверить текущее состояние",
    )
    args = parser.parse_args(argv)

    if args.verify_only:
        print(json.dumps(verify(), ensure_ascii=False, indent=2))
        return 0

    all_results: list[dict] = []
    if not args.skip_restore_2026:
        all_results.extend(restore_2026(dry_run=args.dry_run))
    if not args.skip_import_2025:
        all_results.extend(import_2025(dry_run=args.dry_run))

    print(json.dumps(all_results, ensure_ascii=False, indent=2))

    if args.dry_run:
        print("(dry-run: ничего не записано)", file=sys.stderr)
        return 0

    report = verify()
    print("\n=== VERIFY ===", file=sys.stderr)
    print(json.dumps(report, ensure_ascii=False, indent=2))

    bad_2026 = [r for r in report["2026_contaminated"] if not (r["answer_ok"] and r["manual_gone"])]
    bad_2025 = [
        r
        for r in report["2025_imported"]
        if not (r["answer_ok"] and r["solution_matches_file"] and r["solution_source"] == "manual")
    ]
    if bad_2026 or bad_2025:
        print(
            f"VERIFY FAILED: bad_2026={len(bad_2026)} bad_2025={len(bad_2025)}",
            file=sys.stderr,
        )
        return 1
    print("VERIFY OK", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
