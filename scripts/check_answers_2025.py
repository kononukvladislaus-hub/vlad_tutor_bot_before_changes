#!/usr/bin/env python3
"""Проверка ответов demidova_2025_v*.json против ключей сборника 2025."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from check_answers import Diff, answers_equal, format_report, load_part1_keys, short_text

SOURCE_OFFSET = 10
REPORT_PATH = ROOT / "diff_report_2025.txt"


def load_variant_tasks(variant: int) -> list[dict]:
    path = ROOT / "books" / f"demidova_2025_v{variant}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    for item in data.get("variants", []):
        if int(item.get("variant_number", 0)) == variant:
            return sorted(item.get("tasks", []), key=lambda t: t["task_number"])
    raise KeyError(variant)


def load_part1_keys_2025() -> dict[int, dict[int, str]]:
    keys_2026 = load_part1_keys()
    result: dict[int, dict[int, str]] = {}
    for variant in range(1, 16):
        result[variant] = keys_2026[variant + SOURCE_OFFSET]
    for variant in range(16, 29):
        result[variant] = keys_2026[variant]
    for variant in (29, 30):
        path = ROOT / "books" / f"demidova_2026_v{variant}.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        tasks = payload["variants"][0]["tasks"]
        result[variant] = {
            int(task["task_number"]): str(task.get("answer") or "").strip()
            for task in tasks
            if int(task["task_number"]) <= 20
        }
    return result


def main() -> int:
    part1 = load_part1_keys_2025()
    diffs: list[Diff] = []

    for variant in range(1, 31):
        try:
            tasks = load_variant_tasks(variant)
        except KeyError:
            continue
        keys = part1.get(variant, {})
        for task in tasks:
            num = int(task["task_number"])
            if num > 20:
                continue
            system = str(task.get("answer") or "").strip()
            reference = keys.get(num)
            if reference is None:
                continue
            if answers_equal(system, reference, num):
                continue
            diffs.append(
                Diff(
                    variant=variant,
                    task_number=num,
                    system_answer=system or "(пусто)",
                    reference_answer=reference,
                    text_snippet=short_text(task.get("text", "")),
                )
            )

    report = format_report(diffs, part2_coverage={})
    report = report.replace(
        "Демидова 2026, варианты 1–28",
        f"Демидова 2025, варианты 1–30 (часть 1)",
    )
    print(report)
    REPORT_PATH.write_text(report, encoding="utf-8")
    print(f"\nОтчёт сохранён: {REPORT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
