#!/usr/bin/env python3
"""Фильтрация ложных расхождений в ai_answer_mismatches.json.

После массовой валидации ИИ часть «расхождений» — только формат
(запятая/точка, единицы измерения, развёрнутая фраза). Скрипт повторно
сопоставляет ответы с умной нормализацией и делит записи на:

  • false_positives — технические форматы, которые удалось сопоставить;
  • real_errors     — ИИ действительно дал другой ответ.

Примеры:
  python scripts/filter_ai_answer_mismatches.py
  python scripts/filter_ai_answer_mismatches.py \\
    --input data/books/ai_answer_mismatches.json \\
    --output data/books/ai_answer_real_errors.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from database import answers_match, format_fipi_answer  # noqa: E402
from services.llm import extract_final_answer  # noqa: E402

DEFAULT_INPUT = ROOT / "data" / "books" / "ai_answer_mismatches.json"
DEFAULT_OUTPUT = ROOT / "data" / "books" / "ai_answer_real_errors.json"
DEFAULT_FALSE = ROOT / "data" / "books" / "ai_answer_false_positives.json"

_UNITS_RE = re.compile(
    r"(?:"
    r"м/с\^?2|м/с²|м/с2|м/с|см\^?2|см²|см2|см|мм|км|км/ч|"
    r"кг|г|мг|"
    r"дж|кдж|мдж|"
    r"н·м|н\*м|нм|н|кн|"
    r"па|кпа|мпа|"
    r"вт|квт|"
    r"а|ма|мка|"
    r"кл|мккл|"
    r"с|мс|мкс|мин|ч|"
    r"л|мл|"
    r"м\^?3|м³|м3|"
    r"ом|ком|мом|"
    r"тл|мтл|"
    r"к|°c|°с|град\.?|"
    r"%|проц\.?"
    r")\b",
    re.IGNORECASE,
)

_NOISE_PREFIX_RE = re.compile(
    r"^(?:"
    r"итоговый\s+ответ|ответ|таким\s+образом|следовательно|"
    r"получаем|получим|равно|равен|равна|равны|отсюда|"
    r"значит|итог|final\s+answer"
    r")\s*[:.\-–—]?\s*",
    re.IGNORECASE,
)

_NUMBER_TOKEN_RE = re.compile(r"[+-]?(?:\d+(?:[.,]\d+)?|\d+[.,]\d+)")
_FRACTION_RE = re.compile(r"(-?\d+)\s*/\s*(-?\d+)")
_LATEX_STRUCTURE_RE = re.compile(
    r"\\(?:frac|dfrac|sqrt|log|infty|cup|cap|left|right|cdot)|"
    r"[_^]|\\{|\\}",
    re.IGNORECASE,
)
_MULTI_ILI_RE = re.compile(r"\s+или\s+", re.IGNORECASE)


def _load_mismatches(path: Path) -> tuple[dict, list[dict]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        return {"meta": {}, "stats": {}}, payload
    return payload, list(payload.get("mismatches") or [])


def strip_units(text: str) -> str:
    value = str(text or "")
    value = re.sub(r"\$([^$]*)\$", r"\1", value)
    value = value.replace("{,}", ",")
    value = _UNITS_RE.sub(" ", value)
    value = re.sub(r"\s+", " ", value).strip(" .,;:")
    return value


def _parse_float(value: str) -> float | None:
    compact = strip_units(value).replace(" ", "").replace(",", ".").lstrip("+")
    if not re.fullmatch(r"-?\d+(?:\.\d+)?(?:e[+-]?\d+)?", compact, flags=re.I):
        return None
    try:
        return float(compact)
    except ValueError:
        return None


def _has_latex_structure(value: str) -> bool:
    return bool(_LATEX_STRUCTURE_RE.search(value or ""))


def _is_clean_number(value: str) -> bool:
    return _parse_float(value) is not None


def _ili_parts(value: str) -> list[str] | None:
    parts = [p.strip() for p in _MULTI_ILI_RE.split(str(value or "").strip()) if p.strip()]
    return parts if len(parts) >= 2 else None


def extract_candidate_answers(raw: str | None) -> list[str]:
    """Кандидаты ответа ИИ: от более надёжных к более слабым."""
    if raw is None:
        return []
    text = str(raw).strip()
    if not text:
        return []

    candidates: list[str] = []

    def add(value: str | None, *, allow_latex_digit_strip: bool = False) -> None:
        value = (value or "").strip().strip(" .,;:")
        if not value or value in candidates:
            return
        # Не принимать «5» из «$2\sqrt{5}$» / формул — это не финальный ответ.
        if (
            not allow_latex_digit_strip
            and _is_clean_number(value)
            and _has_latex_structure(text)
            and not _is_clean_number(strip_units(text))
        ):
            return
        candidates.append(value)

    compact_full = strip_units(text).replace(" ", "")
    short = len(compact_full) <= 48 and not _has_latex_structure(text)

    if short or _is_clean_number(strip_units(text)):
        add(text)
        add(strip_units(text))

    # Короткий ответ с LaTeX-числом вида $0{,}8$ / $0,8$ м
    latex_number = re.fullmatch(
        r"\$?\s*[+-]?\d+(?:[{,][,.]?\d+)?\s*\$?",
        strip_units(text).replace(" ", ""),
    )
    if latex_number or (
        short is False
        and re.search(r"\$\s*[+-]?\d+\{,\}\d+\s*\$", text)
        and len(compact_full) <= 80
    ):
        add(strip_units(text))

    parsed = extract_final_answer(text)
    if parsed and not (
        _has_latex_structure(parsed)
        and _is_clean_number(strip_units(parsed))
        and _has_latex_structure(text)
        and not re.search(
            r"(?:итоговый\s+ответ|ответ)\s*[:\-–—]?",
            text,
            flags=re.I,
        )
    ):
        add(parsed, allow_latex_digit_strip=True)
        add(strip_units(parsed), allow_latex_digit_strip=True)

    cleaned = text
    for _ in range(3):
        nxt = _NOISE_PREFIX_RE.sub("", cleaned).strip(" .,;:")
        if nxt == cleaned:
            break
        cleaned = nxt
    if len(strip_units(cleaned).replace(" ", "")) <= 48 and not _has_latex_structure(
        cleaned
    ):
        add(cleaned)
        add(strip_units(cleaned))

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if lines and len(strip_units(lines[-1]).replace(" ", "")) <= 48:
        last = lines[-1]
        if not _has_latex_structure(last) or _is_clean_number(strip_units(last)):
            add(last)
            add(strip_units(last))

    for pattern in (
        r"(?:итоговый\s+ответ|ответ)\s*[:\-–—]?\s*([^\n]+)",
        r"(?:равно|равен|равна|получаем|получим)"
        r"\s*[:\-–—=]?\s*([+\-]?\d+(?:[.,]\d+)?(?:\s*;\s*[+\-]?\d+(?:[.,]\d+)?)*)"
        r"(?:\s|$|[^\d./])",
        # «$h = 0{,}8$ м» / «h = 0,8»
        r"=\s*\$?\s*([+\-]?\d+(?:\{,\}\d+|[.,]\d+)?)\s*\$?",
    ):
        for match in re.finditer(pattern, text, flags=re.IGNORECASE):
            chunk = match.group(1).strip()
            chunk = chunk.replace("{,}", ",")
            chunk = re.split(r"\s+—|\s+-\s+|,\s+но\b", chunk, maxsplit=1)[0].strip()
            chunk = re.sub(r"^\$+|\$+$", "", chunk).strip()
            if _is_clean_number(chunk) or len(strip_units(chunk).replace(" ", "")) <= 64:
                add(chunk, allow_latex_digit_strip=True)
                add(strip_units(chunk), allow_latex_digit_strip=True)

    # Числа только из коротких «чистых» ответов (не из формул).
    if short:
        numbers = _NUMBER_TOKEN_RE.findall(compact_full)
        if numbers:
            add(numbers[-1])
            if len(numbers) == 1:
                add(numbers[0])
        for match in _FRACTION_RE.finditer(compact_full):
            num, den = int(match.group(1)), int(match.group(2))
            if den != 0:
                add(str(num / den))
                add(f"{num / den:.10f}".rstrip("0").rstrip("."))

    for item in list(candidates):
        if len(item) > 48 or _has_latex_structure(item):
            continue
        formatted = format_fipi_answer(item)
        # format_fipi иногда сжимает «a√b» к цифре — отбрасываем такие скачки.
        if (
            formatted
            and _is_clean_number(formatted)
            and not _is_clean_number(item)
            and not _ili_parts(item)
        ):
            continue
        add(formatted, allow_latex_digit_strip=True)
        if formatted:
            add(strip_units(formatted), allow_latex_digit_strip=True)

    return candidates


def floats_close(
    left: float,
    right: float,
    *,
    abs_tol: float,
    rel_tol: float,
) -> bool:
    diff = abs(left - right)
    if diff <= abs_tol:
        return True
    scale = max(abs(left), abs(right), 1e-12)
    return diff / scale <= rel_tol


def _reconstruct_measurement_from_ili(value: str) -> str | None:
    """«2 или 70 или 1» (артефакт format_fipi) → «2,70,1»."""
    parts = [p.strip() for p in re.split(r"\s+или\s+", value.strip(), flags=re.I)]
    if not (3 <= len(parts) <= 4):
        return None
    if not all(re.fullmatch(r"\d+", p) for p in parts):
        return None
    return ",".join(parts)


def _measurement_equivalent(ai: str, ref: str) -> bool:
    """Ключи задания 19: 100,70,1 ↔ 100.7 / 0.1 ↔ «100 или 70 или 1»."""

    def parts(value: str) -> list[float] | None:
        reconstructed = _reconstruct_measurement_from_ili(value)
        if reconstructed:
            value = reconstructed
        text = strip_units(value).replace(" ", "").replace(";", ",")
        chunks = [c for c in text.split(",") if c]
        if len(chunks) < 2:
            return None
        if (
            3 <= len(chunks) <= 4
            and all(re.fullmatch(r"\d+", c) for c in chunks)
            and len(chunks[0]) <= 4
            and len(chunks[-1]) <= 2
            and all(len(c) <= 3 for c in chunks[1:-1])
        ):
            try:
                reading = float(".".join(chunks[:-1]))
            except ValueError:
                return None
            err_raw = chunks[-1]
            err = float(err_raw) if len(err_raw) > 1 else float(f"0.{err_raw}")
            return [reading, err]
        parsed: list[float] = []
        # Два куска через запятую — почти всегда десятичная дробь (0,2),
        # а не пара «показание;погрешность». Пары разделяем только «;».
        if len(chunks) == 2 and ";" not in strip_units(value):
            return None
        for chunk in chunks:
            num = _parse_float(chunk)
            if num is None:
                return None
            parsed.append(num)
        return parsed

    left = parts(ai)
    right = parts(ref)
    if not left or not right or len(left) != len(right):
        return False
    return all(
        floats_close(a, b, abs_tol=1e-6, rel_tol=1e-6) for a, b in zip(left, right)
    )


def _normalize_latexish(value: str) -> str:
    text = strip_units(value)
    text = re.sub(r"^б\)\s*", "", text, flags=re.I)
    text = text.replace(" ", "").replace(",", ".")
    text = text.replace("\\,", "")
    return text


def _latex_equivalent(ai: str, ref: str) -> bool:
    """Сопоставление LaTeX-ответов без digit-stripping из answers_match."""
    if not (_has_latex_structure(ai) or _has_latex_structure(ref)):
        return False
    left = _normalize_latexish(ai)
    right = _normalize_latexish(ref)
    if not left or not right:
        return False
    # Только короткие выражения — иначе «…\\sqrt{77}…» ловит эталон.
    if len(left) > 96 or len(right) > 96:
        return False
    return left == right


def _full_ili_match(
    ai: str,
    ref: str,
    *,
    allow_single_variant: bool,
) -> bool:
    """Для «A или B» сравниваем целиком / попарно, без частичного hit одного варианта."""
    ref_parts = _ili_parts(ref)
    ai_parts = _ili_parts(ai)
    if not ref_parts:
        return False
    if ai_parts and len(ai_parts) == len(ref_parts):
        return all(answers_match(a, r) for a, r in zip(ai_parts, ref_parts))
    # ИИ дал один короткий ответ — допустим любой эталонный вариант.
    if allow_single_variant and ai_parts is None and _is_clean_number(ai):
        return answers_match(ai, ref)
    return False


def answers_equivalent(
    ai_raw: str | None,
    reference: str | None,
    *,
    abs_tol: float,
    rel_tol: float,
) -> tuple[bool, str | None, str]:
    """(matched, best_ai_candidate, reason)."""
    ref = (reference or "").strip()
    if not ref:
        return False, None, "empty_reference"
    if ai_raw is None or not str(ai_raw).strip():
        return False, None, "empty_ai_answer"

    ai_text = str(ai_raw).strip()
    candidates = extract_candidate_answers(ai_text)
    best_candidate = candidates[0] if candidates else ai_text
    ref_is_multi_ili = bool(_ili_parts(ref)) and not _reconstruct_measurement_from_ili(
        ref
    )
    allow_single_variant = not bool(_ili_parts(ai_text))
    ref_has_latex = _has_latex_structure(ref)

    # Артефакт format_fipi «A или B или C» — только как ключ измерения.
    if _reconstruct_measurement_from_ili(ref):
        if _measurement_equivalent(ai_text, ref):
            return True, ai_text, "measurement_key"
        for candidate in candidates:
            if _measurement_equivalent(candidate, ref):
                return True, candidate, "measurement_key"
        return False, best_candidate, "real_mismatch"

    ai_compact = strip_units(ai_text).replace(" ", "")
    if _latex_equivalent(ai_text, ref):
        return True, ai_text, "answers_match_normalized"

    raw_ok = (not ref_has_latex) and answers_match(ai_text, ref)
    if raw_ok:
        if ref_is_multi_ili and _ili_parts(ai_text):
            if _full_ili_match(ai_text, ref, allow_single_variant=True):
                return True, ai_text, "answers_match_raw"
        elif len(ai_compact) > 48 and _parse_float(ref) is not None:
            parsed = extract_final_answer(ai_text)
            if parsed and answers_match(parsed, ref):
                return True, parsed, "answers_match_raw"
        else:
            return True, ai_text, "answers_match_raw"

    ref_float = _parse_float(ref)

    for candidate in candidates:
        if ref_is_multi_ili:
            if _full_ili_match(
                candidate,
                ref,
                allow_single_variant=allow_single_variant,
            ):
                return True, candidate, "answers_match_normalized"
            left = strip_units(candidate).replace(" ", "").replace(",", ".")
            right = strip_units(ref).replace(" ", "").replace(",", ".")
            if left and left == right:
                return True, candidate, "comma_dot"
            continue

        if ref_has_latex:
            if _latex_equivalent(candidate, ref):
                return True, candidate, "answers_match_normalized"
            continue

        if answers_match(candidate, ref):
            if len(ai_compact) > 48 and len(strip_units(candidate).replace(" ", "")) <= 2:
                parsed = extract_final_answer(ai_text)
                if not parsed or strip_units(parsed).replace(" ", "") != strip_units(
                    candidate
                ).replace(" ", ""):
                    continue
            if _has_latex_structure(ai_text) and _is_clean_number(candidate):
                if not (
                    _is_clean_number(strip_units(ai_text))
                    or extract_final_answer(ai_text)
                ):
                    continue
            return True, candidate, "answers_match_normalized"

        left = strip_units(candidate).replace(" ", "").replace(",", ".")
        right = strip_units(ref).replace(" ", "").replace(",", ".")
        if left and left == right:
            return True, candidate, "comma_dot"

        cand_float = _parse_float(candidate)
        if ref_float is not None and cand_float is not None:
            if _has_latex_structure(ai_text) and not _is_clean_number(
                strip_units(ai_text)
            ):
                parsed = extract_final_answer(ai_text)
                if not parsed or _parse_float(parsed) != cand_float:
                    continue
            if floats_close(cand_float, ref_float, abs_tol=abs_tol, rel_tol=rel_tol):
                return True, candidate, "float_tolerance"

        if _measurement_equivalent(candidate, ref):
            return True, candidate, "measurement_key"

    return False, best_candidate, "real_mismatch"



def classify_mismatches(
    mismatches: list[dict],
    *,
    abs_tol: float,
    rel_tol: float,
) -> tuple[list[dict], list[dict], Counter]:
    false_positives: list[dict] = []
    real_errors: list[dict] = []
    reasons: Counter = Counter()

    for row in mismatches:
        matched, candidate, reason = answers_equivalent(
            row.get("ai_answer"),
            row.get("reference_answer"),
            abs_tol=abs_tol,
            rel_tol=rel_tol,
        )
        reasons[reason] += 1
        enriched = dict(row)
        enriched["filter_reason"] = reason
        enriched["normalized_ai_answer"] = candidate
        if matched:
            enriched["match"] = True
            false_positives.append(enriched)
        else:
            enriched["match"] = False
            real_errors.append(enriched)

    return false_positives, real_errors, reasons


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Фильтрация ложных расхождений ИИ vs эталон",
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--false-positives", type=Path, default=DEFAULT_FALSE)
    parser.add_argument("--abs-tol", type=float, default=0.01)
    parser.add_argument("--rel-tol", type=float, default=1e-4)
    parser.add_argument("--no-false-positives-file", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if not args.input.exists():
        print(f"Файл не найден: {args.input}", file=sys.stderr)
        return 2

    source, mismatches = _load_mismatches(args.input)
    total = len(mismatches)
    print(f"Записей в файле расхождений: {total}")

    false_positives, real_errors, reasons = classify_mismatches(
        mismatches,
        abs_tol=args.abs_tol,
        rel_tol=args.rel_tol,
    )

    now = datetime.now(timezone.utc).isoformat()
    real_payload = {
        "meta": {
            "generated_at": now,
            "source": str(args.input),
            "source_stats": source.get("stats"),
            "filter": {"abs_tol": args.abs_tol, "rel_tol": args.rel_tol},
        },
        "stats": {
            "input_mismatches": total,
            "false_positives": len(false_positives),
            "real_errors": len(real_errors),
            "filter_reasons": dict(reasons),
        },
        "mismatches": real_errors,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(real_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    if not args.no_false_positives_file:
        false_payload = {
            "meta": {"generated_at": now, "source": str(args.input)},
            "stats": {
                "count": len(false_positives),
                "filter_reasons": {
                    key: value
                    for key, value in reasons.items()
                    if key
                    not in {"real_mismatch", "empty_ai_answer", "empty_reference"}
                },
            },
            "false_positives": false_positives,
        }
        args.false_positives.parent.mkdir(parents=True, exist_ok=True)
        args.false_positives.write_text(
            json.dumps(false_payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    print()
    print("=== Фильтрация расхождений ===")
    print(f"Исходных расхождений:     {total}")
    print(f"Ложные срабатывания:      {len(false_positives)}")
    print(f"Реальные ошибки ИИ:       {len(real_errors)}")
    if total:
        print(f"Доля реальных после фильтра: {100.0 * len(real_errors) / total:.1f}%")
    print()
    print("Причины сопоставления / отказа:")
    for reason, count in reasons.most_common():
        print(f"  {reason:28s} {count}")
    print()
    print(f"Реальные ошибки → {args.output}")
    if not args.no_false_positives_file:
        print(f"Ложные срабатывания → {args.false_positives}")

    print()
    print("Примеры реальных ошибок (до 8):")
    for row in real_errors[:8]:
        print(
            f"  {row.get('author')} {row.get('year')} "
            f"v{row.get('variant')} t{row.get('task_number')}: "
            f"эталон={row.get('reference_answer')!r}  "
            f"ИИ={row.get('ai_answer')!r}"
        )

    if false_positives:
        print()
        print("Примеры ложных срабатываний (до 8):")
        for row in false_positives[:8]:
            print(
                f"  [{row.get('filter_reason')}] "
                f"эталон={row.get('reference_answer')!r}  "
                f"ИИ={row.get('ai_answer')!r}  "
                f"норм={row.get('normalized_ai_answer')!r}"
            )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
