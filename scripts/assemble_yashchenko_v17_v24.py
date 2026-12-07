#!/usr/bin/env python3
"""Сборка JSON вариантов 17–24 Ященко 2026."""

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
    "title": "ЕГЭ. Профильная математика. 36 вариантов. Ященко (варианты 17–24)",
}

ANSWERS: dict[int, dict[int, str]] = {
    17: {
        1: "2,25", 2: "42", 3: "16", 4: "0,2", 5: "5", 6: "5,5", 7: "4", 8: "-7",
        9: "2,4", 10: "75", 11: "-4", 12: "-1",
        13: "а) $\\dfrac{2\\pi}{3} + 2\\pi k, k \\in \\mathbb{Z}; -\\dfrac{2\\pi}{3} + 2\\pi n, n \\in \\mathbb{Z}$; б) $-\\dfrac{8\\pi}{3}, -\\dfrac{4\\pi}{3}, -\\dfrac{2\\pi}{3}$",
        14: "б) $\\dfrac{5\\sqrt{2}}{2}$",
        15: "$(-\\infty; -3{,}25]; (3; +\\infty)$",
        16: "16",
        17: "б) $14\\sqrt{3}$",
        18: "-3; 1,5",
        19: "а) да; б) нет; в) 8",
    },
    18: {
        1: "17,5", 2: "16", 3: "24", 4: "0,75", 5: "1,5", 6: "-0,25", 7: "8", 8: "-1",
        9: "2,8", 10: "570", 11: "16", 12: "-7",
        13: "а) $-\\dfrac{\\pi}{6} + 2\\pi k, k \\in \\mathbb{Z}; -\\dfrac{5\\pi}{6} + 2\\pi n, n \\in \\mathbb{Z}$; б) $\\dfrac{11\\pi}{6}, \\dfrac{19\\pi}{6}, \\dfrac{23\\pi}{6}$",
        14: "б) $2{,}5$",
        15: "$(-2; 0)$",
        16: "17",
        17: "б) $\\dfrac{72\\sqrt{3}}{5}$",
        18: "0,5; 5",
        19: "а) нет; б) да; в) 17",
    },
    19: {
        1: "128", 2: "-0,96", 3: "12", 4: "0,22", 5: "0,53", 6: "-4,6", 7: "-1,25", 8: "6",
        9: "4,5", 10: "15", 11: "-9", 12: "1,5",
        13: "а) $-0{,}5, 0{,}5, \\dfrac{\\log_2 6}{3}$; б) $-0{,}5, 0{,}5, \\dfrac{\\log_2 6}{3}$",
        14: "б) $4\\sqrt{5}$",
        15: "$(-\\sqrt{6}; \\dfrac{1}{3})$",
        16: "1660000 рублей",
        17: "б) $4(2 - \\sqrt{2})$",
        18: "$[-4 - 2\\sqrt{3}; -2)$",
        19: "а) да; б) да ($3 + 71; 33 + 4$); в) 5",
    },
    20: {
        1: "74", 2: "-0,28", 3: "16", 4: "0,28", 5: "0,53", 6: "-0,2", 7: "-5", 8: "3",
        9: "2,2", 10: "21", 11: "16", 12: "-9",
        13: "а) $-0{,}8, \\dfrac{\\log_3 2}{3}, 0{,}8$; б) $0{,}8$",
        14: "б) $4:5$ или $5:4$ или $0{,}8$ или $1{,}25$",
        15: "$[-\\sqrt{5} - 1; -2{,}5]$",
        16: "1994400 рублей",
        17: "б) $6 - 2\\sqrt{6}$",
        18: "$[-16 - 8\\sqrt{3}; -8)$",
        19: "а) да; б) да ($33 + 7; 3 + 77$); в) 5,75",
    },
    21: {
        1: "4,8", 2: "112", 3: "525", 4: "0,28", 5: "0,29", 6: "7,5", 7: "512", 8: "-7",
        9: "350", 10: "23", 11: "9,5", 12: "-6",
        13: "а) $\\dfrac{\\pi}{2} + \\pi k, k \\in \\mathbb{Z}; \\dfrac{\\pi}{3} + 2\\pi n, n \\in \\mathbb{Z}; \\dfrac{2\\pi}{3} + 2\\pi m, m \\in \\mathbb{Z}$; б) $\\dfrac{5\\pi}{2}; \\dfrac{8\\pi}{3}; \\dfrac{7\\pi}{2}$",
        14: "б) $\\dfrac{3\\sqrt{37}}{2}$",
        15: "$[0; 4)$",
        16: "429000 рублей",
        17: "б) $6\\sqrt{2}$",
        18: "$-12 < a \\le -10; a = -9; a = 15$",
        19: "а) да; б) нет; в) 25",
    },
    22: {
        1: "6", 2: "-60", 3: "3,6", 4: "0,35", 5: "0,38", 6: "124,2", 7: "0,2", 8: "-13",
        9: "200", 10: "12", 11: "-15,5", 12: "16",
        13: "а) $\\pi k, k \\in \\mathbb{Z}; \\dfrac{2\\pi}{3} + 2\\pi n, n \\in \\mathbb{Z}; -\\dfrac{2\\pi}{3} + 2\\pi m, m \\in \\mathbb{Z}$; б) $-2\\pi; -\\dfrac{4\\pi}{3}; -\\pi$",
        14: "б) $\\dfrac{9\\sqrt{101}}{10}$",
        15: "$[0; 16)$",
        16: "380000 рублей",
        17: "б) $6\\sqrt{6}$",
        18: "$-25 < a \\le -21; a = -16; a = 24$",
        19: "а) да; б) нет; в) 28",
    },
    23: {
        1: "18", 2: "-4,5", 3: "76", 4: "0,125", 5: "10,5", 6: "-1", 7: "0,04", 8: "6",
        9: "4,5", 10: "24", 11: "2,25", 12: "-6",
        13: "а) $\\dfrac{\\pi}{2} + \\pi k, k \\in \\mathbb{Z}; -\\dfrac{\\pi}{3} + 2\\pi n, n \\in \\mathbb{Z}; -\\dfrac{2\\pi}{3} + 2\\pi m, m \\in \\mathbb{Z}$; б) $-\\dfrac{7\\pi}{2}; -\\dfrac{8\\pi}{3}; -\\dfrac{5\\pi}{2}$",
        14: "б) $\\arcsin \\dfrac{5}{24}$",
        15: "$[-0{,}5; \\dfrac{\\sqrt{513} - 5}{4}]$",
        16: "897000 рублей",
        17: "б) $270$",
        18: "$a \\in (-2; 0) \\cup (0; 2)$",
        19: "а) да (например, число 729); б) нет; в) 32",
    },
    24: {
        1: "39", 2: "6,5", 3: "37,5", 4: "0,1", 5: "1,75", 6: "-2", 7: "27,9", 8: "7",
        9: "2,5", 10: "7", 11: "19", 12: "-5",
        13: "а) $\\pi k, k \\in \\mathbb{Z}; -\\dfrac{\\pi}{6} + 2\\pi n, n \\in \\mathbb{Z}; \\dfrac{\\pi}{6} + 2\\pi m, m \\in \\mathbb{Z}$; б) $5\\pi; \\dfrac{35\\pi}{6}; 6\\pi$",
        14: "б) $\\arcsin \\dfrac{\\sqrt{5}}{5}$",
        15: "$(-\\infty; \\dfrac{1 - 3\\sqrt{217}}{4}] \\cup \\left[-\\dfrac{28}{53}; -0{,}5\\right) \\cup (-0{,}5; -\\dfrac{26}{55}]$",
        16: "340000 рублей",
        17: "б) $166\\dfrac{2}{3}$",
        18: "$a \\in (-3; 0) \\cup (0; 3)$",
        19: "а) да (например, число 144); б) да (например, число 960); в) 720, 840",
    },
}


