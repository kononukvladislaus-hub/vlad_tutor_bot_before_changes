#!/usr/bin/env python3
"""Сборка JSON вариантов 1–10 Ященко 2025.

Тексты выверены по PDF 2025; база — варианты 11–20 сборника 2026 (тот же контент)
с патчами там, где PDF 2025 отличается.
"""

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
TEXTS_PATH = Path(__file__).with_name("_y25_texts_v1_v10.json")

META = {
    "subject": "math",
    "book_author": "yashchenko",
    "book_year": 2025,
    "title": "ЕГЭ. Профильная математика. 36 вариантов. Ященко (варианты 1–10)",
}

# Отличия PDF 2025 от соответствующих вариантов 2026 (v2025 = v2026 - 10)
TEXT_PATCHES: dict[int, dict[int, str]] = {
    1: {
        18: (
            "Найдите все значения $a$, при каждом из которых площадь фигуры, "
            "ограниченной линиями $y = -\\dfrac{a}{2}x + 2a$ и $y = a|x| + |a|$, "
            "будет меньше 7, но не меньше 3."
        ),
        19: (
            "На координатной прямой отмечены целые числа. Митя играет в следующую игру: "
            "фишка стоит на отметке 0; Митя бросает игральный кубик и сдвигает фишку "
            "на выпавшее число очков вправо (положительное направление прямой), если выпадает "
            "чётное число очков, и влево (отрицательное направление прямой), если выпадает "
            "нечётное число очков. Через некоторое время Митя закончил игру.\n"
            "а) Может ли фишка оказаться на отметке «-50», если Митя 30 раз бросил кубик?\n"
            "б) Известно, что чётное число очков выпадало столько же раз, сколько и нечётное "
            "число очков. Какое наименьшее число бросков кубика понадобится, чтобы фишка "
            "оказалась на отметке «-50»?\n"
            "в) Известно, что чётное число очков выпадало столько же раз, сколько и нечётное "
            "число очков. Какое наименьшее число бросков кубика понадобится, чтобы фишка "
            "оказалась на отметке «-55», если также известно, что при бросании кубика каждая "
            "грань выпадала хотя бы один раз, но любые две грани не выпадали одинаковое "
            "количество раз."
        ),
    },
}

SOURCE_OFFSET = 10


def load_source_variants() -> dict[int, dict]:
    data = json.loads(SOURCE_2026.read_text(encoding="utf-8"))
    by_num = {v["variant_number"]: v for v in data["variants"]}
    return by_num


def build_texts_json() -> dict[str, list[dict]]:
    source = load_source_variants()
    texts: dict[str, list[dict]] = {}
    for variant in range(1, 11):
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
        answer = normalize_y25_task_text(n, answer) if n == 7 else strip_vectors_in_text(answer)
        tasks.append(
            {
                "task_number": n,
                "text": text,
                "answer": answer,
                "images": images_for(variant, n),
            }
        )
    return {"variant_number": variant, "tasks": tasks}


def main() -> None:
    if not TEXTS_PATH.exists():
        save_texts_json()

    texts = load_texts()
    source = load_source_variants()
    variants = [build_variant(v, texts, source) for v in range(1, 11)]

    out_path = BOOKS / "yashchenko_2025_v1_v10.json"
    out_path.write_text(
        json.dumps({"meta": META, "variants": variants}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[JSON] {out_path} ({sum(len(v['tasks']) for v in variants)} tasks)")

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

    MERGED_PATH.write_text(
        json.dumps({"meta": META, "variants": variants}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[MERGE] {len(variants)} variants → {MERGED_PATH} (batch only; full merge in assemble_yashchenko_v11_v20.py)")


if __name__ == "__main__":
    main()
