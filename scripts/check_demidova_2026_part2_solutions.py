#!/usr/bin/env python3
"""[ОТМЕНЁН] Автопроверка части 2 Demidova 2026 через OCR-парсинг решений.

OCR даёт слишком много ложных срабатываний. Вместо этого используйте
ручную запись идеальных разборов:

  python scripts/set_book_solution.py \\
    --variant 2 --task 22 --answer "4 м/с" --solution-file sol.md

или POST /api/admin/book-tasks/manual-solution

Скрипт оставлен только для редкой диагностики (--i-know-legacy).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="[ОТМЕНЁН] OCR-проверка решений Demidova 2026 part2"
    )
    parser.add_argument(
        "--i-know-legacy",
        action="store_true",
        help="Запустить устаревшую проверку (не рекомендуется)",
    )
    # Сохраняем старые флаги, чтобы --help / чужие вызовы не ломались до guard.
    parser.add_argument("--variants", default="1-30")
    parser.add_argument("--refresh-solutions", action="store_true")
    parser.add_argument("--report", type=Path, default=None)
    args, _unknown = parser.parse_known_args(argv)

    if not args.i_know_legacy:
        print(
            "ОТМЕНЕНО: автоматическая сверка OCR-решений с ключом отключена "
            "(много ложных срабатываний на формулах).\n"
            "Записывайте разборы вручную:\n"
            "  python scripts/set_book_solution.py "
            "--variant N --task M --answer '…' --solution-file sol.md\n"
            "или POST /api/admin/book-tasks/manual-solution\n\n"
            "Для legacy-прогона добавьте --i-know-legacy.",
            file=sys.stderr,
        )
        return 2

    from scripts import check_demidova_2026_part2_solutions_legacy as legacy

    filtered = [a for a in (argv if argv is not None else sys.argv[1:]) if a != "--i-know-legacy"]
    return legacy.main(filtered)


if __name__ == "__main__":
    raise SystemExit(main())
