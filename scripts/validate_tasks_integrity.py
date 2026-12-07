#!/usr/bin/env python3
"""Комплексная проверка целостности задач сборников (JSON + bot.db).

Ищет ошибки парсинга: расхождение ответов с эталонными ключами,
пустые/дублирующиеся условия, артефакты OCR/парсера, подозрительные
формулировки в заданиях на термодинамические процессы/графики (тип №9).

Эталонные ключи (если файлы есть):
  • часть 1 Демидова 2026 — check_answers.load_part1_keys()
  • часть 1 v21–28 — data/books/answer_keys_part1_v21_v28.json
  • часть 2 Демидова — data/books/answer_keys_part2_*.json
  • Ященко — data/books/answer_keys_yashchenko_{year}.json

Примеры:
  python scripts/validate_tasks_integrity.py
  python scripts/validate_tasks_integrity.py --author demidova --year 2026 --variants 11
  python scripts/validate_tasks_integrity.py --json-only --report data/books/integrity_report.json

Справка: для сверки сложных формулировок Demidova 2026 v11 полезен
видеоразбор «ЕГЭ Физика 2026 Демидова (ФИПИ) 30 типовых вариантов, вариант 11».
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env")

from check_answers import (  # noqa: E402
    PART1_V1_10,
    PART1_V11_20,
    answers_equal,
)
from database import BookAuthor, BookTask, SessionLocal, answers_match  # noqa: E402

DEFAULT_REPORT = ROOT / "data" / "books" / "tasks_integrity_report.json"
DEFAULT_REPORT_TXT = ROOT / "data" / "books" / "tasks_integrity_report.txt"
BOOKS_DIR = ROOT / "books"
DATA_DIR = ROOT / "data" / "books"

# --- эвристики текста ---
_PROCESS_STMT_RE = re.compile(
    r"(?m)^\s*(\d+)\)\s*В\s+процессе\s+(\d+)\b",
    re.IGNORECASE,
)
_PROCESS_INLINE_RE = re.compile(
    r"(\d+)\)\s*В\s+процессе\s+(\d+)\b",
    re.IGNORECASE,
)
_PROCESS_BARE_RE = re.compile(
    # Только в нумерованных пунктах: «3) В процессе» без цифры после
    # (не путать с «в процессе полёта»).
    r"(?m)^\s*\d+\)\s*В\s+процессе\s*(?:[.,;:]|$|[^\d\s])",
    re.IGNORECASE,
)
_PROCESS_BARE_INLINE_RE = re.compile(
    r"(\d+)\)\s*В\s+процессе\s*(?:[.,;:](?!\d)|$)",
    re.IGNORECASE,
)
_PROCESS_GLUED_RE = re.compile(
    r"процесс[аеу]?\s*\d|\d\s*процесс",
    re.IGNORECASE,
)
_GLUED_CYR_LAT_RE = re.compile(r"[А-Яа-яЁё][A-Za-z]|[A-Za-z][А-Яа-яЁё]")
_GLUED_CASE_RE = re.compile(r"[а-яё][А-ЯЁ]{2,}")
_BROKEN_CMD_RE = re.compile(r"\\(?:frac|dfrac|sqrt|left|right)\s*[^\{(\[]")
_MULTI_SPACE_NL_RE = re.compile(r"\n{4,}")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]+\)")
_THERMO_HINT_RE = re.compile(
    r"процесс|изобар|изохор|адиабат|аргон|p[\s\-–—]*V|давлени.\s+.{0,20}объ[её]м",
    re.IGNORECASE,
)


@dataclass
class Finding:
    severity: str  # error | warning | info
    category: str
    source: str  # db | json | keys | cross
    author: str | None = None
    year: int | None = None
    variant: int | None = None
    task_number: int | None = None
    task_id: int | None = None
    json_path: str | None = None
    message: str = ""
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class TaskSnapshot:
    source: str
    author: str
    year: int
    variant: int
    task_number: int
    answer: str | None
    text: str
    task_id: int | None = None
    json_path: str | None = None

    @property
    def key(self) -> tuple[str, int, int, int]:
        return (self.author, self.year, self.variant, self.task_number)


def _preview(text: str, limit: int = 160) -> str:
    compact = re.sub(r"\s+", " ", (text or "").strip())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 1] + "…"


def _plain(text: str) -> str:
    text = _HTML_TAG_RE.sub(" ", text or "")
    text = _MD_IMAGE_RE.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def _norm_fingerprint(text: str) -> str:
    plain = _plain(text).casefold()
    plain = re.sub(r"\d+", "#", plain)
    return hashlib.sha1(plain.encode("utf-8")).hexdigest()


def _parse_int_list(raw: str | None) -> list[int] | None:
    if not raw:
        return None
    values: list[int] = []
    for chunk in raw.replace(";", ",").split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "-" in chunk:
            a, b = chunk.split("-", 1)
            values.extend(range(int(a), int(b) + 1))
        else:
            values.append(int(chunk))
    return values


def load_json_tasks(
    *,
    authors: set[str] | None,
    years: set[int] | None,
    variants: set[int] | None,
) -> list[TaskSnapshot]:
    tasks: list[TaskSnapshot] = []
    if not BOOKS_DIR.is_dir():
        return tasks

    for path in sorted(BOOKS_DIR.glob("*.json")):
        name = path.name.lower()
        if name.startswith(".") or "_v" not in name:
            continue
        # Пропускаем крупные multi-пакеты, если есть singles — всё равно читаем,
        # но дедуп по (author,year,variant,task) позже оставит последний/первый.
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue

        meta = payload.get("meta") or {}
        default_author = str(
            meta.get("author") or meta.get("book_author") or ""
        ).strip().lower()
        default_year = meta.get("year") or meta.get("book_year")

        for variant in payload.get("variants") or []:
            try:
                variant_number = int(variant.get("variant_number"))
            except (TypeError, ValueError):
                continue
            author = str(
                variant.get("author")
                or variant.get("book_author")
                or default_author
                or _author_from_filename(path.name)
            ).strip().lower()
            try:
                year = int(
                    variant.get("year")
                    or variant.get("book_year")
                    or default_year
                    or _year_from_filename(path.name)
                    or 0
                )
            except (TypeError, ValueError):
                year = 0

            if authors and author not in authors:
                continue
            if years and year not in years:
                continue
            if variants and variant_number not in variants:
                continue

            for task in variant.get("tasks") or []:
                try:
                    task_number = int(task.get("task_number") or task.get("number"))
                except (TypeError, ValueError):
                    continue
                text = str(task.get("text") or task.get("content_html") or "")
                answer = task.get("answer")
                tasks.append(
                    TaskSnapshot(
                        source="json",
                        author=author,
                        year=year,
                        variant=variant_number,
                        task_number=task_number,
                        answer=None if answer is None else str(answer).strip(),
                        text=text,
                        json_path=str(path.relative_to(ROOT)),
                    )
                )
    return _dedupe_prefer_single_files(tasks)


def _author_from_filename(name: str) -> str:
    low = name.lower()
    if low.startswith("demidova"):
        return "demidova"
    if low.startswith("yashchenko"):
        return "yashchenko"
    return "unknown"


def _year_from_filename(name: str) -> int | None:
    match = re.search(r"(20\d{2})", name)
    return int(match.group(1)) if match else None


def _dedupe_prefer_single_files(tasks: list[TaskSnapshot]) -> list[TaskSnapshot]:
    """При конфликте single-variant JSON побеждает multi-пакет."""
    buckets: dict[tuple[str, int, int, int], list[TaskSnapshot]] = defaultdict(list)
    for task in tasks:
        buckets[task.key].append(task)

    result: list[TaskSnapshot] = []
    for items in buckets.values():
        singles = [
            item
            for item in items
            if item.json_path
            and re.search(r"_v\d+\.json$", Path(item.json_path).name)
            and not re.search(r"_v\d+_v\d+\.json$", Path(item.json_path).name)
        ]
        result.append(singles[0] if singles else items[0])
    return result


def load_db_tasks(
    *,
    authors: set[str] | None,
    years: set[int] | None,
    variants: set[int] | None,
) -> list[TaskSnapshot]:
    db = SessionLocal()
    try:
        query = db.query(BookTask)
        if authors:
            query = query.filter(
                BookTask.book_author.in_([BookAuthor(a) for a in authors])
            )
        if years:
            query = query.filter(BookTask.book_year.in_(list(years)))
        if variants:
            query = query.filter(BookTask.variant_number.in_(list(variants)))
        rows = query.order_by(
            BookTask.book_author,
            BookTask.book_year,
            BookTask.variant_number,
            BookTask.task_number,
        ).all()
        return [
            TaskSnapshot(
                source="db",
                author=row.book_author.value,
                year=row.book_year,
                variant=row.variant_number,
                task_number=row.task_number,
                answer=(row.answer or "").strip() or None,
                text=row.content_html or "",
                task_id=row.id,
            )
            for row in rows
        ]
    finally:
        db.close()


def _task_answers_from_list(answers: list[Any]) -> dict[int, str]:
    """Массив ответов → {task_number: answer}.

    Индексация СТРОГО 1-based по номеру задания:
      answers[0] → задача №1, answers[1] → №2, …
    """
    return {
        task_number: str(answer)
        for task_number, answer in enumerate(answers, start=1)
    }


def _task_answers_from_dict(tasks: dict[Any, Any]) -> dict[int, str]:
    """Словарь ответов → {task_number: answer}.

    Если ключи 0..N-1 (есть 0) — 0-based массив, сдвиг: 0→задача 1.
    Иначе ключ = номер задания КИМ.
    """
    raw: dict[int, str] = {}
    for key, answer in tasks.items():
        try:
            task_key = int(key)
        except (TypeError, ValueError):
            continue
        raw[task_key] = str(answer)
    if not raw:
        return {}
    min_k, max_k = min(raw), max(raw)
    if min_k == 0 and set(raw) == set(range(0, max_k + 1)):
        return {task_key + 1: answer for task_key, answer in raw.items()}
    return raw


def _answers_differ(left: str | None, right: str | None, *, task_number: int) -> bool:
    a = (left or "").strip()
    b = (right or "").strip()
    if not a and not b:
        return False
    if not a or not b:
        return True
    try:
        if answers_match(a, b):
            return False
    except Exception:  # noqa: BLE001
        pass
    try:
        if answers_equal(a, b, task_number):
            return False
    except Exception:  # noqa: BLE001
        pass
    return a.replace(" ", "") != b.replace(" ", "")


def _load_demidova_part1_v1_20() -> dict[int, dict[int, str]]:
    """Эталон части 1 Demidova 2026, варианты 1–20.

    В check_answers таблицы хранятся как:
      PART1_*[task_number] = [ответ_для_варианта_1, ответ_для_варианта_2, ...]
    """
    keys: dict[int, dict[int, str]] = {v: {} for v in range(1, 21)}
    for task_number, row in PART1_V1_10.items():
        for variant_number, answer in enumerate(row, start=1):
            keys[variant_number][int(task_number)] = str(answer)
    for task_number, row in PART1_V11_20.items():
        for variant_number, answer in enumerate(row, start=11):
            keys[variant_number][int(task_number)] = str(answer)
    return keys


def _part1_keys_agree_with_books(
    variant_keys: dict[int, dict[int, str]],
    *,
    author: str,
    year: int,
    min_agree_ratio: float = 0.7,
) -> dict[int, dict[int, str]]:
    """Оставляет варианты, где ключи согласованы с books/*.json (≥70%)."""
    json_tasks = load_json_tasks(
        authors={author},
        years={year},
        variants=set(variant_keys) or None,
    )
    by_variant: dict[int, list[TaskSnapshot]] = defaultdict(list)
    for task in json_tasks:
        if task.task_number <= 20:
            by_variant[task.variant].append(task)

    kept: dict[int, dict[int, str]] = {}
    skipped: list[str] = []
    for variant, task_map in sorted(variant_keys.items()):
        book_tasks = by_variant.get(variant) or []
        if not book_tasks:
            skipped.append(f"v{variant}(no_json)")
            continue
        compared = 0
        agreed = 0
        for task in book_tasks:
            ref = task_map.get(task.task_number)
            if ref is None:
                continue
            compared += 1
            if not _answers_differ(task.answer, ref, task_number=task.task_number):
                agreed += 1
        ratio = (agreed / compared) if compared else 0.0
        if compared and ratio >= min_agree_ratio:
            kept[variant] = task_map
        else:
            skipped.append(f"v{variant}({agreed}/{compared})")

    if skipped:
        print(
            "[WARN] Пропуск несогласованных ключей части 1 "
            f"Demidova {year}: {', '.join(skipped)}. "
            "Файл answer_keys_part1_* не совпадает с books "
            "(не сдвиг индекса, а устаревшие/чужие ответы).",
            file=sys.stderr,
        )
    return kept


def load_reference_keys() -> dict[tuple[str, int, int, int], str]:
    """Эталон: (author, year, variant, task_number) → answer.

    Lookup всегда по task_number задания, не по порядку обхода в цикле.
    """
    refs: dict[tuple[str, int, int, int], str] = {}

    for variant, task_map in _load_demidova_part1_v1_20().items():
        for task_number, answer in task_map.items():
            refs[("demidova", 2026, variant, task_number)] = answer

    part1_path = DATA_DIR / "answer_keys_part1_v21_v28.json"
    if part1_path.exists():
        try:
            raw = json.loads(part1_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"[WARN] Не прочитан {part1_path.name}: {exc}", file=sys.stderr)
            raw = {}
        candidate: dict[int, dict[int, str]] = {}
        if isinstance(raw, dict):
            for variant_str, answers in raw.items():
                try:
                    variant = int(variant_str)
                except ValueError:
                    continue
                if isinstance(answers, list):
                    task_map = _task_answers_from_list(answers)
                elif isinstance(answers, dict):
                    task_map = _task_answers_from_dict(answers)
                else:
                    continue
                candidate[variant] = task_map
        for variant, task_map in _part1_keys_agree_with_books(
            candidate, author="demidova", year=2026
        ).items():
            for task_number, answer in task_map.items():
                refs[("demidova", 2026, variant, task_number)] = answer

    for filename, year in (
        ("answer_keys_part2_demidova_2025.json", 2025),
        ("answer_keys_part2_demidova_2025_v16_v30.json", 2025),
        ("answer_keys_part2_v21_v28.json", 2026),
    ):
        path = DATA_DIR / filename
        if not path.exists():
            continue
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(raw, dict):
            continue
        for variant_str, tasks in raw.items():
            try:
                variant = int(variant_str)
            except ValueError:
                continue
            if isinstance(tasks, list):
                task_map = _task_answers_from_list(tasks)
            elif isinstance(tasks, dict):
                task_map = _task_answers_from_dict(tasks)
            else:
                continue
            for task_number, answer in task_map.items():
                refs[("demidova", year, variant, task_number)] = answer

    for year in (2025, 2026):
        path = DATA_DIR / f"answer_keys_yashchenko_{year}.json"
        if not path.exists():
            continue
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        variants = raw.get("variants") if isinstance(raw, dict) else None
        if not isinstance(variants, dict):
            continue
        for variant_str, tasks in variants.items():
            try:
                variant = int(variant_str)
            except ValueError:
                continue
            if isinstance(tasks, list):
                task_map = _task_answers_from_list(tasks)
            elif isinstance(tasks, dict):
                task_map = _task_answers_from_dict(tasks)
            else:
                continue
            for task_number, answer in task_map.items():
                refs[("yashchenko", year, variant, task_number)] = answer

    return refs


def check_reference_answers(
    tasks: Iterable[TaskSnapshot],
    refs: dict[tuple[str, int, int, int], str],
) -> list[Finding]:
    """Сверка по (author, year, variant, task_number)."""
    findings: list[Finding] = []
    for task in tasks:
        ref = refs.get((task.author, task.year, task.variant, task.task_number))
        if ref is None:
            continue
        if not _answers_differ(task.answer, ref, task_number=task.task_number):
            continue
        findings.append(
            Finding(
                severity="error",
                category="answer_mismatch_vs_keys",
                source=task.source,
                author=task.author,
                year=task.year,
                variant=task.variant,
                task_number=task.task_number,
                task_id=task.task_id,
                json_path=task.json_path,
                message=(
                    f"Ответ {task.source}={task.answer!r} ≠ ключ={ref!r} "
                    f"(task_number={task.task_number})"
                ),
                details={
                    "stored": task.answer,
                    "reference": ref,
                    "task_number": task.task_number,
                },
            )
        )
    return findings


def check_json_db_consistency(
    json_tasks: list[TaskSnapshot],
    db_tasks: list[TaskSnapshot],
) -> list[Finding]:
    findings: list[Finding] = []
    json_map = {t.key: t for t in json_tasks}
    db_map = {t.key: t for t in db_tasks}

    for key, jt in json_map.items():
        dt = db_map.get(key)
        if dt is None:
            findings.append(
                Finding(
                    severity="warning",
                    category="missing_in_db",
                    source="cross",
                    author=jt.author,
                    year=jt.year,
                    variant=jt.variant,
                    task_number=jt.task_number,
                    json_path=jt.json_path,
                    message="Задача есть в JSON, но нет в БД",
                )
            )
            continue
        if _answers_differ(jt.answer, dt.answer, task_number=jt.task_number):
            findings.append(
                Finding(
                    severity="error",
                    category="answer_json_vs_db",
                    source="cross",
                    author=jt.author,
                    year=jt.year,
                    variant=jt.variant,
                    task_number=jt.task_number,
                    task_id=dt.task_id,
                    json_path=jt.json_path,
                    message=f"JSON answer={jt.answer!r} ≠ DB answer={dt.answer!r}",
                    details={"json": jt.answer, "db": dt.answer},
                )
            )
        jp, dp = _plain(jt.text), _plain(dt.text)
        if jp and dp and jp != dp and _norm_fingerprint(jt.text) != _norm_fingerprint(dt.text):
            # существенное текстовое расхождение
            if abs(len(jp) - len(dp)) > 40 or jp[:80] != dp[:80]:
                findings.append(
                    Finding(
                        severity="warning",
                        category="text_json_vs_db",
                        source="cross",
                        author=jt.author,
                        year=jt.year,
                        variant=jt.variant,
                        task_number=jt.task_number,
                        task_id=dt.task_id,
                        json_path=jt.json_path,
                        message="Текст условия в JSON и БД расходится",
                        details={
                            "json_preview": _preview(jp),
                            "db_preview": _preview(dp),
                        },
                    )
                )

    for key, dt in db_map.items():
        if key not in json_map:
            findings.append(
                Finding(
                    severity="info",
                    category="missing_in_json",
                    source="cross",
                    author=dt.author,
                    year=dt.year,
                    variant=dt.variant,
                    task_number=dt.task_number,
                    task_id=dt.task_id,
                    message="Задача есть в БД, но не найдена в books/*.json",
                )
            )
    return findings


def analyze_text_heuristics(task: TaskSnapshot) -> list[Finding]:
    findings: list[Finding] = []
    text = task.text or ""
    plain = _plain(text)

    if not plain:
        findings.append(
            Finding(
                severity="error",
                category="empty_condition",
                source=task.source,
                author=task.author,
                year=task.year,
                variant=task.variant,
                task_number=task.task_number,
                task_id=task.task_id,
                json_path=task.json_path,
                message="Пустое условие задачи",
            )
        )
        return findings

    if len(plain) < 25 and not _MD_IMAGE_RE.search(text):
        findings.append(
            Finding(
                severity="warning",
                category="too_short_condition",
                source=task.source,
                author=task.author,
                year=task.year,
                variant=task.variant,
                task_number=task.task_number,
                task_id=task.task_id,
                json_path=task.json_path,
                message=f"Подозрительно короткое условие ({len(plain)} символов)",
                details={"preview": _preview(plain)},
            )
        )

    # Сломанный LaTeX
    if plain.count("$") % 2 == 1:
        findings.append(
            Finding(
                severity="warning",
                category="broken_latex",
                source=task.source,
                author=task.author,
                year=task.year,
                variant=task.variant,
                task_number=task.task_number,
                task_id=task.task_id,
                json_path=task.json_path,
                message="Нечётное число символов $ в условии",
            )
        )
    if _BROKEN_CMD_RE.search(text):
        findings.append(
            Finding(
                severity="warning",
                category="broken_latex_command",
                source=task.source,
                author=task.author,
                year=task.year,
                variant=task.variant,
                task_number=task.task_number,
                task_id=task.task_id,
                json_path=task.json_path,
                message="Подозрительная LaTeX-команда без аргумента (\\frac/\\sqrt/…)",
            )
        )

    if _GLUED_CYR_LAT_RE.search(plain) or _GLUED_CASE_RE.search(plain):
        findings.append(
            Finding(
                severity="info",
                category="glued_tokens",
                source=task.source,
                author=task.author,
                year=task.year,
                variant=task.variant,
                task_number=task.task_number,
                task_id=task.task_id,
                json_path=task.json_path,
                message="Возможно склеенные токены (кириллица/латиница или регистр)",
                details={"preview": _preview(plain)},
            )
        )

    if _MULTI_SPACE_NL_RE.search(text):
        findings.append(
            Finding(
                severity="info",
                category="parser_whitespace",
                source=task.source,
                author=task.author,
                year=task.year,
                variant=task.variant,
                task_number=task.task_number,
                task_id=task.task_id,
                json_path=task.json_path,
                message="Много пустых строк подряд (возможный артефакт парсера)",
            )
        )

    # Термодинамика / процессы (часто задание №9)
    is_thermo = bool(_THERMO_HINT_RE.search(plain)) and (
        task.task_number == 9 or "выберите все верные утверждения" in plain.casefold()
    )
    if is_thermo or (task.task_number == 9 and "процесс" in plain.casefold()):
        findings.extend(_analyze_process_statements(task, plain))

    return findings


def _analyze_process_statements(task: TaskSnapshot, plain: str) -> list[Finding]:
    findings: list[Finding] = []
    pairs = _PROCESS_INLINE_RE.findall(plain)
    if not pairs:
        pairs = _PROCESS_STMT_RE.findall(task.text or "")

    if _PROCESS_BARE_RE.search(task.text or "") or _PROCESS_BARE_INLINE_RE.search(plain):
        findings.append(
            Finding(
                severity="warning",
                category="process_index_missing",
                source=task.source,
                author=task.author,
                year=task.year,
                variant=task.variant,
                task_number=task.task_number,
                task_id=task.task_id,
                json_path=task.json_path,
                message="Встречается «N) В процессе» без номера процесса (обрыв OCR/парсера)",
                details={"preview": _preview(plain)},
            )
        )

    if re.search(r"процесс[ае]?\d", plain, re.IGNORECASE):
        findings.append(
            Finding(
                severity="warning",
                category="process_glued_number",
                source=task.source,
                author=task.author,
                year=task.year,
                variant=task.variant,
                task_number=task.task_number,
                task_id=task.task_id,
                json_path=task.json_path,
                message="Номер процесса приклеен к слову (например «процесса1»)",
            )
        )

    if not pairs:
        if "два процесса" in plain.casefold() or "процесс" in plain.casefold():
            findings.append(
                Finding(
                    severity="info",
                    category="process_statements_unparsed",
                    source=task.source,
                    author=task.author,
                    year=task.year,
                    variant=task.variant,
                    task_number=task.task_number,
                    task_id=task.task_id,
                    json_path=task.json_path,
                    message="Упоминаются процессы, но не разобраны пункты «N) В процессе M»",
                )
            )
        return findings

    stmt_to_proc = [(int(a), int(b)) for a, b in pairs]
    processes_used = sorted({p for _, p in stmt_to_proc})
    statements = [s for s, _ in stmt_to_proc]

    # Канонический паттерн Demidova (аргон, PDF): 1→2, 2→1, 3→1, 4→2
    canonical = [(1, 2), (2, 1), (3, 1), (4, 2)]
    if (
        task.author == "demidova"
        and task.task_number == 9
        and "аргон" in plain.casefold()
        and len(stmt_to_proc) >= 4
    ):
        head = stmt_to_proc[:4]
        if head != canonical:
            findings.append(
                Finding(
                    severity="warning",
                    category="process_index_vs_pdf_pattern",
                    source=task.source,
                    author=task.author,
                    year=task.year,
                    variant=task.variant,
                    task_number=task.task_number,
                    task_id=task.task_id,
                    json_path=task.json_path,
                    message=(
                        "Индексы процессов в п.1–4 отличаются от типичного PDF-паттерна "
                        f"{canonical} (сейчас {head}). Сверьте с оригиналом/видеоразбором."
                    ),
                    details={"current": head, "expected_pdf_pattern": canonical},
                )
            )

    if "два процесса" in plain.casefold() and processes_used == [1]:
        findings.append(
            Finding(
                severity="warning",
                category="process_index_inconsistent",
                source=task.source,
                author=task.author,
                year=task.year,
                variant=task.variant,
                task_number=task.task_number,
                task_id=task.task_id,
                json_path=task.json_path,
                message="В условии «два процесса», но во всех пунктах только процесс 1",
                details={"statements": stmt_to_proc},
            )
        )

    # Дубликаты пунктов
    dup_stmts = [n for n, c in Counter(statements).items() if c > 1]
    if dup_stmts:
        findings.append(
            Finding(
                severity="warning",
                category="duplicate_statement_numbers",
                source=task.source,
                author=task.author,
                year=task.year,
                variant=task.variant,
                task_number=task.task_number,
                task_id=task.task_id,
                json_path=task.json_path,
                message=f"Повторяющиеся номера пунктов: {dup_stmts}",
                details={"statements": stmt_to_proc},
            )
        )

    findings.append(
        Finding(
            severity="info",
            category="process_map",
            source=task.source,
            author=task.author,
            year=task.year,
            variant=task.variant,
            task_number=task.task_number,
            task_id=task.task_id,
            json_path=task.json_path,
            message=f"Карта пунктов→процессов: {stmt_to_proc}",
            details={"map": stmt_to_proc, "processes_used": processes_used},
        )
    )
    return findings


def check_duplicates(tasks: list[TaskSnapshot]) -> list[Finding]:
    findings: list[Finding] = []
    by_variant: dict[tuple[str, int, int], list[TaskSnapshot]] = defaultdict(list)
    for task in tasks:
        by_variant[(task.author, task.year, task.variant)].append(task)

    for (author, year, variant), items in by_variant.items():
        fingerprints: dict[str, list[TaskSnapshot]] = defaultdict(list)
        for task in items:
            plain = _plain(task.text)
            if len(plain) < 40:
                continue
            fingerprints[_norm_fingerprint(task.text)].append(task)
        for group in fingerprints.values():
            if len(group) < 2:
                continue
            nums = sorted(t.task_number for t in group)
            findings.append(
                Finding(
                    severity="error",
                    category="duplicate_conditions",
                    source=group[0].source,
                    author=author,
                    year=year,
                    variant=variant,
                    task_number=nums[0],
                    message=f"Одинаковые/почти одинаковые условия у заданий {nums}",
                    details={
                        "task_numbers": nums,
                        "preview": _preview(group[0].text),
                    },
                )
            )
    return findings


def check_empty_answers(tasks: Iterable[TaskSnapshot]) -> list[Finding]:
    findings: list[Finding] = []
    for task in tasks:
        if task.task_number <= 20 and not (task.answer or "").strip():
            findings.append(
                Finding(
                    severity="warning",
                    category="empty_answer_part1",
                    source=task.source,
                    author=task.author,
                    year=task.year,
                    variant=task.variant,
                    task_number=task.task_number,
                    task_id=task.task_id,
                    json_path=task.json_path,
                    message="Пустой ответ у задания части 1",
                )
            )
    return findings


def write_reports(
    findings: list[Finding],
    *,
    report_json: Path,
    report_txt: Path,
    stats: dict[str, Any],
) -> None:
    report_json.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "stats": stats,
        "findings": [asdict(f) for f in findings],
    }
    report_json.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    lines: list[str] = []
    lines.append("Отчёт проверки целостности задач сборников")
    lines.append(f"Время: {payload['generated_at']}")
    lines.append("")
    for key, value in stats.items():
        lines.append(f"  {key}: {value}")
    lines.append("")

    by_cat = Counter(f.category for f in findings)
    lines.append("По категориям:")
    for cat, count in by_cat.most_common():
        lines.append(f"  {cat}: {count}")
    lines.append("")

    # process_map info — в конец, чтобы не засорять
    actionable = [f for f in findings if f.severity != "info" or f.category != "process_map"]
    info_maps = [f for f in findings if f.category == "process_map"]

    def _fmt(f: Finding) -> str:
        loc = (
            f"{f.author} {f.year} v{f.variant} t{f.task_number}"
            if f.variant is not None
            else (f.json_path or "?")
        )
        return f"[{f.severity}] {f.category} | {loc} | {f.message}"

    lines.append("=== Ошибки и предупреждения ===")
    for f in sorted(
        actionable,
        key=lambda x: (
            {"error": 0, "warning": 1, "info": 2}.get(x.severity, 9),
            x.author or "",
            x.year or 0,
            x.variant or 0,
            x.task_number or 0,
            x.category,
        ),
    ):
        lines.append(_fmt(f))

    if info_maps:
        lines.append("")
        lines.append("=== Карты процессов (info) ===")
        for f in info_maps:
            lines.append(_fmt(f))

    report_txt.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Проверка целостности задач сборников (JSON + БД + ключи)",
    )
    parser.add_argument("--author", default=None, help="demidova|yashchenko")
    parser.add_argument("--year", type=int, default=None)
    parser.add_argument("--variants", default=None, help="Например: 11 или 1,11,12")
    parser.add_argument("--db-only", action="store_true")
    parser.add_argument("--json-only", action="store_true")
    parser.add_argument(
        "--include-process-info",
        action="store_true",
        help="Включать info-записи process_map в сводку (по умолчанию в JSON они есть)",
    )
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--report-txt", type=Path, default=DEFAULT_REPORT_TXT)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    authors = {args.author.strip().lower()} if args.author else None
    years = {args.year} if args.year else None
    variants = set(_parse_int_list(args.variants) or []) or None

    json_tasks: list[TaskSnapshot] = []
    db_tasks: list[TaskSnapshot] = []
    if not args.db_only:
        json_tasks = load_json_tasks(authors=authors, years=years, variants=variants)
    if not args.json_only:
        db_tasks = load_db_tasks(authors=authors, years=years, variants=variants)

    refs = load_reference_keys()
    findings: list[Finding] = []

    # 1) Ответы vs ключи
    findings.extend(check_reference_answers(json_tasks, refs))
    findings.extend(check_reference_answers(db_tasks, refs))

    # 2) JSON ↔ DB
    if json_tasks and db_tasks:
        findings.extend(check_json_db_consistency(json_tasks, db_tasks))

    # 3) Эвристики + дубликаты + пустые ответы
    for bucket in (json_tasks, db_tasks):
        findings.extend(check_empty_answers(bucket))
        findings.extend(check_duplicates(bucket))
        for task in bucket:
            findings.extend(analyze_text_heuristics(task))

    # Дедуп: одна логическая находка (игнор source json/db-дубля).
    uniq: dict[tuple, Finding] = {}
    for f in findings:
        key = (
            f.severity,
            f.category,
            f.author,
            f.year,
            f.variant,
            f.task_number,
            f.message,
        )
        prev = uniq.get(key)
        if prev is None or (prev.source == "json" and f.source == "db"):
            uniq[key] = f
    findings = list(uniq.values())

    errors = sum(1 for f in findings if f.severity == "error")
    warnings = sum(1 for f in findings if f.severity == "warning")
    infos = sum(1 for f in findings if f.severity == "info")

    stats = {
        "json_tasks": len(json_tasks),
        "db_tasks": len(db_tasks),
        "reference_keys": len(refs),
        "findings_total": len(findings),
        "errors": errors,
        "warnings": warnings,
        "infos": infos,
    }

    write_reports(
        findings,
        report_json=args.report,
        report_txt=args.report_txt,
        stats=stats,
    )

    print(
        f"Проверено: JSON={stats['json_tasks']}, DB={stats['db_tasks']}, "
        f"ключей={stats['reference_keys']}"
    )
    print(f"Найдено: errors={errors}, warnings={warnings}, infos={infos}")
    print(f"Отчёт JSON: {args.report}")
    print(f"Отчёт TXT:  {args.report_txt}")

    # Краткая выборка actionable в консоль
    shown = 0
    for f in sorted(
        findings,
        key=lambda x: ({"error": 0, "warning": 1, "info": 2}.get(x.severity, 9), x.category),
    ):
        if f.severity == "info" and f.category == "process_map" and not args.include_process_info:
            continue
        if f.severity == "info" and not args.include_process_info and shown >= 30:
            continue
        loc = f"{f.author} {f.year} v{f.variant} t{f.task_number}"
        print(f"  [{f.severity}] {f.category}: {loc} — {f.message}")
        shown += 1
        if shown >= 40:
            print("  …")
            break

    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
