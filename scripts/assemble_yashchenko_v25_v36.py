#!/usr/bin/env python3
"""Сборка JSON вариантов 25–36 Ященко 2026 (финальная пачка)."""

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
    "title": "ЕГЭ. Профильная математика. 36 вариантов. Ященко (варианты 25–36)",
}

ANSWERS: dict[int, dict[int, str]] = {
    25: {
        1: "120", 2: "5", 3: "8,5", 4: "0,992", 5: "0,175", 6: "-0,5", 7: "4", 8: "7",
        9: "2", 10: "12", 11: "125", 12: "-85",
        13: "а) $-2{,}5; -1{,}5; -\\dfrac{\\pi}{4} + \\pi n, n \\in \\mathbb{Z}$; б) $-2{,}5; -\\dfrac{5\\pi}{4}$",
        14: "б) 441",
        15: "$[4 - 8\\sqrt{2}; 3{,}5] \\cup [4{,}5; 4 + 8\\sqrt{2}]$",
        16: "3400000 рублей",
        17: "б) 0,28",
        18: "$-\\dfrac{35}{12} < a \\le -0{,}25; 0{,}25 \\le a < \\dfrac{35}{12}$",
        19: "а) да (например, 27, 45 и 75); б) 18; в) 60",
    },
    26: {
        1: "6", 2: "13", 3: "84", 4: "0,0625", 5: "0,24", 6: "-3", 7: "0,4", 8: "-6",
        9: "17,5", 10: "16", 11: "-3", 12: "12,25",
        13: "а) $1{,}5; 6; \\dfrac{\\pi}{12} + \\pi k, k \\in \\mathbb{Z}; \\dfrac{5\\pi}{12} + \\pi n, n \\in \\mathbb{Z}$; б) $6; \\dfrac{13\\pi}{12}; \\dfrac{17\\pi}{12}$",
        14: "б) 63",
        15: "$(-\\infty; -5 - 25\\sqrt{5}] \\cup [-5{,}2; -5) \\cup (-5; -4{,}8] \\cup [25\\sqrt{5} - 5; +\\infty)$",
        16: "2600000 рублей",
        17: "б) -0,296",
        18: "$a \\in \\left[-1; \\dfrac{10\\sqrt{30} - 63}{51}\\right) \\cup \\left(\\dfrac{63 - 10\\sqrt{30}}{51}; 1\\right]$",
        19: "а) да (например, 24, 36 и 54); б) 20; в) 30",
    },
    27: {
        1: "48", 2: "-21", 3: "16,5", 4: "0,85", 5: "0,355", 6: "507", 7: "-3", 8: "9",
        9: "12000", 10: "11", 11: "7,5", 12: "-2",
        13: "а) $1; \\log_{1{,}2} 2$; б) $1; \\log_{1{,}2} 2$",
        14: "б) 12,5",
        15: "$[5; 21); [31; +\\infty)$",
        16: "13,5",
        17: "б) $24\\sqrt{2}$",
        18: "$a = -2 - 2\\sqrt{2}; \\dfrac{2}{3} \\le a < 2$",
        19: "а) да; б) нет; в) 67, 89, 100, 111, 122, 133",
    },
    28: {
        1: "96", 2: "15", 3: "3,5", 4: "0,15", 5: "0,35", 6: "-65534", 7: "81", 8: "5",
        9: "10000", 10: "10", 11: "-0,4", 12: "0,5",
        13: "а) $-1; \\log_{1{,}25} 0{,}6$; б) $-1; \\log_{1{,}25} 0{,}6$",
        14: "б) 25",
        15: "$[9; 16)$",
        16: "10,5",
        17: "б) 30",
        18: "$-\\dfrac{1}{5} \\le a < -\\dfrac{1}{8}; a = \\dfrac{3\\sqrt{2} - 1}{2}$",
        19: "а) да; б) нет; в) 82, 89, 96, 103, 110, 117, 124, 131, 138, 152, 159, 166, 173",
    },
    29: {
        1: "7,5", 2: "-0,8", 3: "6", 4: "0,28", 5: "0,15", 6: "-0,5", 7: "25", 8: "9",
        9: "87,5", 10: "42", 11: "2,12", 12: "-6",
        13: "а) $\\dfrac{\\pi}{6} + 2\\pi k, k \\in \\mathbb{Z}; \\dfrac{\\pi}{4} + 2\\pi n, n \\in \\mathbb{Z}; \\dfrac{3\\pi}{4} + 2\\pi p, p \\in \\mathbb{Z}; \\dfrac{5\\pi}{6} + 2\\pi m, m \\in \\mathbb{Z}$; б) $-\\dfrac{19\\pi}{6}; -\\dfrac{13\\pi}{4}$",
        14: "б) 4",
        15: "$[1{,}5 \\log_{6} 5 - 2{,}5; 2{,}5 - 1{,}5 \\log_{6} 5]$",
        16: "12",
        17: "б) $2\\sqrt{21}$",
        18: "$a \\in \\left[-\\dfrac{5}{31}; 3\\right) \\cup \\{4\\sqrt{2} - 1\\}$",
        19: "а) да (например, число 1236); б) 1512; в) 5889 ($k = 96$)",
    },
    30: {
        1: "48", 2: "-0,6", 3: "24", 4: "0,16", 5: "0,8125", 6: "-2", 7: "12", 8: "1",
        9: "87,5", 10: "17", 11: "-7", 12: "3",
        13: "а) $\\pi k, k \\in \\mathbb{Z}; -\\dfrac{\\pi}{6} + \\pi n, n \\in \\mathbb{Z}; \\dfrac{\\pi}{6} + \\pi m, m \\in \\mathbb{Z}$; б) $3\\pi; \\dfrac{19\\pi}{6}; \\dfrac{23\\pi}{6}; 4\\pi; \\dfrac{25\\pi}{6}$",
        14: "б) 20",
        15: "$\\left[-\\dfrac{9}{4} - \\log_{2} 3; \\dfrac{9}{4} + \\log_{2} 3\\right]$",
        16: "975000 рублей",
        17: "б) $\\sqrt{77}$",
        18: "$-3\\dfrac{3}{7} < a \\le -\\dfrac{4}{3}; \\dfrac{4}{3} \\le a < 3\\dfrac{3}{7}$",
        19: "а) да (например, число 2235); б) 3024; в) 9885 ($k = 96$)",
    },
    31: {
        1: "5,5", 2: "10", 3: "2048", 4: "0,06", 5: "0,89", 6: "-0,2", 7: "0,5", 8: "5",
        9: "5,832", 10: "2", 11: "-4", 12: "-2910",
        13: "а) $\\pi + 2\\pi k, k \\in \\mathbb{Z}; \\dfrac{2\\pi}{3} + 2\\pi n, n \\in \\mathbb{Z}; -\\dfrac{2\\pi}{3} + 2\\pi m, m \\in \\mathbb{Z}$; б) $\\dfrac{8\\pi}{3}; 3\\pi; \\dfrac{10\\pi}{3}$",
        14: "б) 24",
        15: "$(-\\infty; 1] \\cup [\\log_4 28; 2{,}5)$",
        16: "400000 рублей",
        17: "б) 14,2",
        18: "$(-4; -3) \\cup (-3; -1) \\cup (-1; 0)$",
        19: "а) да; б) нет; в) 205",
    },
    32: {
        1: "7,5", 2: "17", 3: "4", 4: "0,12", 5: "0,91", 6: "-0,9", 7: "0,2", 8: "1",
        9: "0,216", 10: "16", 11: "-8", 12: "12,25",
        13: "а) $\\pi + 2\\pi k, k \\in \\mathbb{Z}; \\dfrac{\\pi}{6} + 2\\pi n, n \\in \\mathbb{Z}; \\dfrac{5\\pi}{6} + 2\\pi m, m \\in \\mathbb{Z}$; б) $-\\dfrac{19\\pi}{6}; -3\\pi$",
        14: "б) 26",
        15: "$(-\\infty; \\log_5 10) \\cup [2; +\\infty)$",
        16: "210000 рублей",
        17: "б) 29,7",
        18: "$(0; 0{,}8) \\cup (0{,}8; 3{,}2) \\cup (3{,}2; 4)$",
        19: "а) да; б) нет; в) 195",
    },
    33: {
        1: "2,5", 2: "-23", 3: "30", 4: "0,37", 5: "0,375", 6: "-2,5", 7: "4", 8: "2",
        9: "51,2", 10: "14", 11: "32", 12: "204",
        13: "а) $2{,}25; \\log_{2} 24$; б) $2{,}25; \\log_{2} 24$",
        14: "б) 180",
        15: "$(-\\sqrt{8}; -\\sqrt{6}] \\cup [\\sqrt{6}; \\sqrt{8})$",
        16: "7280000 рублей",
        17: "б) 32",
        18: "$\\left\\{-\\dfrac{7}{13}\\right\\} \\cup \\left[\\dfrac{5}{6}; \\dfrac{22}{5}\\right)$",
        19: "а) да; б) да; в) 2295",
    },
    34: {
        1: "1,5", 2: "1", 3: "12", 4: "0,24", 5: "0,125", 6: "0,375", 7: "125", 8: "8",
        9: "281,25", 10: "18", 11: "-56", 12: "-10,9",
        13: "а) $\\log_{5} 10; \\log_{5} 15$; б) $\\log_{5} 10$",
        14: "б) 40",
        15: "$(-\\sqrt{3}; -1{,}5] \\cup [1{,}5; \\sqrt{3})$",
        16: "8937000 рублей",
        17: "б) 42,16",
        18: "$(-\\infty; -7] \\cup [2; +\\infty) \\cup \\left\\{-\\dfrac{11}{8}\\right\\}$",
        19: "а) да; б) нет; в) 897",
    },
    35: {
        1: "99,5", 2: "-1,5", 3: "12", 4: "0,004 или -0,004", 5: "0,9409", 6: "-0,5", 7: "2", 8: "-19",
        9: "60", 10: "17", 11: "16", 12: "-52",
        13: "а) $\\dfrac{\\pi}{5}n, n \\in \\mathbb{Z}$; б) $\\dfrac{13\\pi}{5}; \\dfrac{14\\pi}{5}; 3\\pi; \\dfrac{16\\pi}{5}; \\dfrac{17\\pi}{5}$",
        14: "б) $(2\\sqrt{3} - 3{,}25)\\pi$",
        15: "$(1{,}5; \\log_2 3) \\cup \\left[1\\dfrac{5}{6}; 4{,}5\\right]$",
        16: "8400000 рублей",
        17: "б) 9,1",
        18: "$\\{1\\} \\cup \\left(\\dfrac{4}{3}; 3\\right)$",
        19: "а) нет; б) нет; в) 27",
    },
    36: {
        1: "55", 2: "-5", 3: "18", 4: "0,006 или -0,006", 5: "0,8464", 6: "-5,5", 7: "3", 8: "-4",
        9: "30", 10: "24", 11: "-1", 12: "-6",
        13: "а) $\\dfrac{\\pi}{6} + \\dfrac{\\pi}{3}n, n \\in \\mathbb{Z}$; б) $-\\dfrac{3\\pi}{2}; -\\dfrac{7\\pi}{6}; -\\dfrac{5\\pi}{6}$",
        14: "б) $\\dfrac{7\\sqrt{3} - \\sqrt{39}}{6}$",
        15: "$(-1{,}5; -1{,}25) \\cup (2{,}5; \\log_3 16]$",
        16: "5650000 рублей",
        17: "б) $\\dfrac{25\\sqrt{1073}}{7}$",
        18: "$\\left(-\\dfrac{7}{3}; -2\\right)$",
        19: "а) нет; б) нет; в) 20, 21, 22, 23, 24",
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
    texts_path = Path(__file__).with_name("_y26_texts_v25_v36.json")
    raw = json.loads(texts_path.read_text(encoding="utf-8"))
    variants = []
    for vk in sorted(raw, key=int):
        v = int(vk)
        texts = {int(t["task_number"]): t["text"] for t in raw[vk]}
        variants.append(build_variant(v, texts))

    out_path = BOOKS / "yashchenko_2026_v25_v36.json"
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
    print("[KEYS] updated v25–36")

    sources = [
        BOOKS / "yashchenko_2026_v1_v2.json",
        BOOKS / "yashchenko_2026_v3_v6.json",
        BOOKS / "yashchenko_2026_v7_v10.json",
        BOOKS / "yashchenko_2026_v11_v16.json",
        BOOKS / "yashchenko_2026_v17_v24.json",
        out_path,
    ]
    all_variants = []
    meta = None
    for src in sources:
        data = json.loads(src.read_text(encoding="utf-8"))
        meta = data["meta"]
        all_variants.extend(data["variants"])
    meta = dict(meta)
    meta["title"] = "ЕГЭ. Профильная математика. 36 вариантов. Ященко (полный сборник)"
    MERGED_PATH.write_text(
        json.dumps({"meta": meta, "variants": all_variants}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[MERGE] {len(all_variants)} variants → {MERGED_PATH}")


if __name__ == "__main__":
    main()
