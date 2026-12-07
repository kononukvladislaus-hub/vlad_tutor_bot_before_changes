#!/usr/bin/env python3
"""Merge partial transcription files into scripts/_y26_texts_v25_v36.json."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent

SOURCES = [
    ROOT / "_y26_texts_v25_v26.json",
    ROOT / "_y26_texts_v27_v28.json",
    ROOT / "_y26_texts_v29_v30.json",
    ROOT / "_y26_texts_v31_v32.json",
    ROOT / "_y26_texts_v33_v34.json",
    ROOT / "_y26_texts_v35_v36.json",
]

OUT = ROOT / "_y26_texts_v25_v36.json"


def main() -> None:
    merged: dict[str, list] = {}
    for src in SOURCES:
        if not src.exists():
            raise FileNotFoundError(src)
        data = json.loads(src.read_text(encoding="utf-8"))
        merged.update(data)
    for vk in sorted(merged, key=int):
        if len(merged[vk]) != 19:
            raise ValueError(f"variant {vk}: expected 19 tasks, got {len(merged[vk])}")
    if set(map(int, merged)) != set(range(25, 37)):
        raise ValueError(f"expected variants 25-36, got {sorted(map(int, merged))}")
    OUT.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] {OUT} ({len(merged)} variants, {sum(len(v) for v in merged.values())} tasks)")


if __name__ == "__main__":
    main()
