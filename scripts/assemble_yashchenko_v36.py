#!/usr/bin/env python3
"""Сборка JSON варианта 36 Ященко 2025 (уникальный контент, вычитка по PDF)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from parsers.vector_latex import strip_vectors_in_text
from scripts.y25_latex_normalize import normalize_y25_task_text

IMG = "../static/media/books/yashchenko/2025"
STATIC = ROOT / "static/media/books/yashchenko/2025"
BOOKS = ROOT / "books"
KEYS_PATH = ROOT / "data/books/answer_keys_yashchenko_2025.json"
MERGED_PATH = ROOT / "data/books/yashchenko_math_2025.json"
TEXTS_PATH = Path(__file__).with_name("_y25_texts_v36.json")
BATCH_JSON = BOOKS / "yashchenko_2025_v36.json"
VARIANT = 36

META_BATCH = {
    "subject": "math",
    "book_author": "yashchenko",
    "book_year": 2025,
    "title": "ЕГЭ. Профильная математика. 36 вариантов. Ященко (вариант 36)",
}

META_MERGED = {
    "subject": "math",
    "book_author": "yashchenko",
    "book_year": 2025,
    "title": "ЕГЭ. Профильная математика. 36 вариантов. Ященко (полный сборник)",
}

# Ключи: стр. 172 сборника 2025 (вариант 36)
ANSWERS: dict[int, str] = {
    1: "12",
    2: "-108",
    3: "192",
    4: "0,29",
    5: "0,02",
    6: "-8",
    7: "0,125",
    8: "4",
    9: "1,16",
    10: "1",
    11: "-15",
    12: "5",
    13: "а) $\\dfrac{\\pi}{2} + \\pi k, k \\in \\mathbb{Z}; \\dfrac{3\\pi}{4} + \\pi n, n \\in \\mathbb{Z}$; б) $\\dfrac{7\\pi}{2}; \\dfrac{15\\pi}{4}; \\dfrac{9\\pi}{2}$",
    14: "б) $\\operatorname{arccos}\\dfrac{2\\sqrt{210}}{35}$",
    15: "$(-\\infty; -0{,}5)$",
    16: "19",
    17: "б) 8",
    18: "$[-1; 1{,}5\\sqrt[4]{4} - 2]$",
    19: "а) да; б) нет; в) 80",
}

PRIOR_BATCHES = [
    BOOKS / "yashchenko_2025_v1_v10.json",
    BOOKS / "yashchenko_2025_v11_v20.json",
    BOOKS / "yashchenko_2025_v21_v26.json",
    BOOKS / "yashchenko_2025_v27.json",
    BOOKS / "yashchenko_2025_v28.json",
    BOOKS / "yashchenko_2025_v29.json",
    BOOKS / "yashchenko_2025_v30.json",
    BOOKS / "yashchenko_2025_v31.json",
    BOOKS / "yashchenko_2025_v32.json",
    BOOKS / "yashchenko_2025_v33.json",
    BOOKS / "yashchenko_2025_v34.json",
    BOOKS / "yashchenko_2025_v35.json",
]


def load_texts() -> dict[int, str]:
    raw = json.loads(TEXTS_PATH.read_text(encoding="utf-8"))
    tasks = raw[str(VARIANT)]
    return {int(t["task_number"]): normalize_y25_task_text(int(t["task_number"]), t["text"]) for t in tasks}


def images_for(task_number: int) -> list[str]:
    path = STATIC / f"v{VARIANT}_{task_number}.png"
    if path.exists():
        return [f"{IMG}/v{VARIANT}_{task_number}.png"]
    return []


def build_variant() -> dict:
    texts = load_texts()
    tasks = []
    for n in range(1, 20):
        answer = strip_vectors_in_text(ANSWERS[n]) or ANSWERS[n]
        tasks.append(
            {
                "task_number": n,
                "text": texts[n],
                "answer": answer,
                "images": images_for(n),
            }
        )
    return {"variant_number": VARIANT, "tasks": tasks}


def merge_variants(new_variant: dict) -> None:
    by_num: dict[int, dict] = {}
    for path in PRIOR_BATCHES:
        if not path.exists():
            continue
        for variant in json.loads(path.read_text(encoding="utf-8"))["variants"]:
            by_num[variant["variant_number"]] = variant
    by_num[new_variant["variant_number"]] = new_variant
    merged = [by_num[v] for v in sorted(by_num)]
    MERGED_PATH.write_text(
        json.dumps({"meta": META_MERGED, "variants": merged}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[MERGE] {len(merged)} variants → {MERGED_PATH}")


def main() -> None:
    variant = build_variant()
    BATCH_JSON.write_text(
        json.dumps({"meta": META_BATCH, "variants": [variant]}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[JSON] {BATCH_JSON} ({len(variant['tasks'])} tasks)")

    keys = {"meta": {"book_author": "yashchenko", "book_year": 2025, "answer_pages": "146-163"}, "variants": {}}
    if KEYS_PATH.exists():
        keys = json.loads(KEYS_PATH.read_text(encoding="utf-8"))
    keys["variants"][str(VARIANT)] = {str(t["task_number"]): t["answer"] for t in variant["tasks"]}
    keys["meta"]["note"] = "По 2 варианта на страницу. Стр. 146 → v1–2, …, 163 → v35–36."
    KEYS_PATH.write_text(json.dumps(keys, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[KEYS] {KEYS_PATH}")

    merge_variants(variant)


if __name__ == "__main__":
    main()
