#!/usr/bin/env python3
"""Проверка части 2 (№21–26) сборника Демидова 2026: ответ из OCR-решения vs BookTask.answer.

Для вариантов 1–30:
  1) парсит тексты официальных решений и итоговые «Ответ: …»;
  2) сравнивает с эталоном BookTask.answer (официальный ключ в БД);
  3) помечает расхождения / отсутствие ответа как «требующие проверки»;
  4) печатает итоговую таблицу и сохраняет отчёт.

Примеры:
  python scripts/check_demidova_2026_part2_solutions.py
  python scripts/check_demidova_2026_part2_solutions.py --variants 1-30
  python scripts/check_demidova_2026_part2_solutions.py --refresh-solutions
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from check_answers import answers_equal  # noqa: E402
from database import BookAuthor, BookTask, SessionLocal  # noqa: E402
from scripts.demidova_2025_part2_parser import ANSWER_LINE, GARBAGE_ANSWER, normalize_answer  # noqa: E402
from scripts.demidova_2026_part2_parser import (  # noqa: E402
    OFFICIAL_SOLUTIONS_CACHE,
    PART2_OFFICIAL_TASK_NUMBERS,
    answers_from_text,
    clean_extracted_answer,
    extract_all_official_solutions,
    extract_numeric_answers_for_variant,
    load_or_build_page_map,
    write_json,
)

REPORT_PATH = ROOT / "backups" / "demidova_2026_part2_db_check_report.txt"
JSON_REPORT_PATH = ROOT / "backups" / "demidova_2026_part2_db_check_report.json"


@dataclass
class ProblemRow:
    variant: int
    task: int
    solution_answer: str
    official_key: str
    reason: str


def _parse_variants(raw: str | None) -> list[int]:
    if not raw:
        return list(range(1, 31))
    values: list[int] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            left, right = part.split("-", 1)
            values.extend(range(int(left), int(right) + 1))
        else:
            values.append(int(part))
    return sorted(set(values))


def load_booktask_answers(
    *,
    year: int = 2026,
    variants: list[int],
) -> dict[tuple[int, int], str]:
    """Официальный ключ = BookTask.answer (в схеме нет correct_answer)."""
    db = SessionLocal()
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
        return {
            (int(row.variant_number), int(row.task_number)): str(row.answer or "").strip()
            for row in rows
        }
    finally:
        db.close()


def load_or_refresh_solutions(
    *,
    variants: list[int],
    refresh: bool,
) -> dict[int, dict[int, str]]:
    page_map = load_or_build_page_map(regenerate=refresh)
    if refresh or not OFFICIAL_SOLUTIONS_CACHE.exists():
        print("Парсинг OCR-решений…", flush=True)
        payload = extract_all_official_solutions(variants=variants, page_map=page_map)
        write_json(OFFICIAL_SOLUTIONS_CACHE, payload)
    else:
        payload = json.loads(OFFICIAL_SOLUTIONS_CACHE.read_text(encoding="utf-8"))
        print(f"Кэш решений: {OFFICIAL_SOLUTIONS_CACHE}", flush=True)

    result: dict[int, dict[int, str]] = {}
    for variant_str, tasks in payload.items():
        variant = int(variant_str)
        if variant not in variants:
            continue
        result[variant] = {int(t): str(text) for t, text in tasks.items()}
    return result


def extract_answer_from_solution_text(solution_text: str) -> str | None:
    found = [clean_extracted_answer(a) for a in answers_from_text(solution_text or "")]
    found = [a for a in found if a]
    if found:
        return found[-1]
    raw_hits: list[str] = []
    for match in ANSWER_LINE.finditer(solution_text or ""):
        ans = clean_extracted_answer(normalize_answer(match.group(1)))
        if ans and not GARBAGE_ANSWER.search(ans):
            raw_hits.append(ans)
    return raw_hits[-1] if raw_hits else None


def check_variants(
    *,
    variants: list[int],
    refresh_solutions: bool = False,
) -> tuple[list[ProblemRow], dict]:
    solutions = load_or_refresh_solutions(variants=variants, refresh=refresh_solutions)
    page_map = load_or_build_page_map()
    keys = load_booktask_answers(variants=variants)

    problems: list[ProblemRow] = []
    stats = {
        "variants": len(variants),
        "tasks_total": 0,
        "ok": 0,
        "mismatch": 0,
        "answer_not_found": 0,
        "key_missing": 0,
        "solution_missing": 0,
    }

    for variant in variants:
        print(f"Вариант {variant}…", flush=True)
        # Надёжнее извлечь ответы заново из кусков (с очисткой),
        # даже если кэш решений уже есть.
        parsed_answers = extract_numeric_answers_for_variant(
            variant, page_map=page_map
        )
        variant_solutions = solutions.get(variant, {})

        for task in PART2_OFFICIAL_TASK_NUMBERS:
            stats["tasks_total"] += 1
            official = keys.get((variant, task), "")
            solution_text = variant_solutions.get(task, "")

            if not solution_text.strip():
                stats["solution_missing"] += 1
                problems.append(
                    ProblemRow(
                        variant=variant,
                        task=task,
                        solution_answer="—",
                        official_key=official or "—",
                        reason="Текст решения не найден",
                    )
                )
                continue

            parsed = parsed_answers.get(task)
            if not parsed:
                parsed = extract_answer_from_solution_text(solution_text)

            if not official:
                stats["key_missing"] += 1
                problems.append(
                    ProblemRow(
                        variant=variant,
                        task=task,
                        solution_answer=parsed or "—",
                        official_key="—",
                        reason="Официальный ключ отсутствует в BookTask.answer",
                    )
                )
                continue

            if not parsed:
                stats["answer_not_found"] += 1
                problems.append(
                    ProblemRow(
                        variant=variant,
                        task=task,
                        solution_answer="—",
                        official_key=official,
                        reason="Ответ не найден в тексте решения",
                    )
                )
                continue

            if answers_equal(parsed, official, task):
                stats["ok"] += 1
                continue

            stats["mismatch"] += 1
            problems.append(
                ProblemRow(
                    variant=variant,
                    task=task,
                    solution_answer=parsed,
                    official_key=official,
                    reason="Несовпадение ответа",
                )
            )

    return problems, stats


def format_table(problems: list[ProblemRow], stats: dict) -> str:
    lines: list[str] = [
        "ПРОВЕРКА ЧАСТИ 2 — ДЕМИДОВА 2026 (варианты 1–30, задания 21–26)",
        "=" * 100,
        "Эталон: BookTask.answer (demidova / 2026)",
        "Источник решений: OCR официальных решений PDF → official_solutions_demidova_2026.json",
        "",
        (
            f"Всего задач: {stats['tasks_total']} | OK: {stats['ok']} | "
            f"требуют проверки: {len(problems)} "
            f"(несовпадение={stats['mismatch']}, "
            f"ответ не найден={stats['answer_not_found']}, "
            f"нет решения={stats['solution_missing']}, "
            f"нет ключа={stats['key_missing']})"
        ),
        "",
    ]

    if not problems:
        lines.append("Проблемных задач нет — все найденные ответы совпали с BookTask.answer.")
        return "\n".join(lines) + "\n"

    header = (
        f"{'Вариант':<12} {'№':>3}  {'Ответ в решении':<36} "
        f"{'Официальный ключ':<36} Причина"
    )
    lines.append(header)
    lines.append("-" * len(header))

    current_variant: int | None = None
    for row in problems:
        if current_variant != row.variant:
            if current_variant is not None:
                lines.append("")
            current_variant = row.variant
            lines.append(f"Вариант {row.variant}")
        sol = (row.solution_answer or "—").replace("\n", " ")
        key = (row.official_key or "—").replace("\n", " ")
        if len(sol) > 34:
            sol = sol[:31] + "..."
        if len(key) > 34:
            key = key[:31] + "..."
        lines.append(
            f"{'':<12} {row.task:>3}  {sol:<36} {key:<36} {row.reason}"
        )

    lines.append("")
    lines.append("Подробности (полные строки):")
    lines.append("-" * 100)
    for row in problems:
        lines.append(
            f"Вариант {row.variant} | задача {row.task}\n"
            f"  Ответ в решении : {row.solution_answer}\n"
            f"  Официальный ключ: {row.official_key}\n"
            f"  Причина         : {row.reason}\n"
        )
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Сверка ответов из OCR-решений Demidova 2026 part2 с BookTask.answer"
    )
    parser.add_argument("--variants", default="1-30")
    parser.add_argument(
        "--refresh-solutions",
        action="store_true",
        help="Перепарсить OCR-решения заново (иначе берётся кэш)",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=REPORT_PATH,
        help="Путь к текстовому отчёту",
    )
    args = parser.parse_args(argv)

    variants = _parse_variants(args.variants)
    problems, stats = check_variants(
        variants=variants,
        refresh_solutions=args.refresh_solutions,
    )
    report = format_table(problems, stats)

    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report, encoding="utf-8")

    JSON_REPORT_PATH.write_text(
        json.dumps(
            {
                "stats": stats,
                "problems": [
                    {
                        "variant": p.variant,
                        "task": p.task,
                        "solution_answer": p.solution_answer,
                        "official_key": p.official_key,
                        "reason": p.reason,
                    }
                    for p in problems
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    print()
    print(report)
    print(f"Отчёт сохранён: {report_path}")
    print(f"JSON: {JSON_REPORT_PATH}")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
