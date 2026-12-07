#!/usr/bin/env python3
"""Импорт задач из сборников Демидовой (физика) и Ященко (проф. математика)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from dotenv import load_dotenv

from database import Base, SessionLocal, sync_engine
from parsers.book_parser import BOOKS_DATA_DIR, BookImportError, import_book_file

load_dotenv()

BOOKS_DIRS = [
    ROOT_DIR / "books",
    BOOKS_DATA_DIR,
]

# Служебные каталоги внутри data/books — не сканируем.
_SKIP_DIR_NAMES = {
    ".crop_cache",
    ".ocr_cache",
    ".clean_cache",
    ".rebuild_preview",
    "__pycache__",
}

_SKIP_NAME_PREFIXES = (
    "ai_answer_",
    "answer_keys_",
    "answers_",
    "text_overrides_",
    ".",
)
_SKIP_NAME_SUBSTRINGS = (
    "checkpoint",
    "mismatch",
    "false_positive",
    "real_errors",
    "still_wrong",
    "fixed.json",
)

# Одиночный вариант: demidova_2026_v11.json
_SINGLE_VARIANT_RE = re.compile(
    r"^(demidova|yashchenko)_(\d{4})_v(\d+)\.json$",
    re.IGNORECASE,
)
# Пакет: demidova_2026_v7_v16.json — устаревшие копии часто затирают singles.
_MULTI_VARIANT_RE = re.compile(
    r"^(demidova|yashchenko)_(\d{4})_v(\d+)_v(\d+)\.json$",
    re.IGNORECASE,
)
# Заглушки вроде demidova_physics_2026.json
_PHYSICS_STUB_RE = re.compile(
    r"^(demidova|yashchenko)_physics_\d{4}\.json$",
    re.IGNORECASE,
)


def _iter_json_files(directory: Path) -> list[Path]:
    """Рекурсивный обход JSON, без служебных кэш-папок."""
    if not directory.is_dir():
        return []
    result: list[Path] = []
    for path in sorted(directory.rglob("*.json")):
        if any(part in _SKIP_DIR_NAMES for part in path.parts):
            continue
        result.append(path)
    return result


def classify_book_json(path: Path) -> str | None:
    """'single' | 'multi' | 'stub' | None (не книга)."""
    name = path.name
    lower = name.lower()
    if any(lower.startswith(p) for p in _SKIP_NAME_PREFIXES):
        return None
    if any(s in lower for s in _SKIP_NAME_SUBSTRINGS):
        return None
    if _PHYSICS_STUB_RE.match(name):
        return "stub"
    if _SINGLE_VARIANT_RE.match(name):
        return "single"
    if _MULTI_VARIANT_RE.match(name):
        return "multi"
    # Прочие demidova_/yashchenko_ JSON (например demidova_2026_v1_v2.json уже multi)
    if re.match(r"^(demidova|yashchenko)_.+\.json$", name, re.IGNORECASE):
        return "multi"
    return None


def is_book_variant_json(path: Path) -> bool:
    return classify_book_json(path) is not None


def parse_author_year_variant(path: Path) -> tuple[str | None, int | None, int | None]:
    name = path.name
    m = _SINGLE_VARIANT_RE.match(name)
    if m:
        return m.group(1).lower(), int(m.group(2)), int(m.group(3))
    m = _MULTI_VARIANT_RE.match(name)
    if m:
        return m.group(1).lower(), int(m.group(2)), None
    m = re.match(
        r"^(demidova|yashchenko)_(\d{4})",
        name,
        re.IGNORECASE,
    )
    if m:
        return m.group(1).lower(), int(m.group(2)), None
    return None, None, None


def collect_book_files(
    explicit: list[Path],
    *,
    include_packages: bool = False,
    include_stubs: bool = False,
    author: str | None = None,
    year: int | None = None,
    variant: int | None = None,
) -> list[Path]:
    if explicit:
        return [Path(path).resolve() for path in explicit]

    found: dict[str, Path] = {}
    for directory in BOOKS_DIRS:
        for path in _iter_json_files(directory):
            kind = classify_book_json(path)
            if kind is None:
                continue
            if kind == "multi" and not include_packages:
                continue
            if kind == "stub" and not include_stubs:
                continue

            file_author, file_year, file_variant = parse_author_year_variant(path)
            if author and (file_author or "") != author.lower():
                continue
            if year is not None and file_year != year:
                continue
            if variant is not None:
                if file_variant is not None and file_variant != variant:
                    continue
                if file_variant is None:
                    # Пакет: оставляем только если фильтр variant не задан
                    # (для multi без точного номера — пропускаем при --variant).
                    continue

            # Приоритет: books/ > data/books/; при равном — более новый mtime.
            key = path.name.lower()
            prev = found.get(key)
            if prev is None:
                found[key] = path
                continue

            def _score(candidate: Path) -> tuple[int, float]:
                try:
                    candidate.resolve().relative_to((ROOT_DIR / "books").resolve())
                    root_rank = 2
                except ValueError:
                    root_rank = 1
                try:
                    mtime = candidate.stat().st_mtime
                except OSError:
                    mtime = 0.0
                return root_rank, mtime

            if _score(path) >= _score(prev):
                found[key] = path

    files = list(found.values())

    def sort_key(p: Path) -> tuple:
        kind = classify_book_json(p) or "z"
        # Сначала пакеты (если включены), потом singles — чтобы актуальные
        # одиночные файлы перезаписывали устаревшие пакеты в БД.
        kind_order = {"multi": 0, "stub": 1, "single": 2}.get(kind, 9)
        author_k, year_k, var_k = parse_author_year_variant(p)
        return (kind_order, author_k or "", year_k or 0, var_k or 0, p.name.lower())

    return sorted(files, key=sort_key)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Импорт задач из JSON сборников (Демидова / Ященко)"
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help="Явные пути к JSON. Без аргументов — сканирование books/ и data/books/.",
    )
    parser.add_argument(
        "--include-packages",
        action="store_true",
        help=(
            "Также импортировать пакеты vN_vM.json. По умолчанию выключено: "
            "пакеты устаревают и затирают одиночные варианты (напр. v11)."
        ),
    )
    parser.add_argument(
        "--include-stubs",
        action="store_true",
        help="Импортировать заглушки demidova_physics_YYYY.json",
    )
    parser.add_argument(
        "--author",
        choices=("demidova", "yashchenko"),
        help="Только указанный автор (demidova = физика).",
    )
    parser.add_argument("--year", type=int, help="Только указанный год (напр. 2026).")
    parser.add_argument(
        "--variant",
        type=int,
        help="Только одиночный файл указанного варианта (напр. 11).",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="Только показать список файлов к импорту, без записи в БД.",
    )
    args = parser.parse_args()

    files = collect_book_files(
        [Path(p) for p in args.paths],
        include_packages=args.include_packages,
        include_stubs=args.include_stubs,
        author=args.author,
        year=args.year,
        variant=args.variant,
    )
    if not files:
        raise SystemExit(
            "JSON файлы сборников не найдены в: "
            + ", ".join(str(d) for d in BOOKS_DIRS)
            + "\nПодсказка: одиночные файлы вроде books/demidova_2026_v11.json; "
            "пакеты vN_vM по умолчанию пропускаются (см. --include-packages)."
        )

    demidova_files = [p for p in files if "demidova" in p.name.lower()]
    yash_files = [p for p in files if "yashchenko" in p.name.lower()]
    print(
        f"[PLAN] К импорту: {len(files)} файл(ов) "
        f"(demidova/физика: {len(demidova_files)}, "
        f"yashchenko/математика: {len(yash_files)})"
    )
    print(
        "[PLAN] Каталоги: "
        + ", ".join(str(d) for d in BOOKS_DIRS if d.is_dir())
    )
    for path in files:
        kind = classify_book_json(path) or "?"
        print(f"[FILE] ({kind}) {path}")

    if args.list:
        return

    Base.metadata.create_all(sync_engine)

    db = SessionLocal()
    try:
        total_created = 0
        total_updated = 0
        total_failed = 0
        for file_path in files:
            kind = classify_book_json(file_path) or "?"
            print(f"[IMPORT] ({kind}) {file_path}")
            try:
                stats = import_book_file(db, file_path)
                total_created += stats["created"]
                total_updated += stats["updated"]
                print(
                    f"[OK] {file_path.name}: "
                    f"+{stats['created']} / ~{stats['updated']}"
                )
            except (BookImportError, OSError, ValueError, json.JSONDecodeError) as exc:
                total_failed += 1
                print(f"[SKIP] {file_path.name}: {exc}")
            except Exception as exc:
                total_failed += 1
                print(f"[SKIP] {file_path.name}: {exc}")
        print(
            f"[DONE] Создано {total_created}, обновлено {total_updated}"
            + (f", пропущено {total_failed}" if total_failed else "")
        )
    finally:
        db.close()


if __name__ == "__main__":
    main()
