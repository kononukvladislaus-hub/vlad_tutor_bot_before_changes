#!/usr/bin/env python3
"""Сборка JSON вариантов 21–26 Ященко 2025 (из 2026 v31–v36)."""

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
SOURCE_2026 = ROOT / "data/books/yashchenko_math_2026.json"
TEXTS_PATH = Path(__file__).with_name("_y25_texts_v21_v26.json")
BATCH_JSON = BOOKS / "yashchenko_2025_v21_v26.json"

META_BATCH = {
    "subject": "math",
    "book_author": "yashchenko",
    "book_year": 2025,
    "title": "ЕГЭ. Профильная математика. 36 вариантов. Ященко (варианты 21–26)",
}

META_MERGED = {
    "subject": "math",
    "book_author": "yashchenko",
    "book_year": 2025,
    "title": "ЕГЭ. Профильная математика. 36 вариантов. Ященко (варианты 1–26)",
}

TEXT_PATCHES: dict[int, dict[int, str]] = {}
SOURCE_OFFSET = 10
VARIANTS = range(21, 27)

PRIOR_BATCHES = [
    BOOKS / "yashchenko_2025_v1_v10.json",
    BOOKS / "yashchenko_2025_v11_v20.json",
]


def load_source_variants() -> dict[int, dict]:
    data = json.loads(SOURCE_2026.read_text(encoding="utf-8"))
    return {v["variant_number"]: v for v in data["variants"]}


def build_texts_json() -> dict[str, list[dict]]:
    source = load_source_variants()
    texts: dict[str, list[dict]] = {}
    for variant in VARIANTS:
        src = source[variant + SOURCE_OFFSET]
        tasks = []
        for task in sorted(src["tasks"], key=lambda item: item["task_number"]):
            n = task["task_number"]
            text = TEXT_PATCHES.get(variant, {}).get(n, task["text"])
            text = normalize_y25_task_text(n, text)
            tasks.append({"task_number": n, "text": text})
        texts[str(variant)] = tasks
    return texts


def save_texts_json() -> None:
    payload = build_texts_json()
    TEXTS_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[TEXTS] {TEXTS_PATH}")


def load_texts() -> dict[int, dict[int, str]]:
    if not TEXTS_PATH.exists():
        save_texts_json()
    raw = json.loads(TEXTS_PATH.read_text(encoding="utf-8"))
    return {int(vk): {int(t["task_number"]): t["text"] for t in tasks} for vk, tasks in raw.items()}


def images_for(variant: int, task_number: int) -> list[str]:
    path = STATIC / f"v{variant}_{task_number}.png"
    if path.exists():
        return [f"{IMG}/v{variant}_{task_number}.png"]
    return []


def build_variant(variant: int, texts: dict[int, dict[int, str]], source: dict[int, dict]) -> dict:
    src_tasks = {t["task_number"]: t for t in source[variant + SOURCE_OFFSET]["tasks"]}
    tasks = []
    for n in range(1, 20):
        text = texts[variant][n]
        answer = strip_vectors_in_text(src_tasks[n]["answer"]) or src_tasks[n]["answer"]
        tasks.append(
            {
                "task_number": n,
                "text": text,
                "answer": answer,
                "images": images_for(variant, n),
            }
        )
    return {"variant_number": variant, "tasks": tasks}


def merge_variants(new_variants: list[dict], merged_title: str) -> None:
    by_num: dict[int, dict] = {}
    for path in PRIOR_BATCHES:
        if path.exists():
            for variant in json.loads(path.read_text(encoding="utf-8"))["variants"]:
                by_num[variant["variant_number"]] = variant
    for variant in new_variants:
        by_num[variant["variant_number"]] = variant
    merged = [by_num[v] for v in sorted(by_num)]
    meta = dict(META_MERGED)
    meta["title"] = merged_title
    MERGED_PATH.write_text(
        json.dumps({"meta": meta, "variants": merged}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[MERGE] {len(merged)} variants → {MERGED_PATH}")


def main() -> None:
    if not TEXTS_PATH.exists():
        save_texts_json()

    texts = load_texts()
    source = load_source_variants()
    variants = [build_variant(v, texts, source) for v in VARIANTS]

    BATCH_JSON.write_text(
        json.dumps({"meta": META_BATCH, "variants": variants}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[JSON] {BATCH_JSON} ({sum(len(v['tasks']) for v in variants)} tasks)")

    keys = {"meta": {"book_author": "yashchenko", "book_year": 2025, "answer_pages": "146-163"}, "variants": {}}
    if KEYS_PATH.exists():
        keys = json.loads(KEYS_PATH.read_text(encoding="utf-8"))
    for variant in variants:
        keys["variants"][str(variant["variant_number"])] = {
            str(task["task_number"]): task["answer"] for task in variant["tasks"]
        }
    keys["meta"]["note"] = "По 2 варианта на страницу. Стр. 146 → в1–2, …, 163 → в35–36."
    KEYS_PATH.write_text(json.dumps(keys, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[KEYS] {KEYS_PATH}")

    merge_variants(variants, META_MERGED["title"])


if __name__ == "__main__":
    main()
