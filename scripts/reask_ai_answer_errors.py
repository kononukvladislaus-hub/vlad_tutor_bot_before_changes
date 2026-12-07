#!/usr/bin/env python3
"""Повторный опрос ИИ по задачам из ai_answer_real_errors.json.

Для каждой «реальной» ошибки шлёт запрос к DeepSeek со строгим промптом
(только итоговый ответ, temperature=0), сравнивает с эталоном и делит на:

  • ai_answer_fixed.json        — ИИ сошёлся с эталоном;
  • ai_answer_still_wrong.json  — по-прежнему расхождение (для ручного разбора).

Эталонные ответы в book_tasks НЕ меняются: совпадение значит, что ИИ смог
решить задачу при жёстком формате, а не что ключ в БД был неверен.

Примеры:
  python scripts/reask_ai_answer_errors.py --limit 5
  python scripts/reask_ai_answer_errors.py --resume --sleep 0.4
  python scripts/reask_ai_answer_errors.py \\
    --input data/books/ai_answer_real_errors.json \\
    --fixed data/books/ai_answer_fixed.json \\
    --remaining data/books/ai_answer_still_wrong.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env")

from database import BookTask, Database, answers_match, format_fipi_answer  # noqa: E402
from services.llm import (  # noqa: E402
    DEEPSEEK_MODEL,
    LLMNotConfiguredError,
    LLMServiceError,
    call_with_retry,
    extract_final_answer,
    get_deepseek_client,
    html_to_plain_text,
)


DEFAULT_INPUT = ROOT / "data" / "books" / "ai_answer_real_errors.json"
DEFAULT_FIXED = ROOT / "data" / "books" / "ai_answer_fixed.json"
DEFAULT_REMAINING = ROOT / "data" / "books" / "ai_answer_still_wrong.json"
DEFAULT_CHECKPOINT = ROOT / "data" / "books" / ".ai_answer_reask_checkpoint.json"

STRICT_SYSTEM_PROMPT = """Ты — калькулятор для проверки ответов ЕГЭ (физика/математика).

Правила НЕПРЕЛОЖНЫ:
1. Реши задачу молча. В ответе выведи ИСКЛЮЧИТЕЛЬНО итоговое значение.
2. ЗАПРЕЩЕНО: пояснения, шаги решения, формулы, слова, буквенные переменные (m, v, h…),
   единицы измерения (м, кг, Дж, с и т.п.), подписи вида «h =», «ответ:».
3. Формат как в бланке ФИПИ:
   - десятичная дробь — с запятой: 2,5
   - выбор утверждений — цифры слитно без пробелов и запятых: 124
   - задание на соответствие — ТОЛЬКО цифры слитно (например: 41 или 23), без букв А/Б/В
   - несколько чисел через точку с запятой: 0,5; 5
   - интервалы и выражения — компактно в LaTeX без лишнего текста
4. Физика: ВСЕГДА бери ускорение свободного падения g равным ровно 10 м/с²
   (если в условии явно не указано иное значение g).
5. Если данных недостаточно (нет рисунка/таблицы) — выведи ровно: НЕИЗВЕСТНО

