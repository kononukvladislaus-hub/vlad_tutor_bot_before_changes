#!/usr/bin/env python3
"""Импорт официальных авторских решений Демидовой (часть 2, №21–26).

Читает OCR хвоста PDF («Возможное решение»), сопоставляет по номеру варианта
и задания, нормализует текст через LLM (Markdown + LaTeX) и сохраняет в
book_task_solutions с solution_source=official.

Примеры:
  # Только сырой OCR-кэш, без БД и без LLM
  python scripts/import_demidova_official_solutions.py --cache-only --variants 13,14,15

  # Импорт с LLM-очисткой (по умолчанию)
  python scripts/import_demidova_official_solutions.py --variants 13-15 --sleep 0.5

  # Без LLM (записать сырой OCR)
  python scripts/import_demidova_official_solutions.py --variants 14 --skip-llm-polish

  # Переполировать даже при попадании в clean-кэш
  python scripts/import_demidova_official_solutions.py --variants 14 --force-polish

  # Пачками по 5 вариантов (пауза между пачками)
  python scripts/import_demidova_official_solutions.py --all --batch-size 5 --batch-pause 3
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env")

from scripts.demidova_2025_part2_parser import (  # noqa: E402
    OFFICIAL_SOLUTIONS_CACHE,
    OFFICIAL_SOLUTIONS_CLEAN_CACHE,
    PART2_OFFICIAL_TASK_NUMBERS,
    extract_all_official_solutions,
    import_official_solutions_to_db,
    write_official_solutions_cache,
)


def _parse_variants(raw: str | None) -> list[int] | None:
    if not raw:
        return None
    values: list[int] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            left, right = part.split("-", 1)
            start, end = int(left), int(right)
            values.extend(range(start, end + 1))
        else:
            values.append(int(part))
    return sorted(set(values))


def _merge_cache(new_payload: dict[str, dict[str, str]]) -> Path:
    merged: dict[str, dict[str, str]] = {}
    if OFFICIAL_SOLUTIONS_CACHE.exists():
        try:
            loaded = json.loads(OFFICIAL_SOLUTIONS_CACHE.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                merged = {
                    str(k): {str(tk): str(tv) for tk, tv in v.items()}
                    for k, v in loaded.items()
                    if isinstance(v, dict)
                }
        except json.JSONDecodeError:
            merged = {}
    merged.update(new_payload)
    return write_official_solutions_cache(merged)


def _clear_official_solution_caches() -> None:
    for path in (OFFICIAL_SOLUTIONS_CACHE, OFFICIAL_SOLUTIONS_CLEAN_CACHE):
        if path.exists():
            path.unlink()
            print(f"Удалён кэш: {path}")
        else:
            print(f"Кэш отсутствует: {path}")


def _assert_linear_task_coverage(payload: dict[str, dict[str, str]]) -> int:
    """Проверка: у каждого варианта ключи ровно 21..26 по порядку, без сдвигов."""
    expected = [str(n) for n in PART2_OFFICIAL_TASK_NUMBERS]
    bad = 0
    for variant_str, tasks in sorted(payload.items(), key=lambda x: int(x[0])):
        found = sorted(tasks.keys(), key=lambda x: int(x))
        if found != expected:
            bad += 1
            print(
                f"  ERROR v{variant_str}: покрытие {found} ≠ ожидаемым {expected} "
                "(запрещены сдвиги/эвристики по заголовкам)"
            )
    return bad


def _normalize_book_task_answer_units(
    *,
    year: int,
    variants: list[int],
    dry_run: bool = False,
) -> int:
    """Автокоррекция размерностей в BookTask.answer для выбранных вариантов."""
    from database import BookAuthor, BookTask, SessionLocal
    from services.answer_unit_fix import validate_and_correct_answer_unit

    db = SessionLocal()
    fixed = 0
    try:
        rows = (
            db.query(BookTask)
            .filter(
                BookTask.book_author == BookAuthor.DEMIDOVA,
                BookTask.book_year == year,
                BookTask.variant_number.in_(variants),
                BookTask.task_number.in_(list(PART2_OFFICIAL_TASK_NUMBERS)),
            )
            .order_by(BookTask.variant_number, BookTask.task_number)
            .all()
        )
        for task in rows:
            new_answer, fix = validate_and_correct_answer_unit(
                task.answer,
                content_html=task.content_html,
            )
            if not fix:
                continue
            print(
                f"  answer-unit v{task.variant_number} t{task.task_number}: "
                f"{fix.old_answer!r} → {fix.new_answer!r}"
            )
            if not dry_run:
                task.answer = new_answer
            fixed += 1
        if not dry_run and fixed:
            db.commit()
    finally:
        db.close()
    return fixed


def _sync_book_task_answers_from_keys(
    *,
    year: int,
    variants: list[int],
    dry_run: bool = False,
) -> int:
    """Проставляет BookTask.answer строго по номеру задачи из ключей части 2."""
    from database import BookAuthor, BookTask, SessionLocal
    from scripts.demidova_2025_part2_parser import load_part2_answer_keys
    from services.answer_unit_fix import apply_answer_unit_fix

    keys = load_part2_answer_keys()
    db = SessionLocal()
    updated = 0
    try:
        for variant in variants:
            by_task = keys.get(variant) or {}
            for task_number in PART2_OFFICIAL_TASK_NUMBERS:
                expected = by_task.get(task_number)
                if expected is None or not str(expected).strip():
                    continue
                task = (
                    db.query(BookTask)
                    .filter(
                        BookTask.book_author == BookAuthor.DEMIDOVA,
                        BookTask.book_year == year,
                        BookTask.variant_number == variant,
                        BookTask.task_number == task_number,
                    )
                    .first()
                )
                if task is None:
                    continue
                new_answer = apply_answer_unit_fix(
                    str(expected).strip(),
                    content_html=task.content_html,
                )
                if (task.answer or "").strip() == (new_answer or "").strip():
                    continue
                print(
                    f"  answer-sync v{variant} t{task_number}: "
                    f"{task.answer!r} → {new_answer!r}"
                )
                if not dry_run:
                    task.answer = new_answer
                updated += 1
        if not dry_run and updated:
            db.commit()
    finally:
        db.close()
    return updated


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Парсинг официальных решений Демидовой 2025 (часть 2), "
            "LLM-нормализация OCR и импорт в book_task_solutions"
        )
    )
    parser.add_argument(
        "--variants",
        default=None,
        help="Список/диапазон вариантов: 14 или 13-15 или 1,2,5",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Все варианты 1–30",
    )
    parser.add_argument(
        "--year",
        type=int,
        default=2025,
        help="Год сборника в БД (по умолчанию 2025)",
    )
    parser.add_argument(
        "--cache-only",
        action="store_true",
        help="Только пересобрать сырой JSON-кэш OCR, без БД и без LLM",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Не писать в БД (LLM не вызывается)",
    )
    parser.add_argument(
        "--no-overwrite",
        action="store_true",
        help="Не перезаписывать уже сохранённые official-решения",
    )
    parser.add_argument(
        "--skip-llm-polish",
        action="store_true",
        help="Сохранять сырой OCR без нормализации через LLM",
    )
    parser.add_argument(
        "--force-polish",
        action="store_true",
        help="Игнорировать clean-кэш и заново прогнать LLM",
    )
    parser.add_argument(
        "--sleep",
        type=float,
        default=0.4,
        help="Пауза между LLM-запросами очистки (сек)",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=5,
        metavar="N",
        help="Размер пачки вариантов при импорте/LLM (по умолчанию 5; 0 = без пачек)",
    )
    parser.add_argument(
        "--batch-pause",
        type=float,
        default=2.0,
        metavar="SEC",
        help="Пауза между пачками вариантов (сек, по умолчанию 2)",
    )
    parser.add_argument(
        "--preview",
        type=int,
        default=0,
        metavar="N",
        help="Показать превью N символов каждого извлечённого (сырого) решения",
    )
    return parser.parse_args()


def _chunked(items: list[int], size: int) -> list[list[int]]:
    if size <= 0:
        return [items]
    return [items[i : i + size] for i in range(0, len(items), size)]


def _empty_import_stats() -> dict[str, int]:
    return {
        "variants": 0,
        "tasks_found": 0,
        "created": 0,
        "updated": 0,
        "skipped": 0,
        "missing_book_task": 0,
        "polished": 0,
        "polish_cache_hits": 0,
        "polish_errors": 0,
    }


def _merge_stats(total: dict[str, int], part: dict[str, int]) -> None:
    for key in total:
        total[key] += int(part.get(key, 0))


def main() -> int:
    args = parse_args()
    variants = _parse_variants(args.variants)
    if args.all:
        variants = list(range(1, 31))
    if not variants:
        print("Укажите --variants … или --all")
        return 2

    # Полный сброс OCR/clean-кэшей перед импортом всей базы.
    if args.all:
        print("Очистка кэшей официальных решений…")
        _clear_official_solution_caches()
    elif args.force_polish and OFFICIAL_SOLUTIONS_CLEAN_CACHE.exists():
        OFFICIAL_SOLUTIONS_CLEAN_CACHE.unlink()
        print(f"Удалён clean-кэш: {OFFICIAL_SOLUTIONS_CLEAN_CACHE}")

    print(f"Извлечение официальных решений: варианты {variants}")
    payload = extract_all_official_solutions(variants=variants)
    # После очистки пишем кэш заново (без слияния со старыми сдвигами).
    if not OFFICIAL_SOLUTIONS_CACHE.exists():
        cache_path = write_official_solutions_cache(payload)
    else:
        cache_path = _merge_cache(payload)
    total_tasks = sum(len(v) for v in payload.values())
    print(f"Сырой OCR-кэш: {cache_path} ({len(payload)} вариантов, {total_tasks} решений)")

    coverage_errors = _assert_linear_task_coverage(payload)
    for variant in variants:
        found = sorted(payload.get(str(variant), {}), key=lambda x: int(x))
        print(f"  покрытие v{variant}: {[int(x) for x in found] or '—'}")

    if args.preview > 0:
        for variant_str, tasks in sorted(payload.items(), key=lambda x: int(x[0])):
            for task_str, text in sorted(tasks.items(), key=lambda x: int(x[0])):
                preview = text[: args.preview].replace("\n", " ")
                print(f"  v{variant_str} t{task_str}: {preview}…")

    if args.cache_only:
        return 0 if coverage_errors == 0 else 1

    print("Синхронизация BookTask.answer по номерам задач 21–26…")
    synced = _sync_book_task_answers_from_keys(
        year=args.year,
        variants=variants,
        dry_run=args.dry_run,
    )
    print(f"  синхронизировано ключей: {synced}")

    print("Нормализация единиц в BookTask.answer…")
    answer_fixed = _normalize_book_task_answer_units(
        year=args.year,
        variants=variants,
        dry_run=args.dry_run,
    )
    print(f"  исправлено единиц: {answer_fixed}")

    polish = not args.skip_llm_polish
    if polish and not args.dry_run:
        print("LLM-очистка OCR включена (Markdown + LaTeX)…")
    elif args.skip_llm_polish:
        print("LLM-очистка отключена — в БД уйдёт сырой OCR")

    if args.force_polish and OFFICIAL_SOLUTIONS_CLEAN_CACHE.exists():
        # На случай если clean успел появиться между шагами.
        OFFICIAL_SOLUTIONS_CLEAN_CACHE.unlink()
        print(f"Удалён clean-кэш: {OFFICIAL_SOLUTIONS_CLEAN_CACHE}")

    batches = _chunked(variants, args.batch_size)
    if len(batches) > 1:
        print(
            f"Пакетный импорт: {len(variants)} вариантов → "
            f"{len(batches)} пачек по ≤{args.batch_size}, "
            f"пауза между пачками {args.batch_pause:g} с"
        )

    stats = _empty_import_stats()
    for batch_idx, batch in enumerate(batches, start=1):
        if len(batches) > 1:
            print(f"\n— Пачка {batch_idx}/{len(batches)}: варианты {batch}")
        part = import_official_solutions_to_db(
            year=args.year,
            variants=batch,
            dry_run=args.dry_run,
            overwrite=not args.no_overwrite,
            regenerate_cache=False,
            polish_with_llm=polish,
            force_polish=args.force_polish,
            sleep_s=args.sleep,
        )
        _merge_stats(stats, part)
        if len(batches) > 1:
            print(
                f"  пачка {batch_idx}: "
                f"created={part.get('created', 0)}, updated={part.get('updated', 0)}, "
                f"polished={part.get('polished', 0)}, "
                f"cache_hits={part.get('polish_cache_hits', 0)}, "
                f"errors={part.get('polish_errors', 0)}"
            )
        if batch_idx < len(batches) and args.batch_pause > 0:
            print(f"  пауза {args.batch_pause:g} с перед следующей пачкой…")
            time.sleep(args.batch_pause)

    print(
        "Импорт: "
        f"variants={stats['variants']}, tasks={stats['tasks_found']}, "
        f"created={stats['created']}, updated={stats['updated']}, "
        f"skipped={stats['skipped']}, missing_book_task={stats['missing_book_task']}, "
        f"polished={stats.get('polished', 0)}, "
        f"polish_cache_hits={stats.get('polish_cache_hits', 0)}, "
        f"polish_errors={stats.get('polish_errors', 0)}"
        + (" (dry-run)" if args.dry_run else "")
    )
    if coverage_errors:
        print(f"WARNING: варианты с неполным покрытием 21–26: {coverage_errors}")
    return 0 if stats.get("polish_errors", 0) == 0 and coverage_errors == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
