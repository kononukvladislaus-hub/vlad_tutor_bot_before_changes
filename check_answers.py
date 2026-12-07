#!/usr/bin/env python3
"""Read-only check: system answers in books/*.json vs reference keys from the сборник."""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

# Сравнение выполняем локально: answers_match из database.py ломает минусы и 10^n.

OCR_DIR = ROOT / "data" / "books" / ".ocr_cache"
REPORT_PATH = ROOT / "diff_report.txt"

# Part 1 keys v1–10 (book p.222), v11–20 (p.232), transcribed from answer-key scans.
PART1_V1_10: dict[int, list[str]] = {
    1: ["-2", "0", "1,5", "-2,5", "11,25", "11,25", "300", "275", "25", "2,5"],
    2: ["8", "6", "80", "0,5", "0,2", "0,15", "486", "0,5", "10", "1,5"],
    3: ["12", "-1200", "9", "6", "19,2", "20", "0,05", "1,5", "30", "45"],
    4: ["0,2", "0,3", "0,8", "1,25", "125", "1,6", "16", "2,25", "2000", "0,5"],
    5: ["145", "23", "134", "25", "34", "125", "125", "34", "125", "345"],
    6: ["31", "42", "23", "11", "13", "22", "13", "33", "12", "11"],
    7: ["60", "30", "900", "600", "2", "4", "2,5", "10", "2", "2"],
    8: ["1200", "375", "2000", "250", "25", "20", "900", "5", "110", "70"],
    9: ["25", "134", "235", "14", "34", "125", "23", "145", "34", "123"],
    10: ["21", "22", "11", "32", "22", "21", "33", "33", "13", "12"],
    11: ["9", "8", "320", "20", "2", "0,4", "1,25", "162", "10", "20"],
    12: ["1", "0,5", "1,8", "0,3", "50", "4", "4", "5", "15", "5"],
    13: ["4", "3", "73", "63", "30", "40", "6", "4", "1", "2"],
    14: ["34", "25", "34", "125", "23", "145", "235", "14", "23", "13"],
    15: ["12", "12", "13", "23", "21", "43", "13", "23", "23", "11"],
    16: ["24,5", "1,75", "35", "5", "1", "2", "104", "157", "20", "16"],
    17: ["23", "11", "42", "31", "12", "11", "43", "12", "14", "12"],
    18: ["134", "25", "24", "135", "13", "245", "45", "123", "234", "123"],
    19: ["4,40,2", "0,200,01", "2,60,2", "1,000,05", "1363", "136,02,5", "3,20,1", "2,80,2", "451", "422"],
    20: ["13", "24", "15", "34", "45", "25", "45", "13", "34", "25"],
}

PART1_V11_20: dict[int, list[str]] = {
    1: ["2", "-225", "-12", "4", "12", "150", "12", "22", "3,5", "0"],
    2: ["40", "2", "250", "200", "0,4", "0,2", "10", "75", "63", "4"],
    3: ["10", "26,4", "3,2", "256", "2,5", "32", "4", "1,6", "1,6", "3"],
    4: ["78", "0,27", "3", "1,5", "200", "1,2", "100", "8", "60", "1"],
    5: ["13", "25", "45", "123", "145", "23", "135", "24", "135", "24"],
    6: ["12", "43", "21", "11", "14", "32", "41", "32", "24", "13"],
    7: ["4", "37,5", "360", "450", "1200", "900", "200", "400", "5", "3"],
    8: ["200", "100", "2", "1", "150", "300", "252", "36", "80", "1600"],
    9: ["12", "345", "125", "34", "234", "15", "23", "145", "135", "24"],
    10: ["31", "32", "32", "23", "33", "12", "32", "13", "23", "12"],
    11: ["3", "10", "2,4", "2", "4,5", "1", "1,5", "0,8", "24", "1,5"],
    12: ["0", "3", "2", "8", "0,25", "1", "6,25", "12", "0,15", "4"],
    13: ["4", "3", "75", "60", "65", "40", "2,25", "16", "10", "8"],
    14: ["145", "23", "234", "45", "34", "125", "124", "35", "15", "234"],
    15: ["11", "12", "22", "21", "12", "22", "32", "22", "21", "12"],
    16: ["234", "91", "34", "34", "12", "7", "10", "5", "38", "31"],
    17: ["13", "11", "42", "31", "11", "23", "13", "33", "22", "22"],
    18: ["135", "24", "124", "35", "35", "124", "23", "145", "25", "134"],
    19: ["7481", "100,70,1", "2,700,05", "2,70,1", "2921", "191", "3,00,2", "453", "1,500,05", "3,00,2"],
    20: ["25", "14", "35", "24", "14", "24", "12", "34", "13", "24"],
}


