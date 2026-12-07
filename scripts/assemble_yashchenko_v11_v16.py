#!/usr/bin/env python3
"""Сборка JSON вариантов 11–16 Ященко 2026."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from parsers.vector_latex import strip_vectors_in_text

IMG = "../static/media/books/yashchenko/2026"
STATIC = ROOT / "static/media/books/yashchenko/2026"
BOOKS = ROOT / "books"
KEYS_PATH = ROOT / "data/books/answer_keys_yashchenko_2026.json"
MERGED_PATH = ROOT / "data/books/yashchenko_math_2026.json"

META = {
    "subject": "math",
    "book_author": "yashchenko",
    "book_year": 2026,
    "title": "ЕГЭ. Профильная математика. 36 вариантов. Ященко (варианты 11–16)",
}

# Тексты заданий (вычитка по PDF)
TEXTS: dict[int, dict[int, str]] = {}

def _load_texts():
    data_path = Path(__file__).with_name("_y26_texts_v11_v16.json")
    raw = json.loads(data_path.read_text(encoding="utf-8"))
    for vk, tasks in raw.items():
        TEXTS[int(vk)] = {int(t["task_number"]): t["text"] for t in tasks}

ANSWERS: dict[int, dict[int, str]] = {
    11: {
        1: "28,8", 2: "30", 3: "144", 4: "0,37", 5: "0,096", 6: "0,8",
        7: "-1", 8: "3", 9: "12500", 10: "18", 11: "-0,8", 12: "-13",
        13: "а) $\\pi + 2\\pi n, n \\in \\mathbb{Z}; 2\\pi p, p \\in \\mathbb{Z}; \\pi + 4\\pi l, l \\in \\mathbb{Z}$; б) $-\\dfrac{11\\pi}{3}, -3\\pi, -\\dfrac{7\\pi}{3}, -\\pi$",
        14: "б) $1$",
        15: "$(-\\infty; -2] \\cup [4; +\\infty)$",
        16: "738000 рублей",
        17: "б) $\\dfrac{169}{12}$",
        18: "$\\left(-\\dfrac{7}{12}; -\\dfrac{1}{4}\\right] \\cup \\left[\\dfrac{9}{4}; \\dfrac{21}{4}\\right)$",
        19: "а) да; б) 36; в) 58",
    },
    12: {
        1: "22,5", 2: "-28", 3: "24", 4: "0,35", 5: "0,441", 6: "0,6",
        7: "-2", 8: "2", 9: "0,8", 10: "21", 11: "-0,2", 12: "4",
        13: "а) $2\\pi + 4\\pi n, n \\in \\mathbb{Z}; \\dfrac{2\\pi}{3} + 4\\pi k, k \\in \\mathbb{Z}; -\\dfrac{2\\pi}{3} + 4\\pi m, m \\in \\mathbb{Z}$; б) $2\\pi, \\dfrac{10\\pi}{3}, \\dfrac{14\\pi}{3}$",
        14: "б) $2:3$",
        15: "$(-3; 0) \\cup (0; 1{,}5)$",
        16: "838750 рублей",
        17: "б) $\\dfrac{625}{6}$",
        18: "$[-36; -18) \\cup (2; 4]$",
        19: "а) да; б) 26; в) 48",
    },
    13: {
        1: "22", 2: "25", 3: "48", 4: "0,3", 5: "4", 6: "-2",
        7: "28", 8: "-0,5", 9: "4,5", 10: "12", 11: "4", 12: "-6",
        13: "а) $\\dfrac{\\pi}{2} + \\pi n, n \\in \\mathbb{Z}; \\dfrac{\\pi}{4} + \\dfrac{\\pi}{2}k, k \\in \\mathbb{Z}$; б) $-\\dfrac{11\\pi}{4}, -\\dfrac{5\\pi}{2}, -\\dfrac{9\\pi}{4}$",
        14: "б) $60^\\circ$",
        15: "$1$",
        16: "154000 рублей",
        17: "б) $77^\\circ$",
        18: "$[-3; 3)$",
        19: "а) 29; б) 580; в) 444",
    },
    14: {
        1: "9", 2: "25", 3: "3,24", 4: "0,52", 5: "3", 6: "-3",
        7: "18", 8: "-4", 9: "4,8", 10: "16", 11: "18", 12: "-3",
        13: "а) $\\dfrac{\\pi}{2} + \\pi n, n \\in \\mathbb{Z}; \\dfrac{\\pi}{6} + \\pi k, k \\in \\mathbb{Z}; -\\dfrac{\\pi}{6} + \\pi m, m \\in \\mathbb{Z}$; б) $\\dfrac{19\\pi}{6}, \\dfrac{7\\pi}{2}, \\dfrac{23\\pi}{6}$",
        14: "б) $30^\\circ$",
        15: "$(0; 1) \\cup (1; +\\infty)$",
        16: "171000 рублей",
        17: "б) $65^\\circ$",
        18: "$(-7; 5]$",
        19: "а) 32; б) 520; в) 372",
    },
    15: {
        1: "16", 2: "-4,5", 3: "7,5", 4: "0,16", 5: "0,91", 6: "-0,4",
        7: "1", 8: "4", 9: "120", 10: "75", 11: "-11,8", 12: "6,25",
        13: "а) $-2\\sqrt{2}, -\\sqrt[4]{0{,}5}, \\sqrt[4]{0{,}5}, 2\\sqrt{2}$; б) $-\\sqrt[4]{0{,}5}, \\sqrt[4]{0{,}5}, 2\\sqrt{2}$",
        14: "б) $\\dfrac{56}{9}$",
        15: "$(-\\infty; -1] \\cup [-\\log_5 2; 0)$",
        16: "146000",
        17: "б) $\\dfrac{\\sqrt{14}}{5}$",
        18: "$(-4\\sqrt{65}; -\\sqrt{290}) \\cup (-12\\sqrt{2}; -8\\sqrt{2}) \\cup (8\\sqrt{2}; 12\\sqrt{2}) \\cup (\\sqrt{290}; 4\\sqrt{65})$",
        19: "а) да; б) 12; в) (7; 1), (6; 2), (5; 3), (9; 5), (8; 6)",
    },
    16: {
        1: "11", 2: "0,4", 3: "7,2", 4: "0,175", 5: "0,92", 6: "0,2",
        7: "1", 8: "2", 9: "60", 10: "72", 11: "-2,2", 12: "-0,75",
        13: "а) $-5\\sqrt{5}, -\\sqrt{5}, \\sqrt{5}, 5\\sqrt{5}$; б) $-\\sqrt{5}, \\sqrt{5}, 5\\sqrt{5}$",
        14: "б) $13$",
        15: "$(0; 1] \\cup [\\log_4 5; +\\infty)$",
        16: "344000",
        17: "б) $\\dfrac{\\sqrt{33}}{8}$",
        18: "$(-\\infty; -12) \\cup (-8; 0{,}5 - 3{,}8\\sqrt{5}) \\cup (0{,}5 + 3{,}8\\sqrt{5}; 9) \\cup (13; +\\infty)$",
        19: "а) да; б) 3; в) 6",
    },
}


def images_for(variant: int) -> list[str]:
    out: list[str] = []
    for task in (1, 2, 3, 8, 11):
        if (STATIC / f"v{variant}_{task}.png").exists():
            out.append(f"{IMG}/v{variant}_{task}.png")
    return out


def build_variant(variant: int) -> dict:
    tasks = []
    for n in range(1, 20):
        text = strip_vectors_in_text(TEXTS[variant][n])
        answer = strip_vectors_in_text(ANSWERS[variant][n])
        imgs = images_for(variant)
        task_imgs = [p for p in imgs if f"v{variant}_{n}.png" in p]
        tasks.append({"task_number": n, "text": text, "answer": answer, "images": task_imgs})
    return {"variant_number": variant, "tasks": tasks}


def main() -> None:
    _load_texts()
    variants = [build_variant(v) for v in range(11, 17)]
    out_path = BOOKS / "yashchenko_2026_v11_v16.json"
    out_path.write_text(
        json.dumps({"meta": META, "variants": variants}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[JSON] {out_path} ({sum(len(v['tasks']) for v in variants)} tasks)")

    keys = json.loads(KEYS_PATH.read_text(encoding="utf-8"))
    for v in variants:
        keys["variants"][str(v["variant_number"])] = {
            str(t["task_number"]): t["answer"] for t in v["tasks"]
        }
    keys_path_meta = keys.setdefault("meta", {})
    keys_path_meta["note"] = "По 2 варианта на страницу. Стр. 146 → в1–2, …, 163 → в35–36."
    KEYS_PATH.write_text(json.dumps(keys, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("[KEYS] updated v11–16")

    sources = [
        BOOKS / "yashchenko_2026_v1_v2.json",
        BOOKS / "yashchenko_2026_v3_v6.json",
        BOOKS / "yashchenko_2026_v7_v10.json",
        out_path,
    ]
    all_variants = []
    meta = None
    for src in sources:
        data = json.loads(src.read_text(encoding="utf-8"))
        meta = data["meta"]
        all_variants.extend(data["variants"])
    meta = dict(meta)
    meta["title"] = "ЕГЭ. Профильная математика. 36 вариантов. Ященко (варианты 1–16)"
    MERGED_PATH.write_text(
        json.dumps({"meta": meta, "variants": all_variants}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[MERGE] {len(all_variants)} variants → {MERGED_PATH}")


if __name__ == "__main__":
    main()