Примеры допустимого ответа целиком:
12
2,5
124
41
0,5; 5
НЕИЗВЕСТНО
"""

MATCHING_TASK_NOTICE = (
    "ВНИМАНИЕ: Это задание на соответствие. В ответе должны быть ТОЛЬКО цифры, "
    "соответствующие выбранным позициям (например: 41 или 23). "
    "Запрещено использовать буквы в ответе!"
)

# «Установите соответствие…», позиции А/Б/В — но не «в соответствии с уравнением».
_MATCHING_TASK_RE = re.compile(
    r"установите\s+соответствие|"
    r"каждой\s+позиции\s+первого\s+столбца|"
    r"подберите\s+соответствующ|"
    r"запишите\s+в\s+таблицу\s+выбранные\s+цифры|"
    r"к\s+каждой\s+позиции|"
    r"графики\s+[аa]\s+и\s+[бb].{0,120}соответств|"
    r"(?:позиции|столбц\w*).{0,40}[аa]\s*[,и]\s*[бb]",
    re.IGNORECASE | re.DOTALL,
)

_LETTER_DIGIT_PAIR_RE = re.compile(
    r"(?:^|[^А-Яа-яA-Za-z])"
    r"([АAБBВVГGДD])"
    r"\s*[:\)\-–—=→]\s*"
    r"(\d)",
    re.IGNORECASE,
)


def is_matching_task(task_text: str, *, reference: str | None = None) -> bool:
    """Детектор заданий на соответствие (графики А/Б, два столбца и т.п.)."""
    text = task_text or ""
    if _MATCHING_TASK_RE.search(text):
        return True
    # Короткий цифровой эталон + явные позиции А/Б/В в условии.
    ref = (reference or "").strip().replace(" ", "")
    if ref and re.fullmatch(r"\d{2,4}", ref):
        if re.search(
            r"(?:график\w*|позици\w*|столбц\w*).{0,30}\b[АA]\b.{0,20}\b[БB]\b",
            text,
            flags=re.IGNORECASE | re.DOTALL,
        ):
            return True
    return False


def extract_matching_digits(
    raw: str,
    *,
    expected_len: int | None = None,
) -> str | None:
    """Вырезает код соответствия из ответа с буквами: «А-4, Б-1» → «41»."""
    text = str(raw or "").strip()
    if not text:
        return None

    pairs = _LETTER_DIGIT_PAIR_RE.findall(text)
    if len(pairs) >= 2:
        # Сортируем по порядку А, Б, В, Г…
        order = {"А": 0, "A": 0, "Б": 1, "B": 1, "В": 2, "V": 2, "Г": 3, "G": 3, "Д": 4, "D": 4}
        pairs_sorted = sorted(
            pairs,
            key=lambda item: order.get(item[0].upper(), order.get(item[0], 99)),
        )
        digits = "".join(digit for _, digit in pairs_sorted)
        if expected_len and len(digits) >= expected_len:
            return digits[:expected_len]
        return digits

    # «А4Б1», «A:4 B:1» без чёткого разделителя — все цифры по порядку появления.
    all_digits = re.findall(r"\d", text)
    if not all_digits:
        return None
    joined = "".join(all_digits)
    if expected_len and expected_len > 0:
        if len(joined) >= expected_len:
            return joined[:expected_len]
        return joined
    if 2 <= len(joined) <= 4:
        return joined
    # Длинный текст: берём первые 2–3 цифры подряд, если эталон неизвестен.
    if len(joined) > 4:
        return joined[:2]
    return joined or None


def build_system_prompt(*, matching: bool) -> str:
    prompt = STRICT_SYSTEM_PROMPT
    if matching:
        prompt = f"{prompt}\n\n{MATCHING_TASK_NOTICE}"
    return prompt


def build_user_prompt(task_text: str, topic_name: str, *, matching: bool) -> str:
    parts = [
        f"Тема: {topic_name}",
        f"Текст задачи:\n{task_text}",
    ]
    if matching:
        parts.append(MATCHING_TASK_NOTICE)
        parts.append("Выведи только цифры ответа одной строкой, без букв.")
    else:
        parts.append("Выведи только итоговый ответ одной строкой.")
    return "\n\n".join(parts)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _preview(text: str, limit: int = 240) -> str:
    compact = " ".join((text or "").split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 1] + "…"


def _topic_name(row: dict) -> str:
    author = "Демидова" if row.get("author") == "demidova" else "Ященко"
    subject = "физика" if row.get("subject") == "physics" else "математика"
    return (
        f"{author} {row.get('year')} ({subject}), "
        f"вариант {row.get('variant')}, задание {row.get('task_number')}"
    )


def _load_errors(path: Path) -> tuple[dict, list[dict]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        return {"meta": {}, "stats": {}}, payload
    return payload, list(payload.get("mismatches") or [])


def _load_json(path: Path, default: dict) -> dict:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return default


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def normalize_ai_reply(
    raw: str | None,
    *,
    matching: bool = False,
    reference: str | None = None,
) -> str | None:
    """Сжимает ответ модели до кандидата для сравнения с эталоном."""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None

    # Многострочный разбор: только маркер итога / хвост, не первое число из шагов.
    if "\n" in text or len(text) > 80:
        parsed = extract_final_answer(text)
        if parsed:
            text_for_match = parsed
        else:
            text_for_match = text
    else:
        text_for_match = text

    # Берём первую непустую строку — при temperature=0 модель обычно даёт одну.
    first = next((ln.strip() for ln in text_for_match.splitlines() if ln.strip()), "")
    value = first or text_for_match

    value = re.sub(
        r"^(?:итоговый\s+ответ|истинный\s+ответ|финальный\s+ответ|ответ|final\s+answer)\s*[:.\-–—]?\s*",
        "",
        value,
        flags=re.IGNORECASE,
    ).strip()
    value = value.strip(" `\"'«»")
    value = re.sub(r"\s+", " ", value)

    if value.upper() in {"НЕИЗВЕСТНО", "UNKNOWN", "N/A", "NONE"}:
        return None

    expected_len: int | None = None
    ref_compact = (reference or "").strip().replace(" ", "")
    if ref_compact and re.fullmatch(r"\d{2,4}", ref_compact):
        expected_len = len(ref_compact)

    # Задания на соответствие: вырезаем только цифры, даже из «А→4, Б→1».
    if matching or (
        expected_len
        and re.search(r"[АAБBВVГGаaбbвv]", value)
        and re.search(r"\d", value)
    ):
        digits = extract_matching_digits(value, expected_len=expected_len)
        if not digits:
            digits = extract_matching_digits(text, expected_len=expected_len)
        if digits:
            return digits

    # Срезаем типичные единицы, если модель всё же приписала их.
    value = re.sub(
        r"(?:\s|^)(?:м/с\^?2|м/с²|м/с|кг|г|дж|кдж|н|па|вт|с|мин|ч|%|м|см|мм)\b\.?$",
        "",
        value,
        flags=re.IGNORECASE,
    ).strip()

    formatted = format_fipi_answer(value)
    return formatted or value or None


def answers_match_normalized(ai: str | None, reference: str | None) -> bool:
    ref = (reference or "").strip()
    if not ref or not ai:
        return False
    if answers_match(ai, ref):
        return True
    left = ai.replace(" ", "").replace(".", ",")
    right = ref.replace(" ", "").replace(".", ",")
    if left == right:
        return True
    # Числовая погрешность до сотых (как в фильтре расхождений).
    try:
        a = float(ai.replace(",", ".").replace(" ", ""))
        b = float(ref.replace(",", ".").replace(" ", ""))
    except ValueError:
        return False
    return abs(a - b) <= 0.01 or abs(a - b) <= 1e-4 * max(abs(a), abs(b), 1e-12)


def ask_strict_answer(
    task_text: str,
    topic_name: str,
    *,
    matching: bool = False,
) -> str:
    def _once() -> str:
        client = get_deepseek_client()
        response = client.chat.completions.create(
            model=DEEPSEEK_MODEL,
            messages=[
                {"role": "system", "content": build_system_prompt(matching=matching)},
                {
                    "role": "user",
                    "content": build_user_prompt(
                        task_text, topic_name, matching=matching
                    ),
                },
            ],
            temperature=0,
            stream=False,
        )
        content = response.choices[0].message.content if response.choices else None
        text = (content or "").strip()
        if not text:
            raise LLMServiceError("DeepSeek returned an empty answer")
        return text

    return call_with_retry(_once, what="DeepSeek API")


async def load_task_html_by_ids(db: Database, ids: list[int]) -> dict[int, str]:
    if not ids:
        return {}
    result: dict[int, str] = {}
    async for session in db.get_session():
        rows = (
            await session.execute(select(BookTask).where(BookTask.id.in_(ids)))
        ).scalars().all()
        for row in rows:
            result[int(row.id)] = row.content_html or ""
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Повторный опрос ИИ по ai_answer_real_errors.json",
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--fixed", type=Path, default=DEFAULT_FIXED)
    parser.add_argument("--remaining", type=Path, default=DEFAULT_REMAINING)
    parser.add_argument("--checkpoint", type=Path, default=DEFAULT_CHECKPOINT)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--sleep", type=float, default=0.35)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--reset-checkpoint", action="store_true")
    parser.add_argument(
        "--update-source",
        action="store_true",
        help="Перезаписать --input оставшимися ошибками после прогона",
    )
    return parser


def _dedupe_by_id(rows: list[dict]) -> list[dict]:
    by_id: dict[int, dict] = {}
    for row in rows:
        if row.get("id") is None:
            continue
        by_id[int(row["id"])] = row
    return [by_id[key] for key in sorted(by_id)]


async def async_main(args: argparse.Namespace) -> int:
    if not args.input.exists():
        print(f"Файл не найден: {args.input}", file=sys.stderr)
        return 2

    source, errors = _load_errors(args.input)
    if not errors:
        print("В файле нет задач для переспроса.")
        return 0

    if args.offset:
        errors = errors[args.offset :]
    if args.limit is not None:
        errors = errors[: args.limit]

    checkpoint = (
        {"processed_ids": [], "fixed": [], "still_wrong": [], "api_errors": [], "stats": {}}
        if args.reset_checkpoint or not args.resume
        else _load_json(
            args.checkpoint,
            {
                "processed_ids": [],
                "fixed": [],
                "still_wrong": [],
                "api_errors": [],
                "stats": {},
            },
        )
    )
    processed_ids = {int(x) for x in checkpoint.get("processed_ids") or []}
    fixed_rows: list[dict] = list(checkpoint.get("fixed") or [])
    wrong_rows: list[dict] = list(checkpoint.get("still_wrong") or [])
    api_errors: list[dict] = list(checkpoint.get("api_errors") or [])

    # Подмешиваем уже сохранённые fixed, если resume без чекпоинта.
    if args.resume and args.fixed.exists() and not fixed_rows:
        fixed_payload = _load_json(args.fixed, {"fixed": []})
        fixed_rows = list(fixed_payload.get("fixed") or [])

    pending = [row for row in errors if int(row["id"]) not in processed_ids]
    print(
        f"Задач в выборке: {len(errors)} "
        f"(к опросу: {len(pending)}, уже обработано: {len(errors) - len(pending)})"
    )
    if not pending:
        print("Нечего переспрашивать.")
        return 0

    database_url = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./bot.db")
    db = Database(database_url)
    try:
        html_map = await load_task_html_by_ids(
            db, [int(row["id"]) for row in pending]
        )
    finally:
        await db.close()

    started = time.time()
    try:
        # Проверка ключа до цикла.
        get_deepseek_client()
    except LLMNotConfiguredError as exc:
        print(f"Ошибка конфигурации: {exc}", file=sys.stderr)
        return 2

    for index, row in enumerate(pending, start=1):
        task_id = int(row["id"])
        label = (
            f"{row.get('author')} {row.get('year')} "
            f"v{row.get('variant')} t{row.get('task_number')} (id={task_id})"
        )
        print(f"[{index}/{len(pending)}] {label} …", flush=True)

        html = html_map.get(task_id, "")
        text = html_to_plain_text(html) if html else (row.get("task_text_preview") or "")
        reference = (row.get("reference_answer") or "").strip()
        enriched = dict(row)
        enriched["reasked_at"] = _now()

        if not text.strip():
            enriched.update(
                {
                    "match": False,
                    "reask_ai_answer": None,
                    "reask_reason": "empty_task_text",
                }
            )
            wrong_rows.append(enriched)
            print("  SKIP empty_task_text")
        else:
            try:
                matching = is_matching_task(text, reference=reference)
                raw = ask_strict_answer(
                    text, _topic_name(row), matching=matching
                )
                ai_answer = normalize_ai_reply(
                    raw, matching=matching, reference=reference
                )
                matched = answers_match_normalized(ai_answer, reference)
                enriched.update(
                    {
                        "previous_ai_answer": row.get("ai_answer"),
                        "reask_raw": _preview(raw, 200),
                        "reask_ai_answer": ai_answer,
                        "matching_task": matching,
                        "match": matched,
                        "reask_reason": "fixed" if matched else "still_mismatch",
                    }
                )
                kind = "MATCHING " if matching else ""
                if matched:
                    fixed_rows.append(enriched)
                    print(
                        f"  FIXED {kind}ИИ={ai_answer!r}  эталон={reference!r}  "
                        f"(было {row.get('ai_answer')!r})"
                    )
                else:
                    wrong_rows.append(enriched)
                    print(
                        f"  STILL {kind}ИИ={ai_answer!r}  эталон={reference!r}  "
                        f"raw={_preview(raw, 80)!r}"
                    )
            except LLMServiceError as exc:
                enriched.update(
                    {
                        "match": False,
                        "reask_ai_answer": None,
                        "reask_reason": f"llm_error: {exc}",
                    }
                )
                wrong_rows.append(enriched)
                api_errors.append(enriched)
                print(f"  ERROR {exc}")

        processed_ids.add(task_id)
        fixed_rows = _dedupe_by_id(fixed_rows)
        wrong_rows = _dedupe_by_id(wrong_rows)
        # Убираем из wrong те id, что потом попали в fixed (на случай дублей resume).
        fixed_ids = {int(r["id"]) for r in fixed_rows}
        wrong_rows = [r for r in wrong_rows if int(r["id"]) not in fixed_ids]

        stats = {
            "selection_total": len(errors),
            "processed": len(processed_ids),
            "fixed": len(fixed_rows),
            "still_wrong": len(wrong_rows),
            "api_errors": len(api_errors),
        }
        checkpoint = {
            "processed_ids": sorted(processed_ids),
            "fixed": fixed_rows,
            "still_wrong": wrong_rows,
            "api_errors": api_errors,
            "stats": stats,
            "updated_at": _now(),
        }
        _write_json(args.checkpoint, checkpoint)
        _write_json(
            args.fixed,
            {
                "meta": {
                    "generated_at": _now(),
                    "source": str(args.input),
                    "temperature": 0,
                    "prompt": "strict_answer_only",
                },
                "stats": {"count": len(fixed_rows)},
                "fixed": fixed_rows,
            },
        )
        _write_json(
            args.remaining,
            {
                "meta": {
                    "generated_at": _now(),
                    "source": str(args.input),
                    "source_stats": source.get("stats"),
                },
                "stats": {
                    "count": len(wrong_rows),
                    "fixed_so_far": len(fixed_rows),
                    "api_errors": len(api_errors),
                },
                "mismatches": wrong_rows,
            },
        )

        if args.sleep > 0 and index < len(pending):
            time.sleep(args.sleep)

    # После полного прогона — remaining = исходные ошибки минус fixed.
    # При --limit remaining отражает только обработанный срез + прошлый чекпоинт.
    if args.update_source:
        _write_json(
            args.input,
            {
                "meta": {
                    "generated_at": _now(),
                    "updated_by": "reask_ai_answer_errors.py",
                    "previous_source_stats": source.get("stats"),
                },
                "stats": {
                    "real_errors": len(wrong_rows),
                    "fixed": len(fixed_rows),
                },
                "mismatches": wrong_rows,
            },
        )
        print(f"Источник обновлён: {args.input}")

    elapsed = time.time() - started
    print()
    print("=== Переспрос завершён ===")
    print(f"Обработано:     {len(processed_ids)}")
    print(f"Исправлено ИИ:  {len(fixed_rows)}")
    print(f"Всё ещё ошибка: {len(wrong_rows)}")
    print(f"Ошибки API:     {len(api_errors)}")
    print(f"Время:          {elapsed:.1f} с")
    print(f"Fixed → {args.fixed}")
    print(f"Remaining → {args.remaining}")
    return 0


def main() -> int:
    return asyncio.run(async_main(build_parser().parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
