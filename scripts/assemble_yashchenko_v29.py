#!/usr/bin/env python3
"""Сборка JSON варианта 29 Ященко 2025 (уникальный контент, вычитка по PDF)."""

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
TEXTS_PATH = Path(__file__).with_name("_y25_texts_v29.json")
BATCH_JSON = BOOKS / "yashchenko_2025_v29.json"
VARIANT = 29

META_BATCH = {
    "subject": "math",
    "book_author": "yashchenko",
    "book_year": 2025,
    "title": "ЕГЭ. Профильная математика. 36 вариантов. Ященко (вариант 29)",
}

META_MERGED = {
    "subject": "math",
    "book_author": "yashchenko",
    "book_year": 2025,
    "title": "ЕГЭ. Профильная математика. 36 вариантов. Ященко (варианты 1–29)",
}

# Ключи: стр. 169 сборника 2025 (вариант 29)
ANSWERS: dict[int, str] = {
    1: "3",
    2: "2",
    3: "15 625",
    4: "0,01",
    5: "0,28",
    6: "-12",
    7: "144",
    8: "-1",
    9: "756",
    10: "20",
    11: "-3",
    12: "9",
    13: "а) $\\dfrac{\\pi}{4} + \\dfrac{\\pi}{2}n, n \\in \\mathbb{Z}; \\dfrac{\\pi}{6} + 2\\pi k, k \\in \\mathbb{Z}; \\dfrac{5\\pi}{6} + 2\\pi m, m \\in \\mathbb{Z}$; б) $\\dfrac{13\\pi}{4}; \\dfrac{15\\pi}{4}; \\dfrac{25\\pi}{6}; \\dfrac{17\\pi}{4}$",
    14: "б) $\\operatorname{arctg}(\\sqrt{6} + 2\\sqrt{3})$",
    15: "$(-\\infty; -1)$",
    16: "7 млн рублей",
    17: "б) $\\dfrac{2\\sqrt{69}}{3}$",
    18: "$\\{-5\\} \\cup \\left[-\\dfrac{50}{23}; -\\dfrac{45}{23}\\right] \\cup \\left(\\dfrac{11}{3}; \\dfrac{13}{3}\\right)$",
    19: "а) да; б) нет; в) 176",
}

PRIOR_BATCHES = [
    BOOKS / "yashchenko_2025_v1_v10.json",
    BOOKS / "yashchenko_2025_v11_v20.json",
    BOOKS / "yashchenko_2025_v21_v26.json",
    BOOKS / "yashchenko_2025_v27.json",
    BOOKS / "yashchenko_2025_v28.json",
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