@dataclass
class Diff:
    variant: int
    task_number: int
    system_answer: str
    reference_answer: str
    text_snippet: str


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def variant_json_path(variant: int) -> Path:
    if variant in (1, 2):
        return ROOT / "books" / "demidova_2026_v1_v2.json"
    if 3 <= variant <= 6:
        return ROOT / "books" / "demidova_2026_v3_v6.json"
    return ROOT / "books" / f"demidova_2026_v{variant}.json"


def load_variant_tasks(variant: int) -> list[dict]:
    data = load_json(variant_json_path(variant))
    for item in data.get("variants", []):
        if int(item.get("variant_number", 0)) == variant:
            return sorted(item.get("tasks", []), key=lambda t: t["task_number"])
    raise KeyError(f"variant {variant} not found in {variant_json_path(variant)}")


def load_part1_keys() -> dict[int, dict[int, str]]:
    keys: dict[int, dict[int, str]] = {v: {} for v in range(1, 29)}

    for task, row in PART1_V1_10.items():
        for idx, answer in enumerate(row, start=1):
            if idx not in keys:
                print(
                    f"[WARN] Пропуск ключа части 1: вариант {idx} вне диапазона 1–28 "
                    f"(задача {task})",
                    file=sys.stderr,
                )
                continue
            keys[idx][task] = answer

    for task, row in PART1_V11_20.items():
        for idx, answer in enumerate(row, start=11):
            if idx not in keys:
                print(
                    f"[WARN] Пропуск ключа части 1: вариант {idx} вне диапазона 1–28 "
                    f"(задача {task})",
                    file=sys.stderr,
                )
                continue
            keys[idx][task] = answer

    part1_json = load_json(ROOT / "data" / "books" / "answer_keys_part1_v21_v28.json")
    for variant_str, answers in part1_json.items():
        variant = int(variant_str)
        if variant not in keys:
            print(
                f"[WARN] Пропуск ключей части 1 для варианта {variant}: "
                "скрипт сверяет только варианты 1–28",
                file=sys.stderr,
            )
            continue
        for task_idx, answer in enumerate(answers, start=1):
            keys[variant][task_idx] = answer

    return keys


def load_part2_keys_json() -> dict[int, dict[int, str]]:
    raw = load_json(ROOT / "data" / "books" / "answer_keys_part2_v21_v28.json")
    result: dict[int, dict[int, str]] = {}
    for variant_str, tasks in raw.items():
        variant = int(variant_str)
        if variant < 21 or variant > 28:
            print(
                f"[WARN] Пропуск ключей части 2 для варианта {variant}: "
                "скрипт сверяет только варианты 21–28",
                file=sys.stderr,
            )
            continue
        result[variant] = {
            int(task_str): str(answer) for task_str, answer in tasks.items()
        }
    return result


def read_solution_ocr_pages() -> str:
    """Concatenate OCR of solution section (book pages ~234–325)."""
    chunks: list[str] = []
    for path in sorted(OCR_DIR.glob("demidova_2026_p*.txt")):
        name = path.stem
        page_num = int(name.split("_p")[1].split("_")[0])
        if page_num < 225 or page_num > 325:
            continue
        chunks.append(path.read_text(encoding="utf-8"))
    return "\n\n".join(chunks)


ANSWER_LINE = re.compile(
    r"(?is)(?:^|\n)\s*От[вb][eе]т\s*[:;]\s*(.+?)(?=\n|$)",
)
VARIANT_HEADER = re.compile(r"(?i)(?:^|\n)\s*Вариант\s+(\d+)\s*(?:\n|$)")
TASK_HEADER = re.compile(r"(?m)^\s*(2[1-6])\s*$")
GARBAGE_ANSWER = re.compile(
    r"(?i)(?:критер|балл|закон|формул|решени|теори|обоснован|выполнени|"
    r"приведено|элемент|недостат|издатель|копир|sbor25|допуска)",
)