def images_for(variant: int, task: int) -> list[str]:
    if (STATIC / f"v{variant}_{task}.png").exists():
        return [f"{IMG}/v{variant}_{task}.png"]
    return []


def build_variant(variant: int, texts: dict[int, str]) -> dict:
    tasks = []
    for n in range(1, 20):
        tasks.append({
            "task_number": n,
            "text": strip_vectors_in_text(texts[n]),
            "answer": strip_vectors_in_text(ANSWERS[variant][n]),
            "images": images_for(variant, n),
        })
    return {"variant_number": variant, "tasks": tasks}


def main() -> None:
    texts_path = Path(__file__).with_name("_y26_texts_v17_v24.json")
    raw = json.loads(texts_path.read_text(encoding="utf-8"))
    variants = []
    for vk in sorted(raw, key=int):
        v = int(vk)
        texts = {int(t["task_number"]): t["text"] for t in raw[vk]}
        variants.append(build_variant(v, texts))

    out_path = BOOKS / "yashchenko_2026_v17_v24.json"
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
    KEYS_PATH.write_text(json.dumps(keys, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("[KEYS] updated v17–24")

    sources = [
        BOOKS / "yashchenko_2026_v1_v2.json",
        BOOKS / "yashchenko_2026_v3_v6.json",
        BOOKS / "yashchenko_2026_v7_v10.json",
        BOOKS / "yashchenko_2026_v11_v16.json",
        out_path,
    ]
    all_variants = []
    meta = None
    for src in sources:
        data = json.loads(src.read_text(encoding="utf-8"))
        meta = data["meta"]
        all_variants.extend(data["variants"])
    meta = dict(meta)
    meta["title"] = "ЕГЭ. Профильная математика. 36 вариантов. Ященко (варианты 1–24)"
    MERGED_PATH.write_text(
        json.dumps({"meta": meta, "variants": all_variants}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[MERGE] {len(all_variants)} variants → {MERGED_PATH}")


if __name__ == "__main__":
    main()
