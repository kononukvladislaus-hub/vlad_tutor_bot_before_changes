#!/usr/bin/env python3
"""Импорт открытого банка ФИПИ: профильная математика ЕГЭ.

Использует proj=AC437B34557F88EA4115D2F374B0A07B («Математика. Профильный уровень»).
Перед импортом проверяется, что банк не базовый (E040...).

Примеры:
  python import_math.py --clean --insecure
  python import_math.py --insecure --theme 7.1
"""

from __future__ import annotations

import argparse
import os

from dotenv import load_dotenv

from database import TaskSubject, clean_subject_data
from parser import DEFAULT_PROJ_MATH, FipiParser

load_dotenv()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Импорт задач ФИПИ по профильной математике",
    )
    parser.add_argument(
        "--proj",
        default=os.getenv("FIPI_MATH_PROJ", DEFAULT_PROJ_MATH),
        help=(
            "ID проекта профильной математики на ege.fipi.ru "
            f"(по умолчанию {DEFAULT_PROJ_MATH})"
        ),
    )
    parser.add_argument(
        "--page-size",
        type=int,
        default=int(os.getenv("FIPI_PAGE_SIZE", "10")),
    )
    parser.add_argument(
        "--theme",
        action="append",
        dest="themes",
        help="Код темы КЭС. Можно указать несколько раз.",
    )
    parser.add_argument(
        "--cookie",
        default=os.getenv("FIPI_COOKIE"),
    )
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="Отключить проверку SSL-сертификата",
    )
    parser.add_argument(
        "--update-existing",
        action="store_true",
        help="Обновить content_html у уже импортированных задач",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Удалить из БД все темы и задачи subject=math перед импортом",
    )
    args = parser.parse_args()

    if args.clean:
        stats = clean_subject_data(TaskSubject.MATH)
        print(
            "[CLEAN] Удалено из math: "
            f"{stats['topics']} тем, {stats['tasks']} задач, "
            f"{stats['attempts']} попыток, {stats['solutions']} решений"
        )

    FipiParser(
        proj=args.proj,
        subject=TaskSubject.MATH,
        page_size=args.page_size,
        verify_ssl=not args.insecure,
        cookie=args.cookie,
    ).run(themes_filter=args.themes, update_existing=args.update_existing)


if __name__ == "__main__":
    main()