def normalize_task_answer(raw: str) -> str:
    text = raw.strip()
    text = re.sub(r"\s+", " ", text)
    text = text.rstrip(".")
    text = re.sub(r"^(?:[A-Za-zА-Яа-яё0-9]+\s*=\s*)+", "", text)
    text = re.sub(
        r"\s*(?:м/с²|м/с2|м/с|см|мм|км|кг|г|мг|дж|кдж|н|кн|па|кпа|мпа|"
        r"вт|квт|а|ма|кл|с|мс|мин|л|мл|м³|м3|дптр|мкф|мгн|ф|ом|град\.?|°[cс]?)\.?\s*$",
        "",
        text,
        flags=re.I,
    )
    return text.strip()


def is_plausible_answer(answer: str) -> bool:
    if not answer or len(answer) > 40:
        return False
    if GARBAGE_ANSWER.search(answer):
        return False
    low = answer.lower()
    if "график" in low:
        return True
    if "получ" in low or "отда" in low:
        return ";" in answer or "," in answer or len(answer) <= 30
    # Отбрасываем OCR-мусор с длинными русскими словами.
    if re.search(r"[а-яё]{4,}", low):
        return False
    return True


def compact_text(value: str) -> str:
    text = str(value or "").strip().lower()
    text = text.replace("ё", "е")
    text = re.sub(r"\s+", "", text)
    text = text.replace("·", "*").replace("×", "*").replace("−", "-")
    text = text.replace(";", ",")
    return text


def sorted_digits(value: str) -> str:
    return "".join(sorted(re.findall(r"\d", value)))


def is_multi_select_digits(value: str) -> bool:
    compact = compact_text(value)
    return bool(compact) and re.fullmatch(r"\d+", compact) and len(compact) > 1


def is_simple_decimal(value: str) -> bool:
    compact = compact_text(value)
    return bool(re.fullmatch(r"-?\d+[,.]?\d*", compact))


def parse_decimal(value: str) -> str | None:
    compact = compact_text(value).replace(",", ".")
    match = re.fullmatch(r"(-?\d+(?:\.\d+)?)", compact)
    if match:
        return match.group(1)
    return None


def parse_measurement_key(value: str) -> tuple[str, str] | None:
    """Ключи задания 19: «4,40,2» → (4.4, 0.2)."""
    parts = [p for p in compact_text(value).split(",") if p]
    if len(parts) < 2:
        return None
    if len(parts) == 2 and all(p.isdigit() for p in parts):
        return parts[0], parts[1]
    if len(parts) >= 3:
        return ".".join(parts[:-1]), parts[-1]
    return None


def answers_equal(system: str, reference: str, task_number: int) -> bool:
    if compact_text(system) == compact_text(reference):
        return True

    ref = str(reference or "").strip()
    sys = str(system or "").strip()

    if "график" in compact_text(ref):
        return "график" in compact_text(sys)

    if ";" in ref or ("получ" in compact_text(ref) or "отда" in compact_text(ref)):
        ref_parts = [p for p in re.split(r"[;,]", compact_text(ref)) if p]
        sys_parts = [p for p in re.split(r"[;,]", compact_text(sys)) if p]
        return sorted(ref_parts) == sorted(sys_parts)

    if task_number == 19:
        ref_pair = parse_measurement_key(ref)
        sys_pair = parse_measurement_key(sys)
        if ref_pair and sys_pair:
            return ref_pair == sys_pair
        ref_digits = sorted_digits(ref)
        sys_digits = sorted_digits(sys)
        if len(ref_digits) >= 3 and ref_digits == sys_digits:
            return True

    if is_multi_select_digits(ref):
        return sorted_digits(sys) == sorted_digits(ref)

    ref_num = parse_decimal(ref)
    sys_num = parse_decimal(sys)
    if ref_num is not None and sys_num is not None:
        return ref_num == sys_num

    if re.search(r"10\^?[+-]?\d+", compact_text(ref)) or "*" in compact_text(ref):
        return compact_text(sys) == compact_text(ref)

    return False


