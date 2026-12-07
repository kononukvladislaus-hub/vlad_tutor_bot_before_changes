#!/usr/bin/env python3
"""Convert FIPI MathML in tasks.content_html to inline LaTeX markers."""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from parsers.mathml_converter import convert_fipi_html


def migrate(db_path: Path, *, dry_run: bool = False, limit: int | None = None) -> dict[str, int]:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    query = """
        SELECT id, content_html
        FROM tasks
        WHERE content_html LIKE '%<m:math%'
        ORDER BY id
    """
    if limit is not None:
        query += f" LIMIT {int(limit)}"

    cur.execute(query)
    rows = cur.fetchall()
    stats = {"scanned": len(rows), "updated": 0, "math_blocks": 0}

    for task_id, html in rows:
        new_html, count = convert_fipi_html(html or "")
        if count <= 0:
            continue
        stats["updated"] += 1
        stats["math_blocks"] += count
        if not dry_run:
            cur.execute(
                "UPDATE tasks SET content_html = ? WHERE id = ?",
                (new_html, task_id),
            )

    if not dry_run:
        conn.commit()
    conn.close()
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--db",
        type=Path,
        default=ROOT / "bot.db",
        help="Path to SQLite database (default: bot.db)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Analyze only, do not write changes",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Process only first N tasks with MathML",
    )
    args = parser.parse_args()

    stats = migrate(args.db, dry_run=args.dry_run, limit=args.limit)
    mode = "DRY-RUN" if args.dry_run else "DONE"
    print(
        f"[{mode}] scanned={stats['scanned']} "
        f"updated={stats['updated']} math_blocks={stats['math_blocks']}"
    )


if __name__ == "__main__":
    main()
