#!/usr/bin/env python3
"""Парсинг официальных решений части 2 (№21–26) сборника Демидова 2026.

⚠️  АВТОМАТИЧЕСКИЙ текстовый парсинг решений из PDF ОТМЕНЁН:
    OCR даёт слишком много ложных срабатываний и путается в формулах.
    Для записи эталона и разбора в БД используйте:

      python scripts/set_book_solution.py \\
        --variant 2 --task 22 --answer "4 м/с" --solution-file sol.md

    или POST /api/admin/book-tasks/manual-solution

Команды extract/compare по умолчанию заблокированы.
Оставлены только ocr/discover для редкой диагностики (--i-know-legacy).

Исторические примеры (legacy):
  python scripts/demidova_2026_part2_parser.py discover
  python scripts/demidova_2026_part2_parser.py ocr --pages 284-326
  python scripts/demidova_2026_part2_parser.py extract --variants 1-30 --i-know-legacy
  python scripts/demidova_2026_part2_parser.py compare --variants 1-30 --i-know-legacy
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.demidova_2025_part2_parser import (  # noqa: E402
    ANSWER_LINE,
    GARBAGE_ANSWER,
    MIN_OFFICIAL_SOLUTION_CHARS,
    PART2_OFFICIAL_TASK_COUNT,
    PART2_OFFICIAL_TASK_NUMBERS,
    VARIANT_IN_SOLUTIONS,
    answers_from_text,
    clean_official_solution_text,
    is_plausible_answer,
    normalize_answer,
    normalize_spaces,
    parse_official_solutions_from_blob,
)

PDF_PATH = ROOT / "data" / "books" / "demidova_2026.pdf"
OCR_DIR = ROOT / "data" / "books" / ".ocr_cache"
ANSWERS_OCR_DIR = OCR_DIR / "demidova_2026_answers_p241_274"
KEYS_PATH = ROOT / "data" / "books" / "answer_keys_part2_demidova_2026.json"
BOOKS_DIR = ROOT / "books"
OFFICIAL_SOLUTIONS_CACHE = (
    ROOT / "data" / "books" / "official_solutions_demidova_2026.json"
)
OCR_ANSWERS_CACHE = (
    ROOT / "data" / "books" / "official_solution_answers_demidova_2026.json"
)
COMPARE_REPORT_PATH = (
    ROOT / "backups" / "demidova_2026_part2_solutions_vs_keys_report.txt"
)
PAGE_MAP_CACHE = ROOT / "data" / "books" / "demidova_2026_solution_page_map.json"

# Стартовые PDF-страницы решений (1-based). Уточняются discover'ом.
VARIANT_SOLUTION_STARTS_SEED: dict[int, int] = {
    1: 225,
    2: 234,  # OCR часто пишет «Вариант 21» вместо «Вариант 2»
    3: 238,
    4: 241,
    5: 243,
    6: 247,
    7: 251,
    8: 254,
    9: 257,
    10: 261,
    11: 265,
    12: 268,
    13: 271,
    14: 274,
    15: 278,
    16: 280,
    17: 283,
}

SOLUTIONS_PAGE_FIRST = 225
SOLUTIONS_PAGE_LAST = 326

# «Вариант N» в начале блока решений.
# В OCR 2026 часто слито с «Возможное решение» / «21», поэтому lookahead не отсекаем.
_VARIANT_HEADER_RE = re.compile(
    r"(?im)(?:^|\n|[.!?]\s+)\s*Вар\w{0,10}\s*(?P<num>\d{1,2})\b"
)


def answers_ocr_path(page_number: int) -> Path:
    return ANSWERS_OCR_DIR / f"d2026_ans_{page_number}.txt"


def general_ocr_matches(page_number: int) -> list[Path]:
    return sorted(OCR_DIR.glob(f"demidova_2026_p{page_number}_*.txt"))


def ocr_page(page_number: int) -> str:
    """Сплошной OCR страницы решений: answers-dir → general cache."""
    preferred = answers_ocr_path(page_number)
    if preferred.exists():
        text = preferred.read_text(encoding="utf-8").strip()
        if text:
            return text
    matches = general_ocr_matches(page_number)
    if matches:
        return matches[0].read_text(encoding="utf-8").strip()
    return ""


def ensure_answers_ocr_from_general(page_number: int) -> bool:
    """Копирует общий OCR в answers-dir, если answers-файла ещё нет."""
    dest = answers_ocr_path(page_number)
    if dest.exists() and dest.read_text(encoding="utf-8").strip():
        return False
    matches = general_ocr_matches(page_number)
    if not matches:
        return False
    ANSWERS_OCR_DIR.mkdir(parents=True, exist_ok=True)
    dest.write_text(matches[0].read_text(encoding="utf-8"), encoding="utf-8")
    return True


def read_solution_pages(start: int, end: int) -> str:
    chunks: list[str] = []
    for page in range(start, end + 1):
        text = ocr_page(page)
        if text:
            chunks.append(text.rstrip())
    return "\n".join(chunks)


def ocr_pdf_pages(
    pages: list[int],
    *,
    force: bool = False,
    scale: float = 2.2,
) -> list[int]:
    """EasyOCR недостающих страниц → demidova_2026_answers_…/d2026_ans_N.txt."""
    import fitz
    import numpy as np
    from PIL import Image

    import easyocr

    ANSWERS_OCR_DIR.mkdir(parents=True, exist_ok=True)
    todo = []
    for page in pages:
        path = answers_ocr_path(page)
        if not force and path.exists() and path.read_text(encoding="utf-8").strip():
            continue
        # если есть general — просто скопируем
        if not force and ensure_answers_ocr_from_general(page):
            print(f"COPY general→answers p{page}", flush=True)
            continue
        todo.append(page)
    if not todo:
        print("OCR: нечего делать (все страницы уже есть)", flush=True)
        return []

    print(f"Loading easyocr Reader for {len(todo)} pages...", flush=True)
    t0 = time.time()
    reader = easyocr.Reader(["ru", "en"], gpu=False, verbose=False)
    print(f"Reader ready in {time.time() - t0:.1f}s", flush=True)

    done: list[int] = []
    doc = fitz.open(str(PDF_PATH))
    try:
        for page_1based in todo:
            idx = page_1based - 1
            if idx < 0 or idx >= doc.page_count:
                print(f"OUT_OF_RANGE {page_1based}", flush=True)
                continue
            t1 = time.time()
            page = doc.load_page(idx)
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale))
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            texts = reader.readtext(np.array(img), detail=0, paragraph=True)
            result = "\n".join(t.strip() for t in texts if str(t).strip()).strip()
            answers_ocr_path(page_1based).write_text(
                result + ("\n" if result else ""),
                encoding="utf-8",
            )
            done.append(page_1based)
            print(
                f"OCR {page_1based}/{doc.page_count} chars={len(result)} "
                f"sec={time.time() - t1:.1f}",
                flush=True,
            )
    finally:
        doc.close()
    return done


def discover_variant_starts(
    *,
    first: int = SOLUTIONS_PAGE_FIRST,
    last: int = SOLUTIONS_PAGE_LAST,
) -> dict[int, int]:
    """Сканирует OCR и находит первую страницу каждого «Вариант N»."""
    starts: dict[int, int] = {}
    for page in range(first, last + 1):
        text = ocr_page(page)
        if not text:
            continue
        for match in _VARIANT_HEADER_RE.finditer(text):
            try:
                num = int(match.group("num"))
            except ValueError:
                continue
            if not 1 <= num <= 30:
                continue
            # Ложный «Вариант 21» (= задание №21) до реального v20/v21.
            if num >= 21:
                prev = starts.get(num - 1) or starts.get(20)
                if prev is None or page < prev:
                    continue
            if num not in starts:
                starts[num] = page
    # seed для дыр (если OCR ещё не готов)
    for num, page in VARIANT_SOLUTION_STARTS_SEED.items():
        starts.setdefault(num, page)
    # Жёсткие якоря хвоста (OCR часто сливает «Вариант N Возможное»).
    hard = {
        16: 280,
        17: 283,
        18: 287,
        19: 290,
        20: 293,
        21: 296,
        22: 299,
        23: 302,
        24: 305,
        25: 308,
        26: 311,
        27: 314,
        28: 317,
        29: 320,
        30: 323,
    }
    starts.update(hard)
    return dict(sorted(starts.items()))


def build_variant_solution_pages(
    starts: dict[int, int] | None = None,
) -> dict[int, tuple[int, int]]:
    starts = starts or discover_variant_starts()
    ordered = sorted(starts.items())
    result: dict[int, tuple[int, int]] = {}
    for index, (variant, start) in enumerate(ordered):
        if index + 1 < len(ordered):
            end = max(start, ordered[index + 1][1] - 1)
        else:
            end = SOLUTIONS_PAGE_LAST
        result[variant] = (start, end)
    return result


def load_or_build_page_map(*, regenerate: bool = False) -> dict[int, tuple[int, int]]:
    if PAGE_MAP_CACHE.exists() and not regenerate:
        raw = json.loads(PAGE_MAP_CACHE.read_text(encoding="utf-8"))
        return {int(k): (int(v[0]), int(v[1])) for k, v in raw.items()}
    page_map = build_variant_solution_pages()
    PAGE_MAP_CACHE.parent.mkdir(parents=True, exist_ok=True)
    PAGE_MAP_CACHE.write_text(
        json.dumps(
            {str(k): [a, b] for k, (a, b) in page_map.items()},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return page_map


def _slice_variant_solution_blob(full_text: str, variant_number: int) -> str:
    text = full_text or ""
    matches = list(VARIANT_IN_SOLUTIONS.finditer(text))
    if not matches:
        return text

    start: int | None = None
    end = len(text)
    for index, match in enumerate(matches):
        try:
            found = int(match.group(1))
        except ValueError:
            continue
        if found != variant_number:
            continue
        start = match.end()
        for later in matches[index + 1 :]:
            try:
                later_v = int(later.group(1))
            except ValueError:
                continue
            if later_v != variant_number and 1 <= later_v <= 30:
                end = later.start()
                break
        break

    if start is None:
        start = 0
        for match in matches:
            try:
                found = int(match.group(1))
            except ValueError:
                continue
            if found < variant_number:
                start = match.end()
            elif found > variant_number:
                end = match.start()
                break
    return text[start:end]


def read_variant_solutions_blob(
    variant_number: int,
    *,
    page_map: dict[int, tuple[int, int]] | None = None,
) -> str:
    page_map = page_map or load_or_build_page_map()
    if variant_number not in page_map:
        return ""
    start, end = page_map[variant_number]
    prev = page_map.get(variant_number - 1)
    nxt = page_map.get(variant_number + 1)
    if prev is not None:
        read_start = max(SOLUTIONS_PAGE_FIRST, prev[1] - 1)
    else:
        read_start = max(SOLUTIONS_PAGE_FIRST, start - 2)
    if nxt is not None:
        read_end = max(end, nxt[0] + 1)
    else:
        read_end = min(SOLUTIONS_PAGE_LAST, end + 1)

    raw = read_solution_pages(read_start, read_end)
    blob = _slice_variant_solution_blob(raw, variant_number)
    if len(blob.strip()) < 200:
        blob = read_solution_pages(start, end)
    return blob


def extract_official_solutions_for_variant(
    variant_number: int,
    *,
    page_map: dict[int, tuple[int, int]] | None = None,
) -> dict[int, str]:
    blob = read_variant_solutions_blob(variant_number, page_map=page_map)
    if not blob.strip():
        return {}
    mapping = parse_official_solutions_from_blob(blob, variant_number=variant_number)
    # Переписать шапку года 2025 → 2026 (parse_* зашит под 2025).
    result: dict[int, str] = {}
    for task_number, text in mapping.items():
        text = text.replace(
            f"Демидова 2025, вариант {variant_number}",
            f"Демидова 2026, вариант {variant_number}",
        )
        result[task_number] = text
    if len(result) != PART2_OFFICIAL_TASK_COUNT:
        print(
            f"  WARN v{variant_number}: нарезано {len(result)}/"
            f"{PART2_OFFICIAL_TASK_COUNT} решений",
            flush=True,
        )
    return result


def clean_extracted_answer(raw: str) -> str:
    """Убирает водяные знаки/мусор OCR из строки «Ответ: …»."""
    if not raw:
        return ""
    text = normalize_spaces(raw)
    text = re.split(
        r"(?i)(?:2026|критер|возможн|балл|издатель|копир|капит|вариант\s+\d|"
        r"sbor|ооо|национал|образован|распростран)",
        text,
        maxsplit=1,
    )[0]
    text = text.replace("Кг", "кг").replace("м/c", "м/с").replace("м2", "м²")
    text = text.replace("мм2", "мм²").replace("~", " ").replace("≈", " ")
    # R1=10 Ом, R2=20 Ом → 10;20 Ом
    match = re.search(
        r"(?i)R\s*_?\s*1[^0-9\-]*?(\d+(?:[.,]\d+)?)\s*Ом"
        r".*?R\s*_?\s*2[^0-9\-]*?(\d+(?:[.,]\d+)?)\s*Ом",
        text,
    )
    if match:
        return f"{match.group(1)};{match.group(2)} Ом"
    text = re.sub(r"^(?:[A-Za-zА-Яа-яёµμ0-9]+(?:[₁₂₃₄])?\s*[=≈:]+\s*)+", "", text)
    text = re.sub(r"^[|«\"'\s]+", "", text)
    text = text.strip(" .;,:")
    # Обрезать хвост после первой правдоподобной единицы.
    unit_cut = re.search(
        r"(?i)^(.+?(?:м/с²|м/с2|м/с|см|мм²|мм|км|кг|г|мг|кДж|дж|н|тл|а|ом|па|кпа|"
        r"мпа|%|кл|с|мин|л|дптр|мкф|мГн|°|рад/с|в)\b)",
        text,
    )
    if unit_cut and len(text) > len(unit_cut.group(1)) + 8:
        text = unit_cut.group(1)
    return normalize_spaces(text)


def extract_numeric_answers_for_variant(
    variant_number: int,
    *,
    page_map: dict[int, tuple[int, int]] | None = None,
) -> dict[int, str]:
    solutions = extract_official_solutions_for_variant(
        variant_number, page_map=page_map
    )
    mapping: dict[int, str] = {}
    for task_number in PART2_OFFICIAL_TASK_NUMBERS:
        body = solutions.get(task_number) or ""
        found = [clean_extracted_answer(a) for a in answers_from_text(body)]
        found = [a for a in found if a]
        if found:
            mapping[task_number] = found[-1]
        else:
            raw_hits = []
            for match in ANSWER_LINE.finditer(body):
                ans = clean_extracted_answer(normalize_answer(match.group(1)))
                if ans and not GARBAGE_ANSWER.search(ans):
                    raw_hits.append(ans)
            if raw_hits:
                mapping[task_number] = raw_hits[-1]
    return mapping


def extract_all_official_solutions(
    *,
    variants: range | list[int] | None = None,
    page_map: dict[int, tuple[int, int]] | None = None,
) -> dict[str, dict[str, str]]:
    page_map = page_map or load_or_build_page_map()
    variant_list = list(variants) if variants is not None else list(range(1, 31))
    result: dict[str, dict[str, str]] = {}
    for variant in variant_list:
        solutions = extract_official_solutions_for_variant(
            int(variant), page_map=page_map
        )
        if solutions:
            result[str(variant)] = {
                str(task_number): text
                for task_number, text in sorted(solutions.items())
            }
    return result


def extract_all_solution_answers(
    *,
    variants: range | list[int] | None = None,
    page_map: dict[int, tuple[int, int]] | None = None,
) -> dict[str, dict[str, str]]:
    page_map = page_map or load_or_build_page_map()
    variant_list = list(variants) if variants is not None else list(range(1, 31))
    result: dict[str, dict[str, str]] = {}
    for variant in variant_list:
        answers = extract_numeric_answers_for_variant(int(variant), page_map=page_map)
        print(
            f"v{variant}: answers {len(answers)}/6 → "
            + ", ".join(f"{k}={v!r}" for k, v in sorted(answers.items())),
            flush=True,
        )
        if answers:
            result[str(variant)] = {str(k): v for k, v in sorted(answers.items())}
    return result


def write_json(path: Path, payload: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def load_key_answers() -> dict[int, dict[int, str]]:
    raw = json.loads(KEYS_PATH.read_text(encoding="utf-8"))
    return {
        int(v): {int(t): str(a) for t, a in tasks.items()}
        for v, tasks in raw.items()
        if isinstance(tasks, dict)
    }


def load_json_book_answers(variant: int) -> dict[int, str]:
    path = BOOKS_DIR / f"demidova_2026_v{variant}.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    for block in data.get("variants", []):
        if int(block.get("variant_number", 0)) != variant:
            continue
        out: dict[int, str] = {}
        for task in block.get("tasks", []):
            num = int(task.get("task_number", 0))
            if num in PART2_OFFICIAL_TASK_NUMBERS:
                ans = str(task.get("answer") or "").strip()
                if ans:
                    out[num] = ans
        return out
    return {}


def compare_solution_answers_to_keys(
    *,
    variants: list[int] | None = None,
    page_map: dict[int, tuple[int, int]] | None = None,
    also_compare_json: bool = True,
) -> dict:
    """Сравнивает ответы, извлечённые из OCR-решений, с эталонным ключом.

    Возвращает структуру отчёта + список mismatch'ей.
    """
    from check_answers import answers_equal

    page_map = page_map or load_or_build_page_map()
    keys = load_key_answers()
    variant_list = variants or list(range(1, 31))

    mismatches: list[dict] = []
    coverage: dict[str, dict] = {}
    ocr_answers_all: dict[str, dict[str, str]] = {}

    for variant in variant_list:
        ocr_answers = extract_numeric_answers_for_variant(variant, page_map=page_map)
        ocr_answers_all[str(variant)] = {
            str(k): v for k, v in sorted(ocr_answers.items())
        }
        key_answers = keys.get(variant, {})
        json_answers = load_json_book_answers(variant) if also_compare_json else {}

        missing_ocr = [n for n in PART2_OFFICIAL_TASK_NUMBERS if n not in ocr_answers]
        missing_key = [n for n in PART2_OFFICIAL_TASK_NUMBERS if n not in key_answers]
        coverage[str(variant)] = {
            "ocr_count": len(ocr_answers),
            "key_count": len(key_answers),
            "missing_ocr": missing_ocr,
            "missing_key": missing_key,
            "pages": list(page_map.get(variant, (None, None))),
        }

        for task_number in PART2_OFFICIAL_TASK_NUMBERS:
            ocr_ans = ocr_answers.get(task_number)
            key_ans = key_answers.get(task_number)
            json_ans = json_answers.get(task_number)

            if ocr_ans is None and key_ans is None:
                continue

            if ocr_ans is None:
                mismatches.append(
                    {
                        "variant": variant,
                        "task": task_number,
                        "kind": "ocr_missing",
                        "ocr_answer": None,
                        "key_answer": key_ans,
                        "json_answer": json_ans,
                    }
                )
                continue

            if key_ans is None:
                mismatches.append(
                    {
                        "variant": variant,
                        "task": task_number,
                        "kind": "key_missing",
                        "ocr_answer": ocr_ans,
                        "key_answer": None,
                        "json_answer": json_ans,
                    }
                )
                continue

            if answers_equal(ocr_ans, key_ans, task_number):
                continue

            mismatches.append(
                {
                    "variant": variant,
                    "task": task_number,
                    "kind": "mismatch",
                    "ocr_answer": ocr_ans,
                    "key_answer": key_ans,
                    "json_answer": json_ans,
                    "json_matches_key": bool(
                        json_ans and answers_equal(json_ans, key_ans, task_number)
                    ),
                    "json_matches_ocr": bool(
                        json_ans and answers_equal(json_ans, ocr_ans, task_number)
                    ),
                }
            )

    write_json(OCR_ANSWERS_CACHE, ocr_answers_all)
    return {
        "variants": variant_list,
        "coverage": coverage,
        "mismatches": mismatches,
        "ocr_answers": ocr_answers_all,
        "keys_path": str(KEYS_PATH.relative_to(ROOT)),
        "ocr_answers_path": str(OCR_ANSWERS_CACHE.relative_to(ROOT)),
    }


def format_compare_report(payload: dict) -> str:
    lines: list[str] = [
        "СВЕРКА ОТВЕТОВ ИЗ ОФИЦ. РЕШЕНИЙ — ДЕМИДОВА 2026 (часть 2, №21–26)",
        "=" * 78,
        "",
        f"Эталонный ключ: {payload['keys_path']}",
        f"Ответы из OCR решений: {payload['ocr_answers_path']}",
        f"Варианты: {payload['variants'][0]}–{payload['variants'][-1]}",
        "",
        "Покрытие по вариантам:",
    ]
    for variant in payload["variants"]:
        cov = payload["coverage"].get(str(variant), {})
        pages = cov.get("pages") or [None, None]
        missing_ocr = cov.get("missing_ocr") or []
        missing_key = cov.get("missing_key") or []
        extra = ""
        if missing_ocr:
            extra += f", нет OCR-ответа: {missing_ocr}"
        if missing_key:
            extra += f", нет ключа: {missing_key}"
        lines.append(
            f"  v{variant}: OCR {cov.get('ocr_count', 0)}/6, "
            f"ключ {cov.get('key_count', 0)}/6, "
            f"стр. {pages[0]}–{pages[1]}{extra}"
        )

    mismatches = payload.get("mismatches") or []
    lines.extend(["", f"Расхождений/пропусков: {len(mismatches)}", ""])

    if not mismatches:
        lines.append("Все извлечённые из решений ответы совпали с ключом.")
        return "\n".join(lines).rstrip() + "\n"

    lines.append(
        f"| {'вар':>3} | {'№':>2} | {'тип':^12} | "
        f"{'OCR из решения':^28} | {'ключ':^28} | JSON |"
    )
    lines.append("|" + "-" * 100 + "|")
    for row in mismatches:
        lines.append(
            f"| {row['variant']:>3} | {row['task']:>2} | {row['kind']:^12} | "
            f"{str(row.get('ocr_answer'))[:28]:^28} | "
            f"{str(row.get('key_answer'))[:28]:^28} | "
            f"{str(row.get('json_answer') or '—')[:40]} |"
        )

    lines.extend(["", "Подробности:", ""])
    for row in mismatches:
        lines.append(
            f"v{row['variant']} t{row['task']} [{row['kind']}]\n"
            f"  OCR : {row.get('ocr_answer')!r}\n"
            f"  ключ: {row.get('key_answer')!r}\n"
            f"  JSON: {row.get('json_answer')!r}"
        )
        if row.get("kind") == "mismatch":
            lines.append(
                f"  json↔ключ={row.get('json_matches_key')}, "
                f"json↔ocr={row.get('json_matches_ocr')}"
            )
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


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
            values.extend(range(int(left), int(right) + 1))
        else:
            values.append(int(part))
    return sorted(set(values))


def _parse_pages(raw: str | None) -> list[int]:
    if not raw:
        return list(range(SOLUTIONS_PAGE_FIRST, SOLUTIONS_PAGE_LAST + 1))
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Парсер официальных решений Demidova 2026 (часть 2)"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ocr = sub.add_parser("ocr", help="OCR страниц решений PDF")
    p_ocr.add_argument("--pages", default="284-326")
    p_ocr.add_argument("--force", action="store_true")

    p_disc = sub.add_parser("discover", help="Найти стартовые страницы вариантов")
    p_disc.add_argument("--regenerate", action="store_true")

    p_ext = sub.add_parser("extract", help="[LEGACY] Извлечь решения + ответы")
    p_ext.add_argument("--variants", default="1-30")
    p_ext.add_argument("--regenerate-map", action="store_true")
    p_ext.add_argument(
        "--i-know-legacy",
        action="store_true",
        help="Разрешить устаревший OCR-extract (не писать в БД)",
    )

    p_cmp = sub.add_parser(
        "compare",
        help="[LEGACY] Сверить ответы из OCR-решений с ключом",
    )
    p_cmp.add_argument("--variants", default="1-30")
    p_cmp.add_argument("--regenerate-map", action="store_true")
    p_cmp.add_argument("--report", type=Path, default=COMPARE_REPORT_PATH)
    p_cmp.add_argument(
        "--i-know-legacy",
        action="store_true",
        help="Разрешить устаревший OCR-compare",
    )

    args = parser.parse_args(argv)

    if args.cmd == "ocr":
        pages = _parse_pages(args.pages)
        # сначала перенос general→answers для ранних страниц
        for page in range(SOLUTIONS_PAGE_FIRST, 241):
            ensure_answers_ocr_from_general(page)
        done = ocr_pdf_pages(pages, force=args.force)
        print(f"OCR done: {done}", flush=True)
        return 0

    if args.cmd == "discover":
        for page in range(SOLUTIONS_PAGE_FIRST, 241):
            ensure_answers_ocr_from_general(page)
        starts = discover_variant_starts()
        page_map = build_variant_solution_pages(starts)
        write_json(
            PAGE_MAP_CACHE,
            {str(k): [a, b] for k, (a, b) in page_map.items()},
        )
        print("Variant solution pages:")
        for v, (a, b) in page_map.items():
            print(f"  v{v}: {a}-{b}")
        print(f"Saved {PAGE_MAP_CACHE}")
        missing = [v for v in range(1, 31) if v not in page_map]
        if missing:
            print(f"WARNING: нет стартовых страниц для {missing}")
        return 0

    if args.cmd in {"extract", "compare"} and not getattr(args, "i_know_legacy", False):
        print(
            "ОТМЕНЕНО: автоматический текстовый парсинг решений из PDF даёт "
            "слишком много ложных срабатываний.\n"
            "Записывайте разборы вручную:\n"
            "  python scripts/set_book_solution.py "
            "--variant N --task M --answer '…' --solution-file sol.md\n"
            "или POST /api/admin/book-tasks/manual-solution\n\n"
            "Для редкой диагностики добавьте флаг --i-know-legacy "
            "(результаты всё равно не пишутся в БД).",
            file=sys.stderr,
        )
        return 2

    if args.cmd == "extract":
        variants = _parse_variants(args.variants) or list(range(1, 31))
        page_map = load_or_build_page_map(regenerate=args.regenerate_map)
        solutions = extract_all_official_solutions(variants=variants, page_map=page_map)
        write_json(OFFICIAL_SOLUTIONS_CACHE, solutions)
        answers = extract_all_solution_answers(variants=variants, page_map=page_map)
        write_json(OCR_ANSWERS_CACHE, answers)
        print(f"solutions → {OFFICIAL_SOLUTIONS_CACHE}")
        print(f"answers   → {OCR_ANSWERS_CACHE}")
        return 0

    if args.cmd == "compare":
        variants = _parse_variants(args.variants) or list(range(1, 31))
        page_map = load_or_build_page_map(regenerate=args.regenerate_map)
        # сохранить и тексты решений
        solutions = extract_all_official_solutions(variants=variants, page_map=page_map)
        write_json(OFFICIAL_SOLUTIONS_CACHE, solutions)
        payload = compare_solution_answers_to_keys(
            variants=variants, page_map=page_map
        )
        report = format_compare_report(payload)
        report_path = Path(args.report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report, encoding="utf-8")
        print(report)
        print(f"\nОтчёт сохранён: {report_path}", flush=True)
        return 0 if not payload["mismatches"] else 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