def extract_part2_from_solutions(text: str) -> dict[int, dict[int, str]]:
    """Последовательный разбор решений: после каждого блока 21–26 начинается новый вариант."""
    result: dict[int, dict[int, str]] = {}
    variant = 1
    current_task: int | None = None
    current_block: list[str] = []

    def flush_task() -> None:
        nonlocal current_task, current_block
        if variant > 20 or current_task is None:
            current_block = []
            return
        block_text = "\n".join(current_block)
        answers = ANSWER_LINE.findall(block_text)
        if answers:
            answer = normalize_task_answer(answers[-1])
            if is_plausible_answer(answer):
                result.setdefault(variant, {})[current_task] = answer
        current_block = []

    lines = text.splitlines()
    started = False
    for line in lines:
        header = VARIANT_HEADER.search(line)
        if header:
            vnum = int(header.group(1))
            if vnum <= 20:
                flush_task()
                variant = vnum
                current_task = None
                started = True
            continue

        task_match = TASK_HEADER.match(line.strip())
        if task_match:
            task_num = int(task_match.group(1))
            if not started and task_num == 21:
                started = True
            if not started:
                continue
            if task_num == 21 and current_task == 26:
                flush_task()
                variant += 1
            elif current_task is not None:
                flush_task()
            current_task = task_num
            current_block = []
            continue

        if current_task is not None:
            current_block.append(line)

    flush_task()
    return result


def short_text(text: str, limit: int = 120) -> str:
    one_line = re.sub(r"\s+", " ", text or "").strip()
    if len(one_line) <= limit:
        return one_line
    return one_line[: limit - 1] + "…"


def compare_variant(
    variant: int,
    tasks: list[dict],
    part1_keys: dict[int, str],
    part2_keys: dict[int, str],
) -> list[Diff]:
    diffs: list[Diff] = []
    for task in tasks:
        num = int(task["task_number"])
        system = str(task.get("answer") or "").strip()
        reference = part1_keys.get(num) if num <= 20 else part2_keys.get(num)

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
    return diffs


def format_report(diffs: list[Diff], part2_coverage: dict[int, int]) -> str:
    lines = [
        "ОТЧЁТ О РАСХОЖДЕНИЯХ ОТВЕТОВ (Демидова 2026, варианты 1–28)",
        "=" * 72,
        "",
        "Источники эталонов:",
        "  • Задания 1–20, варианты 1–20: таблица ключей (стр. 222–232 PDF)",
        "  • Задания 1–20, варианты 21–28: data/books/answer_keys_part1_v21_v28.json",
        "  • Задания 21–26, варианты 21–28: data/books/answer_keys_part2_v21_v28.json",
        "  • Задания 21–26, варианты 1–20: не проверялись (ключи только в полных решениях PDF)",
        "",
        f"Всего расхождений: {len(diffs)}",
        "",
    ]

    if part2_coverage:
        lines.append(
            "Примечание: OCR-ключи части 2 для v1–20 не включены в отчёт "
            f"(извлечено из скана не более {max(part2_coverage.values(), default=0)} задач на вариант)."
        )
        lines.append("")

    if not diffs:
        lines.append("Расхождений не найдено.")
        return "\n".join(lines)

    current_variant: int | None = None
    for item in diffs:
        if item.variant != current_variant:
            current_variant = item.variant
            lines.append("-" * 72)
            lines.append(f"Вариант №{current_variant}")
            lines.append("-" * 72)
        lines.append(f"  Задача №{item.task_number}")
        lines.append(f"    Ответ в системе : {item.system_answer}")
        lines.append(f"    Эталонный ключ  : {item.reference_answer}")
        lines.append(f"    Текст (кратко)  : {item.text_snippet}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    part1 = load_part1_keys()
    part2_json = load_part2_keys_json()
    part2_ocr = extract_part2_from_solutions(read_solution_ocr_pages())

    part2_coverage = {v: len(part2_ocr.get(v, {})) for v in range(1, 21)}

    all_diffs: list[Diff] = []
    for variant in range(1, 29):
        tasks = load_variant_tasks(variant)
        p1 = part1.get(variant, {})
        p2 = {}
        # Ключи части 2 для v1–20 в OCR решений надёжно не извлекаются (скан, разметка).
        # Сравниваем часть 2 только для v21–28 по JSON-ключам.
        if variant >= 21:
            p2.update(part2_json.get(variant, {}))

        all_diffs.extend(compare_variant(variant, tasks, p1, p2))

    all_diffs.sort(key=lambda d: (d.variant, d.task_number))
    report = format_report(all_diffs, part2_coverage)
    print(report)
    REPORT_PATH.write_text(report, encoding="utf-8")
    print(f"\nОтчёт сохранён: {REPORT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
