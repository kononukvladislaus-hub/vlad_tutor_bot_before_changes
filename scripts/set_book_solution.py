#!/usr/bin/env python3
"""Запись выверенного разбора Demidova в БД.

Эталонный ключ берётся из BookTask.answer автоматически.
Флаг --answer нужен только если хотите ЯВНО поменять ключ.

Примеры:
  # обычный случай — только разбор, ключ из БД
  python scripts/set_book_solution.py \\
    --year 2025 --variant 12 --task 24 \\
    --solution-file scripts/solutions_2025/v12_t24.md

  # пакетно залить всю папку (ответы только из БД)
  python scripts/set_book_solution.py \\
    --year 2025 --from-dir scripts/solutions_2025

  # явная правка ключа (редко)
  python scripts/set_book_solution.py \\
    --year 2025 --variant 12 --task 24 \\
    --answer "50 кДж" \\
    --solution-file scripts/solutions_2025/v12_t24.md
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from database import BookAuthor, SessionLocal  # noqa: E402
from services.manual_book_solution import (  # noqa: E402
    import_solutions_dir,
    set_manual_book_solution,
)


def _read_solution(args: argparse.Namespace) -> str:
    chunks: list[str] = []
    if args.solution:
        chunks.append(args.solution)
    if args.solution_file:
        path = Path(args.solution_file).expanduser()
        chunks.append(path.read_text(encoding="utf-8"))
    if args.stdin:
        chunks.append(sys.stdin.read())
    return "\n\n".join(part.strip() for part in chunks if part and part.strip()).strip()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description=(
            "Записать разбор в BookTaskSolution (source=manual). "
            "Ключ берётся из BookTask.answer в БД; --answer необязателен."
        )
    )
    p.add_argument("--variant", type=int, default=None, help="Номер варианта")
    p.add_argument("--task", type=int, default=None, help="Номер задачи (напр. 22)")
    p.add_argument(
        "--answer",
        default=None,
        help="Явно задать/поменять эталон (по умолчанию берётся из БД)",
    )
    p.add_argument("--solution", default=None, help="Markdown-текст решения")
    p.add_argument(
        "--solution-file",
        default=None,
        help="Путь к файлу с Markdown-решением",
    )
    p.add_argument(
        "--from-dir",
        default=None,
        help="Залить все vN_tM.md из папки (ключи только из БД)",
    )
    p.add_argument(
        "--stdin",
        action="store_true",
        help="Дочитать решение из stdin",
    )
    p.add_argument(
        "--image",
        default=None,
        help="Картинка решения: копируется в static/media и вшивается в Markdown",
    )
    p.add_argument("--year", type=int, default=2026, help="Год сборника (по умолчанию 2026)")
    p.add_argument(
        "--no-sync-json",
        action="store_true",
        help="Не обновлять books/demidova_*_vN.json (только при смене ключа)",
    )
    p.add_argument(
        "--no-sync-keys",
        action="store_true",
        help="Не обновлять answer_keys_part2 (только при смене ключа)",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Проверить задачу и показать план без записи в БД/файлы",
    )
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    db = SessionLocal()
    try:
        if args.from_dir:
            results = import_solutions_dir(
                db,
                directory=Path(args.from_dir),
                book_year=args.year,
                book_author=BookAuthor.DEMIDOVA,
                sync_json=not args.no_sync_json,
                sync_keys=not args.no_sync_keys,
                dry_run=args.dry_run,
            )
            print(json.dumps([r.as_dict() for r in results], ensure_ascii=False, indent=2))
            print(
                f"OK: залито {len(results)} разборов из {args.from_dir} "
                f"(ключи из БД, year={args.year})",
                file=sys.stderr,
            )
            return 0

        if args.variant is None or args.task is None:
            print("Ошибка: нужны --variant и --task (или --from-dir)", file=sys.stderr)
            return 2

        solution = _read_solution(args)
        image = Path(args.image) if args.image else None
        if not solution and image is None:
            print(
                "Ошибка: передайте --solution / --solution-file / --stdin и/или --image",
                file=sys.stderr,
            )
            return 2

        result = set_manual_book_solution(
            db,
            variant=args.variant,
            task=args.task,
            answer=args.answer,
            solution_text=solution,
            book_year=args.year,
            book_author=BookAuthor.DEMIDOVA,
            image_path=image,
            sync_json=not args.no_sync_json,
            sync_keys=not args.no_sync_keys,
            dry_run=args.dry_run,
        )
    except (LookupError, ValueError, FileNotFoundError) as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()

    print(json.dumps(result.as_dict(), ensure_ascii=False, indent=2))
    if args.dry_run:
        print("(dry-run: ничего не записано)", file=sys.stderr)
    else:
        print(
            f"OK: вариант {result.variant}, задача {result.task} "
            f"→ key[{result.answer_source}]={result.answer!r}"
            f"{' (updated)' if result.answer_updated else ''}, "
            f"source={result.solution_source}",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
