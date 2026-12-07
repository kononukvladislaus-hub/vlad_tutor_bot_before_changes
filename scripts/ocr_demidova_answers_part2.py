#!/usr/bin/env python3
"""OCR Demidova 2026 answer pages 275-325 and extract variant/answer lines."""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

import fitz
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
PDF = ROOT / "data/books/demidova_2026.pdf"
OUT_DIR = ROOT / "data/books/.ocr_cache/demidova_2026_answers_p241_274"
SUMMARY_JSON = ROOT / "backups/demidova_2026_v11_v30_part2_ocr_answers_raw.json"


def ocr_path(page: int) -> Path:
    return OUT_DIR / f"d2026_ans_{page}.txt"


def has_nonempty(page: int) -> bool:
    p = ocr_path(page)
    return p.exists() and p.read_text(encoding="utf-8").strip() != ""


def ocr_pages(pages: list[int], reader) -> list[int]:
    done: list[int] = []
    doc = fitz.open(str(PDF))
    try:
        for page_1based in pages:
            if has_nonempty(page_1based):
                print(f"SKIP {page_1based} (exists non-empty)", flush=True)
                continue
            idx = page_1based - 1
            if idx < 0 or idx >= doc.page_count:
                print(f"OUT_OF_RANGE {page_1based}", flush=True)
                continue
            t0 = time.time()
            page = doc.load_page(idx)
            pix = page.get_pixmap(matrix=fitz.Matrix(2.2, 2.2))
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            texts = reader.readtext(np.array(img), detail=0, paragraph=True)
            result = "\n".join(t.strip() for t in texts if str(t).strip()).strip()
            ocr_path(page_1based).write_text(result + ("\n" if result else ""), encoding="utf-8")
            done.append(page_1based)
            print(
                f"OCR {page_1based}/{doc.page_count} chars={len(result)} "
                f"sec={time.time()-t0:.1f}",
                flush=True,
            )
    finally:
        doc.close()
    return done


VARIANT_RE = re.compile(r"Вариант\s*(\d+)", re.IGNORECASE)
OTVET_RE = re.compile(r"Ответ\s*:", re.IGNORECASE)


def extract_from_text(text: str) -> dict:
    lines = text.splitlines()
    variants = []
    answers = []
    for i, line in enumerate(lines):
        vm = VARIANT_RE.search(line)
        if vm:
            variants.append(
                {
                    "variant": int(vm.group(1)),
                    "line": line.strip(),
                    "line_index": i,
                }
            )
        if OTVET_RE.search(line):
            # nearby context: previous 1 and next 2 lines
            ctx_start = max(0, i - 1)
            ctx_end = min(len(lines), i + 3)
            ctx = "\n".join(l.strip() for l in lines[ctx_start:ctx_end])
            answers.append(
                {
                    "line": line.strip(),
                    "context": ctx,
                    "line_index": i,
                }
            )
    return {"variants": variants, "answers": answers}


def build_summary(start: int = 265, end: int = 325) -> dict:
    pages: dict[str, dict] = {}
    for page in range(start, end + 1):
        p = ocr_path(page)
        if not p.exists():
            pages[str(page)] = {
                "variants_found": [],
                "answer_strings": [],
                "answers_detail": [],
                "missing": True,
            }
            continue
        text = p.read_text(encoding="utf-8")
        extracted = extract_from_text(text)
        answer_strings = [a["line"] for a in extracted["answers"]]
        # also include context-joined answer snippets for richer mapping
        pages[str(page)] = {
            "variants_found": [
                {"variant": v["variant"], "line": v["line"]} for v in extracted["variants"]
            ],
            "answer_strings": answer_strings,
            "answers_with_context": [a["context"] for a in extracted["answers"]],
            "variant_starts": extracted["variants"],
        }
    return {
        "pdf": str(PDF.relative_to(ROOT)),
        "ocr_dir": str(OUT_DIR.relative_to(ROOT)),
        "page_range_scanned": [start, end],
        "pages": pages,
    }


def preview_variants(summary: dict, wanted: list[int]) -> dict:
    out = {}
    for page, info in summary["pages"].items():
        for v in info.get("variants_found") or info.get("variant_starts") or []:
            vn = v["variant"] if isinstance(v, dict) else None
            if vn in wanted:
                out.setdefault(vn, []).append(
                    {
                        "page": int(page),
                        "variant_line": v.get("line"),
                        # answers on same page (rough)
                        "answers_on_page": info.get("answer_strings", [])[:20],
                        "answers_ctx_sample": (info.get("answers_with_context") or [])[:8],
                    }
                )
    return out


def main() -> int:
    import easyocr

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    SUMMARY_JSON.parent.mkdir(parents=True, exist_ok=True)

    phase = sys.argv[1] if len(sys.argv) > 1 else "all"
    print("Loading easyocr Reader...", flush=True)
    t0 = time.time()
    reader = easyocr.Reader(["ru", "en"], gpu=False, verbose=False)
    print(f"Reader ready in {time.time()-t0:.1f}s", flush=True)

    ocr_done: list[int] = []
    if phase in ("test", "all"):
        print("=== Phase test: pages 275-280 ===", flush=True)
        ocr_done.extend(ocr_pages(list(range(275, 281)), reader))
    if phase in ("rest", "all"):
        print("=== Phase rest: pages 281-325 ===", flush=True)
        ocr_done.extend(ocr_pages(list(range(281, 326)), reader))
    if phase == "extract":
        print("Extract-only mode", flush=True)

    summary = build_summary(265, 325)
    summary["pages_ocrd_this_run"] = ocr_done
    SUMMARY_JSON.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Wrote {SUMMARY_JSON}", flush=True)

    wanted = [11, 15, 20, 25, 29, 30]
    prev = preview_variants(summary, wanted)
    print("=== PREVIEW variants ===", flush=True)
    print(json.dumps(prev, ensure_ascii=False, indent=2), flush=True)
    print("=== OCR done pages ===", ocr_done, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
