#!/usr/bin/env python3
"""Сверка ответов части 2 (21–26) demidova_2025_v*.json с первоисточником 2025."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from check_answers import Diff, answers_equal, short_text
from scripts.demidova_2025_part2_parser import KEYS_PATH, load_part2_answer_keys

REPORT_PATH = ROOT / "diff_report_2025_part2.txt"


def load_variant_tasks(variant: int) -> list[dict]:
    path = ROOT / "books" / f"demidova_2025_v{variant}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    for item in data.get("variants", []):
        if int(item.get("variant_number", 0)) == variant:
            return sorted(item.get("tasks", []), key=lambda t: t["task_number"])
    raise KeyError(variant)


def format_report(diffs: list[Diff], coverage: dict[int, dict[int, str]]) -> str:
    lines = [
        "СВЕРКА ОТВЕТОВ ЧАСТИ 2 — ДЕМИДОВА 2025 (v1–v30, задачи 21–26)",
        "=" * 72,
        "",
        f"Эталон: {KEYS_PATH.relative_to(ROOT)} (OCR решений demidova_2025.pdf, стр. 233+)",
        "",
    ]
    for variant in range(1, 31):
        keys = coverage.get(variant, {})
        missing = [n for n in range(21, 27) if n not in keys]
        lines.append(
            f"Вариант {variant}: ключей {len(keys)}/6"
            + (f", нет эталона для {missing}" if missing else "")
        )
    lines.append("")
    if not diffs:
        lines.append("Расхождений нет — все ответы части 2 совпадают с первоисточником.")
    else:
        lines.append(f"Найдено расхождений: {len(diffs)}")
        lines.append("")
        for diff in diffs:
            lines.append(
                f"v{diff.variant} t{diff.task_number}: "
                f"JSON={diff.system_answer!r} эталон={diff.reference_answer!r}"
            )
            lines.append(f"  текст: {diff.text_snippet}")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    reference = load_part2_answer_keys()
    diffs: list[Diff] = []

    for variant in range(1, 31):
        try:
            tasks = load_variant_tasks(variant)
        except KeyError:
            continue
        keys = reference.get(variant, {})
        for task in tasks:
            num = int(task["task_number"])
            if num < 21:
                continue
            system = str(task.get("answer") or "").strip()
            ref = keys.get(num)
            if ref is None:
                if system:
                    diffs.append(
                        Diff(
                            variant=variant,
                            task_number=num,
                            system_answer=system,
                            reference_answer="(нет эталона)",
                            text_snippet=short_text(task.get("text", "")),
                        )
                    )
                continue
            if answers_equal(system, ref, num):
                continue
            diffs.append(
                Diff(
                    variant=variant,
                    task_number=num,
                    system_answer=system or "(пусто)",
                    reference_answer=ref,
                    text_snippet=short_text(task.get("text", "")),
                )
            )

    report = format_report(diffs, reference)
    print(report)
    REPORT_PATH.write_text(report, encoding="utf-8")
    print(f"\nОтчёт сохранён: {REPORT_PATH}")
    return 1 if diffs else 0


if __name__ == "__main__":
    raise SystemExit(main())
