#!/usr/bin/env python3
"""Сборка JSON вариантов Демидовой 2025.

v1–v15: часть 1 из 2026 v(N+10), ключи 2025; часть 2 из PDF 2025.
v16–v28: часть 1 из 2026 vN (тот же номер), ключи load_part1_keys()[N].
v29–v30: часть 1 из 2026 vN, ключи из JSON 2026 (нет в таблице ключей).
Часть 2 (21–26): OCR/решения PDF 2025; v16–v20 тексты также сверены со сдвигом +10 к 2026.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from check_answers import answers_equal, load_part1_keys
from scripts.demidova_2025_part2_parser import (
    PART2_SHIFT_MATCH,
    get_part2_for_variant,
    load_part2_answer_keys,
    write_part2_answer_keys,
)
from scripts.manual_variant_loader import sanitize_manual_task_text

BOOKS_DIR = ROOT / "books"
IMG_SRC = Path("/media/m/1AA0991DA0990085/tutor/books/demidova_2025")
IMG_DST = ROOT / "static" / "media" / "books" / "demidova" / "2025"
SOURCE_OFFSET_EARLY = 10

PART2_TABLE_BOILERPLATE = re.compile(
    r"(?is)\n\s*Запишите в таблицу выбранные цифры.*$"
)


def source_json_path(variant_2026: int) -> Path:
    return BOOKS_DIR / f"demidova_2026_v{variant_2026}.json"


def discover_images(variant_2025: int) -> dict[int, list[str]]:
    grouped: dict[int, list[str]] = {}
    for path in sorted(IMG_SRC.glob(f"v{variant_2025}_*.png")):
        match = re.match(rf"v{variant_2025}_(\d+)(?:_(\d+))?.png$", path.name)
        if not match:
            continue
        task_number = int(match.group(1))
        grouped.setdefault(task_number, []).append(path.name)
    for task_number in grouped:
        grouped[task_number].sort()
    return grouped


def image_paths_for_task(variant_2025: int, task_number: int, names: list[str]) -> list[str]:
    del variant_2025, task_number
    return [f"../static/media/books/demidova/2025/{name}" for name in names]


def load_source_variant(variant_2026: int) -> list[dict]:
    path = source_json_path(variant_2026)
    payload = json.loads(path.read_text(encoding="utf-8"))
    for variant in payload.get("variants", []):
        if int(variant.get("variant_number", 0)) == variant_2026:
            return sorted(variant.get("tasks", []), key=lambda item: item["task_number"])
    raise KeyError(f"variant {variant_2026} not found in {path}")


def clean_part2_text(text: str, task_number: int) -> str:
    cleaned = sanitize_manual_task_text(text, task_number)
    if task_number >= 21:
        cleaned = PART2_TABLE_BOILERPLATE.sub("", cleaned).strip()
    return cleaned


def part1_source_and_keys(
    variant_2025: int,
    keys_2026: dict[int, dict[int, str]],
) -> tuple[int, dict[int, str], str]:
    """Возвращает (variant_2026, keys, match_mode)."""
    if variant_2025 <= 15:
        ref = variant_2025 + SOURCE_OFFSET_EARLY
        return ref, keys_2026[ref], "shift+10"
    if variant_2025 <= 28:
        return variant_2025, keys_2026[variant_2025], "same"
    tasks = {
        int(item["task_number"]): str(item.get("answer") or "").strip()
        for item in load_source_variant(variant_2025)
        if int(item["task_number"]) <= 20
    }
    return variant_2025, tasks, "same_no_table"


def count_part1_key_matches(variant_2025: int, keys: dict[int, str]) -> int:
    ref_2026, _, _ = part1_source_and_keys(variant_2025, load_part1_keys())
    source_tasks = {
        int(item["task_number"]): item
        for item in load_source_variant(ref_2026)
    }
    matched = 0
    for task_number in range(1, 21):
        reference = keys.get(task_number)
        if reference is None:
            continue
        answer = str(source_tasks[task_number].get("answer") or "").strip()
        if answers_equal(answer, reference, task_number):
            matched += 1
    return matched


def build_variant(
    variant_2025: int,
    part1_keys: dict[int, str],
    part2_texts: dict[int, str],
    part2_answers: dict[int, str],
    *,
    variant_2026: int,
    part1_match: str,
    part2_match: str,
) -> tuple[dict, dict]:
    source_tasks = {
        int(item["task_number"]): item for item in load_source_variant(variant_2026)
    }
    disk_images = discover_images(variant_2025)

    tasks: list[dict] = []
    stats = {
        "part1_match": part1_match,
        "part2_match": part2_match,
        "source_part1_2026": variant_2026,
        "part1_key_matches": count_part1_key_matches(variant_2025, part1_keys),
        "images_on_disk": sum(len(items) for items in disk_images.values()),
        "image_tasks": sorted(disk_images),
        "answer_fixes": [],
        "missing_images": [],
        "empty_text": [],
        "missing_part2_text": [],
        "missing_part2_answer": [],
        "part2_stub_tasks": [],
    }

    for task_number in range(1, 27):
        if task_number <= 20:
            item = source_tasks[task_number]
            text = clean_part2_text(str(item.get("text", "")), task_number)
            answer = str(item.get("answer") or "").strip()
            reference = part1_keys.get(task_number)
            if reference and not answers_equal(answer, reference, task_number):
                stats["answer_fixes"].append(
                    (task_number, answer or "(пусто)", reference)
                )
                answer = reference
            image_names = disk_images.get(task_number, [])
            if not image_names and item.get("images"):
                stats["missing_images"].append(task_number)
        else:
            text = clean_part2_text(part2_texts.get(task_number, ""), task_number)
            answer = str(part2_answers.get(task_number) or "").strip()
            image_names = disk_images.get(task_number, [])
            if not text.strip():
                stats["missing_part2_text"].append(task_number)
            elif "Текст см. demidova_2025.pdf" in text:
                stats["part2_stub_tasks"].append(task_number)
            if not answer:
                stats["missing_part2_answer"].append(task_number)

        if not text.strip():
            stats["empty_text"].append(task_number)

        tasks.append(
            {
                "task_number": task_number,
                "text": text,
                "answer": answer,
                "images": image_paths_for_task(variant_2025, task_number, image_names),
            }
        )

    payload = {
        "meta": {
            "subject": "physics",
            "book_author": "demidova",
            "book_year": 2025,
            "title": f"ЕГЭ. Физика. 30 вариантов. Демидова (вариант {variant_2025})",
            "source_part1_2026": variant_2026,
            "source_part2": "demidova_2025.pdf",
            "part1_match": part1_match,
            "part2_match": part2_match,
        },
        "variants": [
            {
                "variant_number": variant_2025,
                "tasks": tasks,
            }
        ],
    }
    return payload, stats


def sync_images(variants: range) -> int:
    IMG_DST.mkdir(parents=True, exist_ok=True)
    copied = 0
    for variant in variants:
        for src in IMG_SRC.glob(f"v{variant}_*.png"):
            dst = IMG_DST / src.name
            if not dst.exists() or src.stat().st_mtime > dst.stat().st_mtime:
                shutil.copy2(src, dst)
                copied += 1
    return copied


def load_part1_keys_2025(variant: int, keys_2026: dict[int, dict[int, str]]) -> dict[int, str]:
    _, keys, _ = part1_source_and_keys(variant, keys_2026)
    return keys


def part2_match_label(variant: int) -> str:
    if variant in PART2_SHIFT_MATCH:
        return f"shift+10→2026_v{variant + 10}"
    return "individual_ocr"


def main() -> int:
    parser = argparse.ArgumentParser(description="Сборка demidova_2025_v*.json")
    parser.add_argument("--from", dest="from_variant", type=int, default=1)
    parser.add_argument("--to", dest="to_variant", type=int, default=30)
    parser.add_argument("--skip-images", action="store_true")
    parser.add_argument("--import-db", action="store_true")
    parser.add_argument(
        "--regenerate-keys",
        action="store_true",
        help="Пересобрать answer_keys_part2_demidova_2025.json из OCR решений",
    )
    args = parser.parse_args()

    variants = range(args.from_variant, args.to_variant + 1)

    if not IMG_SRC.is_dir():
        raise SystemExit(f"Папка с картинками не найдена: {IMG_SRC}")

    copied = 0
    if not args.skip_images:
        copied = sync_images(variants)
        print(f"[IMG] синхронизировано новых/обновлённых PNG: {copied}")

    if args.regenerate_keys:
        path = write_part2_answer_keys()
        print(f"[KEYS] пересобраны ключи части 2: {path}")

    load_part2_answer_keys()
    keys_2026 = load_part1_keys()
    all_stats: dict[int, dict] = {}

    for variant in variants:
        variant_2026, part1_keys, part1_match = part1_source_and_keys(variant, keys_2026)
        part2_texts, part2_answers = get_part2_for_variant(variant)
        part2_match = part2_match_label(variant)
        payload, stats = build_variant(
            variant,
            part1_keys,
            part2_texts,
            part2_answers,
            variant_2026=variant_2026,
            part1_match=part1_match,
            part2_match=part2_match,
        )
        out_path = BOOKS_DIR / f"demidova_2025_v{variant}.json"
        out_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        all_stats[variant] = stats
        print(
            f"[JSON] v{variant}: p1={part1_match}→2026_v{variant_2026} "
            f"p1_keys={stats['part1_key_matches']}/20 "
            f"p2={part2_match} "
            f"png={stats['images_on_disk']} "
            f"p2_stub={stats['part2_stub_tasks']} "
            f"missing_p2_ans={stats['missing_part2_answer']}"
        )

    report_path = ROOT / "demidova_2025_build_report.txt"
    lines = [
        f"ОТЧЁТ СБОРКИ ДЕМИДОВА 2025 (v{args.from_variant}–v{args.to_variant})",
        "=" * 72,
        "",
        "v1–v15: часть 1 из 2026 v(N+10), ключи 2025.",
        "v16–v28: часть 1 из 2026 vN (same), ключи load_part1_keys()[N].",
        "v29–v30: часть 1 из 2026 vN, ключи из JSON 2026 (нет в таблице).",
        "v16–v18 часть 2: тексты 2026 v(N+10), ответы OCR решений PDF 2025.",
        "v19–v30 часть 2: индивидуальный OCR PDF 2025 + ключи решений.",
        f"Ключи части 2: data/books/answer_keys_part2_demidova_2025.json",
        f"Доп. ключи v16–v30: data/books/answer_keys_part2_demidova_2025_v16_v30.json",
        f"Источник картинок: {IMG_SRC}",
        f"Путь в JSON/static: static/media/books/demidova/2025/",
        f"Синхронизировано PNG: {copied}",
        "",
    ]
    for variant in variants:
        stats = all_stats[variant]
        lines.append(f"Вариант {variant}")
        lines.append(
            f"  Часть 1: {stats['part1_match']} → 2026 v{stats['source_part1_2026']} "
            f"({stats['part1_key_matches']}/20 ключей)"
        )
        lines.append(f"  Часть 2: {stats['part2_match']}")
        lines.append(f"  PNG на диске: {stats['images_on_disk']} ({stats['image_tasks']})")
        if stats["answer_fixes"]:
            lines.append(f"  Исправлены ответы части 1: {stats['answer_fixes']}")
        if stats["part2_stub_tasks"]:
            lines.append(f"  Заглушки текста части 2: {stats['part2_stub_tasks']}")
        if stats["missing_part2_text"]:
            lines.append(f"  Нет текста части 2: {stats['missing_part2_text']}")
        if stats["missing_part2_answer"]:
            lines.append(f"  Нет ответа части 2: {stats['missing_part2_answer']}")
        if stats["missing_images"]:
            lines.append(f"  В 2026 были картинки, в 2025 нет: {stats['missing_images']}")
        if stats["empty_text"]:
            lines.append(f"  Пустой текст: {stats['empty_text']}")
        lines.append("")

    report_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    print(f"[REPORT] {report_path}")

    if args.import_db:
        from database import Base, SessionLocal, sync_engine
        from parsers.book_parser import import_book_file

        Base.metadata.create_all(sync_engine)
        db = SessionLocal()
        try:
            total_created = 0
            total_updated = 0
            for variant in variants:
                stats = import_book_file(db, BOOKS_DIR / f"demidova_2025_v{variant}.json")
                total_created += stats["created"]
                total_updated += stats["updated"]
            print(f"[DB] создано {total_created}, обновлено {total_updated}")
        finally:
            db.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
