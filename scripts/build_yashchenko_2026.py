#!/usr/bin/env python3
"""Сборка JSON для сборника Ященко 2026 (проф. математика).

Структура PDF (215 стр.):
  — варианты 1–36: по 4 страницы на вариант (задания 1–19);
  — ответы: стр. 146–163 (по 2 варианта на страницу, варианты 1–36);
  — решения: стр. 164–212.

В bot.db импортируются варианты 1–36 (BOOK_VARIANTS).

Использование:
  python scripts/build_yashchenko_2026.py --sync-images
  python scripts/build_yashchenko_2026.py --extract-answers
  python scripts/build_yashchenko_2026.py --render 1 2
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PDF_CANDIDATES = [
    ROOT.parent / "books" / "yashenko_2026.pdf",
    Path("/media/m/1AA0991DA0990085/tutor/books/yashenko_2026.pdf"),
]
IMAGES_SRC = ROOT.parent / "books" / "yashenko_2026"
IMAGES_DST = ROOT / "static" / "media" / "books" / "yashchenko" / "2026"
BOOKS_DIR = ROOT / "books"
ANSWER_KEYS_PATH = ROOT / "data" / "books" / "answer_keys_yashchenko_2026.json"

TASKS_PER_VARIANT = 19
MAX_VARIANT = 36
PAGES_PER_VARIANT = 4
# PDF page index (0-based) первой страницы варианта v
VARIANT_FIRST_PAGE_IDX = lambda v: 1 + (v - 1) * PAGES_PER_VARIANT
# Номер печатной страницы с ответами (1-based) для пары вариантов
ANSWER_PAGE_START = 146


def find_pdf() -> Path:
    for candidate in PDF_CANDIDATES:
        if candidate.exists():
            return candidate
    raise FileNotFoundError(f"PDF не найден: {PDF_CANDIDATES}")


def sync_images() -> int:
    IMAGES_DST.mkdir(parents=True, exist_ok=True)
    if not IMAGES_SRC.exists():
        raise FileNotFoundError(IMAGES_SRC)
    count = 0
    for src in sorted(IMAGES_SRC.glob("*.png")):
        dst = IMAGES_DST / src.name
        if not dst.exists() or src.stat().st_mtime > dst.stat().st_mtime:
            shutil.copy2(src, dst)
        count += 1
    print(f"[IMAGES] {count} PNG → {IMAGES_DST}")
    return count


def variant_page_range(variant: int) -> tuple[int, int]:
    start = VARIANT_FIRST_PAGE_IDX(variant)
    return start, start + PAGES_PER_VARIANT - 1


def answer_page_for_variant(variant: int) -> int:
    return ANSWER_PAGE_START + (variant - 1) // 2


def render_pages(variants: list[int], dpi_scale: float = 2.0) -> None:
    import fitz

    pdf = fitz.open(find_pdf())
    out = ROOT / "data" / "books" / ".ocr_cache" / "yashchenko_2026"
    out.mkdir(parents=True, exist_ok=True)
    matrix = fitz.Matrix(dpi_scale, dpi_scale)

    for v in variants:
        start, end = variant_page_range(v)
        for idx in range(start, end + 1):
            if idx >= len(pdf):
                continue
            dest = out / f"v{v}_p{idx + 1}.png"
            if not dest.exists():
                pdf[idx].get_pixmap(matrix=matrix).save(dest)
                print(f"[RENDER] v{v} → {dest.name}")

    pdf.close()


def image_path(variant: int, task: int) -> str | None:
    """Графики только для заданий 1, 2, 3, 8, 11 (если файл есть)."""
    for num in (task,):
        rel = IMAGES_DST / f"v{variant}_{num}.png"
        if rel.exists():
            return f"../static/media/books/yashchenko/2026/v{variant}_{num}.png"
    return None


def load_answer_keys() -> dict:
    if ANSWER_KEYS_PATH.exists():
        return json.loads(ANSWER_KEYS_PATH.read_text(encoding="utf-8"))
    return {"variants": {}}


def merge_variant_json(meta: dict, variant: int, tasks: list[dict]) -> Path:
    out_path = BOOKS_DIR / f"yashchenko_2026_v{variant}.json"
    payload = {
        "meta": meta,
        "variants": [{"variant_number": variant, "tasks": tasks}],
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[JSON] {out_path}")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Сборка Ященко 2026")
    parser.add_argument("--sync-images", action="store_true", help="Копировать PNG в static/")
    parser.add_argument("--render", nargs="*", type=int, metavar="V", help="Рендер страниц вариантов")
    parser.add_argument("--list-pages", type=int, metavar="V", help="Показать диапазон PDF-страниц")
    args = parser.parse_args()

    if args.sync_images:
        sync_images()

    if args.list_pages:
        start, end = variant_page_range(args.list_pages)
        ans = answer_page_for_variant(args.list_pages)
        print(
            f"Вариант {args.list_pages}: PDF idx {start}–{end} "
            f"(стр. {start + 1}–{end + 1}), ответы ~стр. {ans}"
        )

    if args.render is not None:
        variants = args.render if args.render else list(range(1, MAX_VARIANT + 1))
        render_pages(variants)


if __name__ == "__main__":
    main()
