#!/usr/bin/env python3
"""Перегенерация разборов со следами старых промптов (эталон / подгонка).

Ищет в bot.db (book_task_solutions, task_solutions) и в JSON (books/, data/)
тексты с маркерами вроде «эталонный ответ», «согласно эталону»,
«так как ответ равен…», затем заново генерирует разбор через
services.llm.generate_task_solution (часть 2 — с Self-Consistency Check)
и сохраняет результат в БД / JSON.

Также можно:
  • принудительно пересоздать разбор (--task-id / --variant + --task);
  • массово перегенерировать часть 2 по отчёту validate_tasks_integrity.py
    (--from-integrity): answer_mismatch_vs_keys и ошибки self-consistency.

Примеры:
  # Только список (без API)
  python scripts/regenerate_tainted_solutions.py --dry-run

  # Перегенерировать все найденные по маркерам
  python scripts/regenerate_tainted_solutions.py --sleep 0.5

  # Пробный прогон
  python scripts/regenerate_tainted_solutions.py --limit 2 --sleep 1

  # Принудительно по public/internal ID задачи
  python scripts/regenerate_tainted_solutions.py --task-id 2000000797
  python scripts/regenerate_tainted_solutions.py --task-id 797

  # Принудительно по варианту и номеру задания
  python scripts/regenerate_tainted_solutions.py \\
    --author demidova --year 2025 --variant 1 --task 11

  # Массово по отчёту интеграции (часть 2, 21–26)
  python scripts/regenerate_tainted_solutions.py --from-integrity --dry-run
  python scripts/regenerate_tainted_solutions.py --from-integrity --sleep 0.5
  python scripts/regenerate_tainted_solutions.py --from-integrity \\
    --also-scan-solution-mismatches --limit 10
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from dotenv import load_dotenv
from sqlalchemy.orm import joinedload

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env")

from database import (  # noqa: E402
    BookAuthor,
    BookTask,
    BookTaskSolution,
    SessionLocal,
    Task,
    TaskSolution,
    Topic,
    answers_match,
    book_task_internal_id,
    book_task_public_id,
    is_book_task_id,
    is_part1_task,
)
from services.llm import (  # noqa: E402
    LLMNotConfiguredError,
    LLMServiceError,
    extract_final_answer,
    generate_task_solution,
    normalize_task_content_for_llm,
)

DEFAULT_REPORT = ROOT / "data" / "books" / "tainted_solutions_regen_report.json"
DEFAULT_CHECKPOINT = ROOT / "data" / "books" / ".tainted_solutions_regen_checkpoint.json"
DEFAULT_INTEGRITY_REPORT = ROOT / "data" / "books" / "tasks_integrity_report.json"

# Категории отчёта интеграции → кандидаты на перегенерацию part2.
INTEGRITY_REGEN_CATEGORIES = frozenset(
    {
        "answer_mismatch_vs_keys",
        "self_consistency",
        "self_consistency_error",
        "self_consistency_mismatch",
        "self_consistency_contradiction",
        "solution_answer_mismatch",
        "ai_answer_mismatch",
    }
)
PART2_TASK_NUMBERS = frozenset(range(21, 27))

# Фразы-маркеры: подгонка под ключ + отговорки про «невидимый» рисунок.
MARKER_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE | re.DOTALL)
    for p in (
        # --- эталон / подгонка под ключ ---
        r"эталонн\w*\s+ответ",
        r"эталонн\w*\s+ключ",
        r"согласно\s+эталон",
        r"так\s+как\s+эталон",
        r"так\s+как\s+ответ",
        r"так\s+как\s+ответ\s+(?:равен|должен|получается|получится)",
        r"поскольку\s+в\s+условии.{0,120}эталонн\w*\s+ответ",
        r"ответ\s+должен\s+получит",
        r"правильный\s+ответ\s+из\s+(?:базы|ключей|сборника)",
        r"ключ\s+(?:сборника|из\s+базы)",
        r"совпадает\s+с\s+эталон",
        r"проверка\s+соответствия\s+эталон",
        r"судя\s+по\s+эталон",
        r"подберём\s+.{0,40}эталон",
        r"эталонн?ый?\s+ответ\s*(?:из\s+ключей)?\s*[—:=\-]",
        r"эталонн?ый?\s+ответ\s+равен",
        # --- отговорки: модель «не видит» график/чертёж ---
        r"мы\s+не\s+видим",
        r"(?:рисунок|график|чертёж|чертеж|изображение)\s+мы\s+не\s+видим",
        r"мы\s+не\s+видим\s+(?:рисунок|график|чертёж|чертеж|изображение)",
        r"не\s+видим\s+(?:рисунок|график|чертёж|чертеж|изображение|картинк)",
        r"не\s+вижу\s+(?:рисунок|график|чертёж|чертеж|изображение|картинк)",
        r"без\s+(?:самого\s+)?(?:рисунка|графика|чертежа|изображения).{0,40}невозможн",
        r"без\s+самого\s+рисунка\s+невозможн",
        r"поскольку\s+изображения\s+нет",
        r"поскольку\s+(?:рисунка|графика|чертежа)\s+нет",
        r"так\s+как\s+(?:рисунка|графика|чертежа|изображения)\s+нет",
        r"(?:рисун(?:ок|ка)|график(?:а)?|чертёж|чертеж(?:а)?|изображени[ея])\s+"
        r"(?:не\s+(?:приложен|доступен|передан|дан|виден)|отсутствует)",
        r"(?:нет|отсутствует)\s+(?:приложенн\w+\s+)?"
        r"(?:рисунка|графика|чертежа|изображения)",
        r"изображени[ея]\s+нет",
        r"не\s+могу\s+(?:увидеть|разглядеть|считать).{0,40}"
        r"(?:рисунок|график|чертёж|чертеж|изображение)",
        r"(?:не\s+предоставлен|недоступен|не\s+передан)\s+"
        r"(?:рисунок|график|чертёж|чертеж|изображение)",
        r"без\s+(?:доступа\s+к\s+)?"
        r"(?:рисунка|графика|чертежа|изображения|картинки)",
        r"не\s+имея\s+(?:перед\s+глазами\s+)?"
        r"(?:рисунка|графика|чертежа|изображения)",
        r"(?:модель|ии|ассистент).{0,40}не\s+видит.{0,40}"
        r"(?:рисунок|график|чертёж|чертеж|изображение)",
        r"визуальн\w+\s+данн\w+\s+недоступн",
        r"не\s+располага\w+\s+(?:рисунк|график|черт|изображен)",
        r"не\s+видит\s+(?:данный\s+|этот\s+)?"
        r"(?:рисунок|график|чертёж|чертеж|изображение)",
        r"(?:рисунок|график|чертёж|чертеж)\s+в\s+(?:данном\s+)?контексте\s+нет",
        # --- Self-Consistency: зафиксированные противоречия расчёт↔ключ ---
        r"внимание\s*:\s*при\s+заданных\s+параметрах\s+расч[её]т",
        r"расч[её]т\s+да[её]т.{0,40}однако\s+ключ",
        r"однако\s+ключ\s+требует",
        r"противоречи[ея]\s+в\s+данных",
        r"не\s+согласуется\s+с\s+ожидаемым\s+ответом",
        r"расч[её]т\s+дал.{0,60}не\s+согласу",
    )
)
SOLUTION_JSON_KEYS = frozenset(
    {
        "solution",
        "solution_text",
        "ai_solution",
        "explanation",
        "analysis",
        "разбор",
    }
)

SKIP_JSON_DIR_NAMES = frozenset(
    {
        "node_modules",
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        "backups",
    }
)


@dataclass
class TaintedHit:
    source: str  # db_book | db_fipi | json | integrity
    solution_id: int | None = None
    task_id: int | None = None  # public id for book / internal for fipi
    book_task_id: int | None = None
    author: str | None = None
    year: int | None = None
    variant: int | None = None
    task_number: int | None = None
    subject: str | None = None
    json_path: str | None = None
    json_pointer: str | None = None
    markers: list[str] = field(default_factory=list)
    preview: str = ""
    reason: str | None = None  # integrity category / solution_mismatch / …


@dataclass
class RegenResult:
    hit: dict
    status: str  # ok | skipped | error | still_tainted
    error: str | None = None
    new_markers: list[str] = field(default_factory=list)
    regenerated_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


def find_markers(text: str | None) -> list[str]:
    if not text:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for pattern in MARKER_PATTERNS:
        for match in pattern.finditer(text):
            phrase = match.group(0).strip()
            key = phrase.casefold()
            if key in seen:
                continue
            seen.add(key)
            found.append(phrase)
    return found


def _preview(text: str, limit: int = 180) -> str:
    compact = re.sub(r"\s+", " ", (text or "").strip())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 1] + "…"


def _hit_key(hit: TaintedHit) -> str:
    if hit.source == "db_book":
        if hit.solution_id is not None:
            return f"db_book:sol:{hit.solution_id}"
        return f"db_book:task:{hit.book_task_id or hit.task_id}"
    if hit.source == "db_fipi":
        if hit.solution_id is not None:
            return f"db_fipi:sol:{hit.solution_id}"
        return f"db_fipi:task:{hit.task_id}"
    return f"json:{hit.json_path}:{hit.json_pointer}"


def _hit_from_book_task(task: BookTask, solution: BookTaskSolution | None) -> TaintedHit:
    text = solution.solution_text if solution is not None else ""
    markers = find_markers(text)
    return TaintedHit(
        source="db_book",
        solution_id=solution.id if solution is not None else None,
        task_id=book_task_public_id(task.id),
        book_task_id=task.id,
        author=task.book_author.value,
        year=task.book_year,
        variant=task.variant_number,
        task_number=task.task_number,
        subject=task.subject.value,
        markers=markers,
        preview=_preview(text) if text else "(разбора ещё нет)",
    )


def _hit_from_fipi_task(task: Task, solution: TaskSolution | None) -> TaintedHit:
    text = solution.solution_text if solution is not None else ""
    markers = find_markers(text)
    return TaintedHit(
        source="db_fipi",
        solution_id=solution.id if solution is not None else None,
        task_id=task.id,
        subject=task.subject.value,
        markers=markers,
        preview=_preview(text) if text else "(разбора ещё нет)",
    )


def resolve_force_targets(
    *,
    task_ids: list[int] | None = None,
    author: str | None = None,
    year: int | None = None,
    variant: int | None = None,
    task_number: int | None = None,
) -> list[TaintedHit]:
    """Собирает цели принудительной перегенерации (без фильтра по маркерам)."""
    hits: list[TaintedHit] = []
    db = SessionLocal()
    try:
        if task_ids:
            for raw_id in task_ids:
                if is_book_task_id(raw_id):
                    internal = book_task_internal_id(raw_id)
                    task = db.get(BookTask, internal)
                    if task is None:
                        raise SystemExit(f"Book task public id={raw_id} не найден")
                    solution = (
                        db.query(BookTaskSolution)
                        .filter(BookTaskSolution.book_task_id == task.id)
                        .one_or_none()
                    )
                    hits.append(_hit_from_book_task(task, solution))
                    continue

                # Сначала пробуем internal book_tasks.id, затем FIPI tasks.id.
                book = db.get(BookTask, raw_id)
                if book is not None:
                    solution = (
                        db.query(BookTaskSolution)
                        .filter(BookTaskSolution.book_task_id == book.id)
                        .one_or_none()
                    )
                    hits.append(_hit_from_book_task(book, solution))
                    continue

                fipi = db.get(Task, raw_id)
                if fipi is None:
                    raise SystemExit(
                        f"task-id={raw_id}: нет ни book_tasks, ни tasks с таким id"
                    )
                solution = (
                    db.query(TaskSolution)
                    .filter(TaskSolution.task_id == fipi.id)
                    .one_or_none()
                )
                hits.append(_hit_from_fipi_task(fipi, solution))

        if variant is not None or task_number is not None:
            if variant is None or task_number is None:
                raise SystemExit(
                    "Для выбора по сборнику нужны оба аргумента: --variant и --task"
                )
            query = db.query(BookTask).filter(
                BookTask.variant_number == variant,
                BookTask.task_number == task_number,
            )
            if author:
                try:
                    query = query.filter(
                        BookTask.book_author == BookAuthor(author.strip().lower())
                    )
                except ValueError as exc:
                    raise SystemExit(
                        f"Неизвестный --author={author!r} "
                        f"(ожидается demidova/yashchenko)"
                    ) from exc
            if year is not None:
                query = query.filter(BookTask.book_year == year)

            rows = query.order_by(
                BookTask.book_author,
                BookTask.book_year,
                BookTask.variant_number,
                BookTask.task_number,
            ).all()
            if not rows:
                bits = [
                    f"variant={variant}",
                    f"task={task_number}",
                ]
                if author:
                    bits.append(f"author={author}")
                if year is not None:
                    bits.append(f"year={year}")
                raise SystemExit("Задача не найдена: " + ", ".join(bits))

            if len(rows) > 1 and (author is None or year is None):
                print(
                    f"Найдено несколько задач ({len(rows)}); "
                    "уточните --author / --year или перечислите --task-id:"
                )
                for task in rows:
                    print(
                        f"  • public_id={book_task_public_id(task.id)} "
                        f"internal={task.id} "
                        f"{task.book_author.value} {task.book_year} "
                        f"v{task.variant_number} t{task.task_number}"
                    )
                raise SystemExit(1)

            for task in rows:
                solution = (
                    db.query(BookTaskSolution)
                    .filter(BookTaskSolution.book_task_id == task.id)
                    .one_or_none()
                )
                hits.append(_hit_from_book_task(task, solution))
    finally:
        db.close()

    # Дедуп на случай пересечения --task-id и --variant.
    unique: dict[str, TaintedHit] = {}
    for hit in hits:
        unique[_hit_key(hit)] = hit
    return list(unique.values())


def _normalize_integrity_category(category: str | None) -> str:
    return re.sub(r"[\s\-]+", "_", (category or "").strip().casefold())


def _category_matches_regen(category: str | None, allowed: frozenset[str]) -> bool:
    norm = _normalize_integrity_category(category)
    if not norm:
        return False
    if norm in allowed:
        return True
    # Любая категория с self_consistency / consistency в имени.
    if "self_consistency" in norm or norm.endswith("_consistency"):
        return True
    if "consistency" in norm and ("mismatch" in norm or "error" in norm or "fail" in norm):
        return True
    return False


def load_integrity_findings(report_path: Path) -> list[dict[str, Any]]:
    if not report_path.exists():
        raise SystemExit(
            f"Отчёт интеграции не найден: {report_path}\n"
            "Сначала запустите: python scripts/validate_tasks_integrity.py"
        )
    try:
        payload = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Не удалось прочитать {report_path}: {exc}") from exc

    findings = payload.get("findings")
    if not isinstance(findings, list):
        raise SystemExit(
            f"В {report_path} нет списка findings (ключ 'findings')"
        )
    return [item for item in findings if isinstance(item, dict)]


def filter_integrity_part2_findings(
    findings: list[dict[str, Any]],
    *,
    categories: frozenset[str] = INTEGRITY_REGEN_CATEGORIES,
    task_numbers: frozenset[int] = PART2_TASK_NUMBERS,
) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    for finding in findings:
        task_number = _maybe_int(finding.get("task_number"))
        if task_number is None or task_number not in task_numbers:
            continue
        if not _category_matches_regen(finding.get("category"), categories):
            continue
        selected.append(finding)
    return selected


def _lookup_book_tasks_for_finding(
    db: Any,
    finding: dict[str, Any],
) -> list[BookTask]:
    """Находит BookTask по task_id (public/internal) или author/year/variant/task."""
    tasks: list[BookTask] = []
    raw_id = _maybe_int(finding.get("task_id"))
    if raw_id is not None:
        if is_book_task_id(raw_id):
            task = db.get(BookTask, book_task_internal_id(raw_id))
            if task is not None:
                return [task]
        task = db.get(BookTask, raw_id)
        if task is not None:
            return [task]

    author = _maybe_str(finding.get("author"))
    year = _maybe_int(finding.get("year"))
    variant = _maybe_int(finding.get("variant"))
    task_number = _maybe_int(finding.get("task_number"))
    if variant is None or task_number is None:
        return []

    query = db.query(BookTask).filter(
        BookTask.variant_number == variant,
        BookTask.task_number == task_number,
    )
    if author:
        try:
            query = query.filter(BookTask.book_author == BookAuthor(author.lower()))
        except ValueError:
            return []
    if year is not None:
        query = query.filter(BookTask.book_year == year)
    return query.order_by(BookTask.id).all()


def hits_from_integrity_report(
    report_path: Path,
    *,
    categories: frozenset[str] = INTEGRITY_REGEN_CATEGORIES,
) -> list[TaintedHit]:
    """Часть 2 (21–26) с mismatch/self-consistency из отчёта интеграции → цели БД."""
    findings = filter_integrity_part2_findings(
        load_integrity_findings(report_path),
        categories=categories,
    )
    hits: list[TaintedHit] = []
    missing: list[str] = []
    db = SessionLocal()
    try:
        for finding in findings:
            category = str(finding.get("category") or "")
            rows = _lookup_book_tasks_for_finding(db, finding)
            if not rows:
                missing.append(
                    f"{finding.get('author')} {finding.get('year')} "
                    f"v{finding.get('variant')} t{finding.get('task_number')} "
                    f"[{category}]"
                )
                continue
            for task in rows:
                solution = (
                    db.query(BookTaskSolution)
                    .filter(BookTaskSolution.book_task_id == task.id)
                    .one_or_none()
                )
                hit = _hit_from_book_task(task, solution)
                hit.reason = (
                    f"integrity:{category}"
                    f" — {str(finding.get('message') or '')[:160]}"
                )
                hits.append(hit)
    finally:
        db.close()

    if missing:
        print(
            f"Предупреждение: {len(missing)} findings не сопоставлены с book_tasks:"
        )
        for line in missing[:20]:
            print(f"  • {line}")
        if len(missing) > 20:
            print(f"  … и ещё {len(missing) - 20}")

    unique: dict[str, TaintedHit] = {}
    for hit in hits:
        unique[_hit_key(hit)] = hit
    return list(unique.values())


def hits_from_part2_solution_mismatches(
    *,
    authors: set[str] | None = None,
    years: set[int] | None = None,
) -> list[TaintedHit]:
    """Part2 в БД: итог разбора ≠ ключ или маркеры противоречия Self-Consistency."""
    hits: list[TaintedHit] = []
    db = SessionLocal()
    try:
        query = (
            db.query(BookTaskSolution)
            .options(joinedload(BookTaskSolution.task))
            .join(BookTask, BookTaskSolution.book_task_id == BookTask.id)
            .filter(BookTask.task_number.in_(sorted(PART2_TASK_NUMBERS)))
        )
        if authors:
            author_enums = []
            for name in authors:
                try:
                    author_enums.append(BookAuthor(name.lower()))
                except ValueError:
                    continue
            if author_enums:
                query = query.filter(BookTask.book_author.in_(author_enums))
        if years:
            query = query.filter(BookTask.book_year.in_(sorted(years)))

        for row in query.all():
            task = row.task
            if task is None:
                continue
            text = row.solution_text or ""
            markers = find_markers(text)
            model_answer = extract_final_answer(text)
            key = (task.answer or "").strip()
            mismatch = bool(
                model_answer
                and key
                and not answers_match(model_answer, key)
            )
            sc_markers = [
                m
                for m in markers
                if re.search(
                    r"(?i)ключ\s+требует|противоречи|не\s+согласу|расч[её]т\s+да",
                    m,
                )
            ]
            if not mismatch and not sc_markers:
                continue
            hit = _hit_from_book_task(task, row)
            reasons: list[str] = []
            if mismatch:
                reasons.append(
                    f"solution_answer_mismatch: ИИ={model_answer!r} ≠ ключ={key!r}"
                )
            if sc_markers:
                reasons.append(
                    "self_consistency_markers: " + ", ".join(sc_markers[:3])
                )
            hit.reason = "; ".join(reasons)
            hit.markers = markers
            hits.append(hit)
    finally:
        db.close()

    unique: dict[str, TaintedHit] = {}
    for hit in hits:
        unique[_hit_key(hit)] = hit
    return list(unique.values())


def scan_database() -> list[TaintedHit]:
    hits: list[TaintedHit] = []
    db = SessionLocal()
    try:
        book_rows = (
            db.query(BookTaskSolution)
            .options(joinedload(BookTaskSolution.task))
            .all()
        )
        for row in book_rows:
            markers = find_markers(row.solution_text)
            if not markers:
                continue
            task = row.task
            hits.append(
                TaintedHit(
                    source="db_book",
                    solution_id=row.id,
                    task_id=book_task_public_id(task.id) if task else None,
                    book_task_id=row.book_task_id,
                    author=task.book_author.value if task else None,
                    year=task.book_year if task else None,
                    variant=task.variant_number if task else None,
                    task_number=task.task_number if task else None,
                    subject=task.subject.value if task else None,
                    markers=markers,
                    preview=_preview(row.solution_text),
                )
            )

        fipi_rows = (
            db.query(TaskSolution).options(joinedload(TaskSolution.task)).all()
        )
        for row in fipi_rows:
            markers = find_markers(row.solution_text)
            if not markers:
                continue
            task = row.task
            hits.append(
                TaintedHit(
                    source="db_fipi",
                    solution_id=row.id,
                    task_id=row.task_id,
                    subject=task.subject.value if task else None,
                    markers=markers,
                    preview=_preview(row.solution_text),
                )
            )
    finally:
        db.close()
    return hits


def _iter_json_files(roots: Iterable[Path]) -> Iterable[Path]:
    for root in roots:
        if not root.exists():
            continue
        if root.is_file() and root.suffix.lower() == ".json":
            yield root
            continue
        for path in root.rglob("*.json"):
            if any(part in SKIP_JSON_DIR_NAMES for part in path.parts):
                continue
            yield path


def _walk_json_solutions(
    node: Any,
    *,
    path: str,
    file_path: Path,
    hits: list[TaintedHit],
) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            child_path = f"{path}/{key}" if path else key
            key_l = str(key).casefold()
            if key_l in SOLUTION_JSON_KEYS and isinstance(value, str):
                markers = find_markers(value)
                if markers:
                    hits.append(
                        TaintedHit(
                            source="json",
                            json_path=str(file_path.relative_to(ROOT)),
                            json_pointer=child_path,
                            markers=markers,
                            preview=_preview(value),
                            author=_maybe_str(node.get("author") or node.get("book_author")),
                            year=_maybe_int(node.get("year") or node.get("book_year")),
                            variant=_maybe_int(
                                node.get("variant") or node.get("variant_number")
                            ),
                            task_number=_maybe_int(
                                node.get("task_number") or node.get("number")
                            ),
                            subject=_maybe_str(node.get("subject")),
                            task_id=_maybe_int(node.get("id") or node.get("public_id")),
                        )
                    )
            else:
                _walk_json_solutions(
                    value, path=child_path, file_path=file_path, hits=hits
                )
    elif isinstance(node, list):
        for index, item in enumerate(node):
            _walk_json_solutions(
                item,
                path=f"{path}[{index}]",
                file_path=file_path,
                hits=hits,
            )


def _maybe_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _maybe_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def scan_json(roots: list[Path]) -> list[TaintedHit]:
    hits: list[TaintedHit] = []
    for file_path in _iter_json_files(roots):
        try:
            payload = json.loads(file_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        _walk_json_solutions(payload, path="", file_path=file_path, hits=hits)
    return hits


def _load_checkpoint(path: Path) -> set[str]:
    if not path.exists():
        return set()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    done = payload.get("done_keys") or []
    return {str(item) for item in done}


def _save_checkpoint(path: Path, done_keys: set[str], results: list[RegenResult]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "done_keys": sorted(done_keys),
                "last_results": [asdict(item) for item in results[-20:]],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def _write_report(path: Path, hits: list[TaintedHit], results: list[RegenResult]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "hits_total": len(hits),
                "hits": [asdict(h) for h in hits],
                "results": [asdict(r) for r in results],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def _set_json_pointer(payload: Any, pointer: str, new_value: str) -> None:
    """Пишет значение по pointer вида a/b[0]/c (как в scan)."""
    tokens: list[str | int] = []
    for raw in re.findall(r"[^/\[]+|\[\d+\]", pointer):
        if raw.startswith("[") and raw.endswith("]"):
            tokens.append(int(raw[1:-1]))
        else:
            tokens.append(raw)

    if not tokens:
        raise ValueError(f"empty json pointer: {pointer!r}")

    cursor: Any = payload
    for token in tokens[:-1]:
        cursor = cursor[token]
    cursor[tokens[-1]] = new_value


def _json_task_text(node: dict) -> str | None:
    for key in (
        "content_html",
        "text",
        "task_text",
        "condition",
        "html",
        "content",
    ):
        value = node.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return None


def _parent_dict_for_pointer(payload: Any, pointer: str) -> dict | None:
    tokens: list[str | int] = []
    for raw in re.findall(r"[^/\[]+|\[\d+\]", pointer):
        if raw.startswith("[") and raw.endswith("]"):
            tokens.append(int(raw[1:-1]))
        else:
            tokens.append(raw)
    if len(tokens) < 2:
        return payload if isinstance(payload, dict) else None
    cursor: Any = payload
    for token in tokens[:-1]:
        cursor = cursor[token]
    return cursor if isinstance(cursor, dict) else None


def regenerate_db_book(hit: TaintedHit) -> str:
    db = SessionLocal()
    try:
        task: BookTask | None = None
        row: BookTaskSolution | None = None

        if hit.solution_id is not None:
            row = (
                db.query(BookTaskSolution)
                .options(joinedload(BookTaskSolution.task))
                .filter(BookTaskSolution.id == hit.solution_id)
                .one()
            )
            task = row.task
        elif hit.book_task_id is not None:
            task = db.get(BookTask, hit.book_task_id)
            if task is None:
                raise ValueError(f"book_task_id={hit.book_task_id} не найден")
            row = (
                db.query(BookTaskSolution)
                .filter(BookTaskSolution.book_task_id == task.id)
                .one_or_none()
            )
        else:
            raise ValueError("db_book hit без solution_id/book_task_id")

        assert task is not None
        exam_part = 1 if is_part1_task(task.subject, task.task_number) else 2
        topic_name = (
            f"Сборник {task.book_author.value}, "
            f"вариант {task.variant_number}, "
            f"задание №{task.task_number}"
        )
        # Не затираем официальные авторские решения ИИ-перегенерацией.
        if row is not None and getattr(row, "solution_source", "") == "official":
            raise ValueError(
                f"book_task_id={task.id}: решение official — "
                "пропуск AI-перегенерации (сначала смените source или удалите запись)"
            )
        # answer нужен только для выбора режима / Self-Correction; в промпт 1-го прохода не кладётся.
        generated = generate_task_solution(
            normalize_task_content_for_llm(task.content_html),
            topic_name,
            "не указан",
            task.answer,
            exam_part=exam_part,
            subject=task.subject,
        )
        if row is None:
            row = BookTaskSolution(
                book_task_id=task.id,
                solution_text=generated.text,
                solution_source="ai",
            )
            db.add(row)
        else:
            row.solution_text = generated.text
            row.solution_source = "ai"
        db.commit()
        return generated.text
    finally:
        db.close()


def regenerate_db_fipi(hit: TaintedHit) -> str:
    db = SessionLocal()
    try:
        task: Task | None = None
        row: TaskSolution | None = None

        if hit.solution_id is not None:
            row = (
                db.query(TaskSolution)
                .options(joinedload(TaskSolution.task))
                .filter(TaskSolution.id == hit.solution_id)
                .one()
            )
            task = row.task
        elif hit.task_id is not None:
            task = db.get(Task, hit.task_id)
            if task is None:
                raise ValueError(f"task_id={hit.task_id} не найден")
            row = (
                db.query(TaskSolution)
                .filter(TaskSolution.task_id == task.id)
                .one_or_none()
            )
        else:
            raise ValueError("db_fipi hit без solution_id/task_id")

        assert task is not None
        topic = db.get(Topic, task.topic_id)
        topic_name = topic.name if topic else "Без темы"
        generated = generate_task_solution(
            normalize_task_content_for_llm(task.content_html),
            topic_name,
            "не указан",
            task.answer,
            exam_part=None,
            subject=task.subject,
        )
        if row is None:
            row = TaskSolution(task_id=task.id, solution_text=generated.text)
            db.add(row)
        else:
            row.solution_text = generated.text
        db.commit()
        return generated.text
    finally:
        db.close()


def regenerate_json(hit: TaintedHit) -> str:
    if not hit.json_path or not hit.json_pointer:
        raise ValueError("json hit without path/pointer")
    file_path = ROOT / hit.json_path
    payload = json.loads(file_path.read_text(encoding="utf-8"))
    parent = _parent_dict_for_pointer(payload, hit.json_pointer)
    if parent is None:
        raise ValueError(f"cannot resolve parent for {hit.json_pointer}")
    task_text = _json_task_text(parent)
    if not task_text:
        raise ValueError("no task text near solution field in JSON")

    topic_bits = [
        bit
        for bit in (
            hit.author,
            str(hit.year) if hit.year else None,
            f"вариант {hit.variant}" if hit.variant else None,
            f"задание {hit.task_number}" if hit.task_number else None,
        )
        if bit
    ]
    topic_name = ", ".join(topic_bits) or "Задача из JSON"

    exam_part = None
    if hit.task_number is not None and hit.subject:
        subject_value = hit.subject.lower()
        from database import TaskSubject

        subject = (
            TaskSubject.MATH
            if subject_value in {"math", "математика"}
            else TaskSubject.PHYSICS
            if subject_value in {"physics", "физика"}
            else None
        )
        if subject is not None:
            exam_part = 1 if is_part1_task(subject, hit.task_number) else 2

    reference = None
    for key in ("answer", "reference_answer", "correct_answer"):
        value = parent.get(key)
        if isinstance(value, str) and value.strip():
            reference = value.strip()
            break

    generated = generate_task_solution(
        normalize_task_content_for_llm(task_text),
        topic_name,
        "не указан",
        reference,  # только режим; в user-prompt не попадает
        exam_part=exam_part,
        subject=hit.subject,
    )
    _set_json_pointer(payload, hit.json_pointer, generated.text)
    file_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return generated.text


def regenerate_one(hit: TaintedHit) -> RegenResult:
    try:
        if hit.source == "db_book":
            # Пропуск official без исключения — чтобы --from-integrity не падал.
            db = SessionLocal()
            try:
                row = None
                if hit.solution_id is not None:
                    row = db.get(BookTaskSolution, hit.solution_id)
                elif hit.book_task_id is not None:
                    row = (
                        db.query(BookTaskSolution)
                        .filter(BookTaskSolution.book_task_id == hit.book_task_id)
                        .one_or_none()
                    )
                if row is not None and getattr(row, "solution_source", "") == "official":
                    return RegenResult(
                        hit=asdict(hit),
                        status="skipped",
                        error="official solution protected",
                    )
            finally:
                db.close()
            text = regenerate_db_book(hit)
        elif hit.source == "db_fipi":
            text = regenerate_db_fipi(hit)
        elif hit.source == "json":
            text = regenerate_json(hit)
        else:
            return RegenResult(hit=asdict(hit), status="error", error=f"unknown source {hit.source}")
    except LLMNotConfiguredError as exc:
        return RegenResult(hit=asdict(hit), status="error", error=str(exc))
    except LLMServiceError as exc:
        return RegenResult(hit=asdict(hit), status="error", error=str(exc))
    except Exception as exc:  # noqa: BLE001 — одноразовый скрипт, пишем в отчёт
        return RegenResult(hit=asdict(hit), status="error", error=f"{type(exc).__name__}: {exc}")

    leftover = find_markers(text)
    if leftover:
        return RegenResult(
            hit=asdict(hit),
            status="still_tainted",
            new_markers=leftover,
        )
    return RegenResult(hit=asdict(hit), status="ok")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Перегенерация разборов: по маркерам старых промптов, "
            "принудительно для выбранных задач, или массово по отчёту "
            "validate_tasks_integrity.py (часть 2 + Self-Consistency)"
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Только найти и вывести список, без вызовов LLM",
    )
    parser.add_argument("--limit", type=int, default=None, help="Макс. число перегенераций")
    parser.add_argument(
        "--sleep",
        type=float,
        default=0.4,
        help="Пауза между запросами к LLM (сек)",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Пропускать уже обработанные ключи из checkpoint",
    )
    parser.add_argument(
        "--db-only",
        action="store_true",
        help="Сканировать только БД",
    )
    parser.add_argument(
        "--json-only",
        action="store_true",
        help="Сканировать только JSON",
    )
    parser.add_argument(
        "--json-roots",
        default="books,data",
        help="Каталоги/файлы JSON через запятую (относительно корня проекта)",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=DEFAULT_REPORT,
        help="Путь к итоговому отчёту JSON",
    )
    parser.add_argument(
        "--checkpoint",
        type=Path,
        default=DEFAULT_CHECKPOINT,
        help="Checkpoint для --resume",
    )
    parser.add_argument(
        "--from-integrity",
        action="store_true",
        help=(
            "Массовая перегенерация части 2 (21–26) по tasks_integrity_report.json: "
            "answer_mismatch_vs_keys и ошибки self-consistency"
        ),
    )
    parser.add_argument(
        "--integrity-report",
        type=Path,
        default=DEFAULT_INTEGRITY_REPORT,
        help="Путь к отчёту validate_tasks_integrity.py",
    )
    parser.add_argument(
        "--integrity-categories",
        default=",".join(sorted(INTEGRITY_REGEN_CATEGORIES)),
        help=(
            "Категории findings через запятую "
            "(плюс любые *self_consistency* / *consistency*mismatch*)"
        ),
    )
    parser.add_argument(
        "--also-scan-solution-mismatches",
        action="store_true",
        help=(
            "Вместе с --from-integrity: также найти part2 в БД, где итог разбора "
            "≠ ключу или есть маркеры противоречия Self-Consistency"
        ),
    )
    parser.add_argument(
        "--task-id",
        action="append",
        type=int,
        default=None,
        metavar="ID",
        help=(
            "Принудительно перегенерировать задачу: public book id "
            "(≥2000000000), internal book_tasks.id или FIPI tasks.id. "
            "Можно указать несколько раз."
        ),
    )
    parser.add_argument(
        "--author",
        default=None,
        help="Автор сборника для --variant/--task: demidova|yashchenko",
    )
    parser.add_argument(
        "--year",
        type=int,
        default=None,
        help="Год сборника для --variant/--task",
    )
    parser.add_argument(
        "--variant",
        type=int,
        default=None,
        help="Номер варианта (вместе с --task)",
    )
    parser.add_argument(
        "--task",
        "--task-number",
        dest="task_number",
        type=int,
        default=None,
        help="Номер задания в варианте (вместе с --variant)",
    )
    return parser.parse_args()


def _force_mode(args: argparse.Namespace) -> bool:
    return bool(args.task_id) or args.variant is not None or args.task_number is not None


def _parse_categories(raw: str) -> frozenset[str]:
    items = {
        _normalize_integrity_category(part)
        for part in (raw or "").split(",")
        if part.strip()
    }
    return frozenset(items) or INTEGRITY_REGEN_CATEGORIES


def main() -> int:
    args = parse_args()
    force = _force_mode(args)

    if args.from_integrity and force:
        raise SystemExit(
            "Нельзя совмещать --from-integrity с --task-id/--variant/--task"
        )
    if args.from_integrity and (args.db_only or args.json_only):
        raise SystemExit(
            "--from-integrity несовместим с --db-only/--json-only"
        )

    if args.from_integrity:
        categories = _parse_categories(args.integrity_categories)
        report_path = args.integrity_report
        if not report_path.is_absolute():
            report_path = ROOT / report_path
        hits = hits_from_integrity_report(report_path, categories=categories)
        label = (
            f"По отчёту интеграции ({report_path.name}): "
            f"part2 21–26, категории mismatch/self-consistency"
        )
        if args.also_scan_solution_mismatches:
            # Полный скан part2 в БД: итог разбора ≠ ключ или маркеры SC.
            # Пересечение с integrity-хитами снимается дедупом ниже.
            extra = hits_from_part2_solution_mismatches()
            print(
                f"Доп. скан разборов part2 (mismatch/SC): найдено {len(extra)}"
            )
            hits.extend(extra)
    elif force:
        hits = resolve_force_targets(
            task_ids=args.task_id,
            author=args.author,
            year=args.year,
            variant=args.variant,
            task_number=args.task_number,
        )
        label = "Выбрано задач для принудительной перегенерации"
    else:
        hits = []
        if not args.json_only:
            hits.extend(scan_database())
        if not args.db_only:
            roots = [
                (ROOT / item.strip())
                if not Path(item.strip()).is_absolute()
                else Path(item.strip())
                for item in args.json_roots.split(",")
                if item.strip()
            ]
            hits.extend(scan_json(roots))
        label = "Найдено разборов с маркерами"

    # Дедуп по ключу (на случай пересечений).
    unique: dict[str, TaintedHit] = {}
    for hit in hits:
        unique[_hit_key(hit)] = hit
    hits = list(unique.values())
    hits.sort(
        key=lambda h: (
            h.source,
            h.author or "",
            h.year or 0,
            h.variant or 0,
            h.task_number or 0,
            h.solution_id or 0,
            h.book_task_id or 0,
            h.task_id or 0,
            h.json_path or "",
        )
    )

    print(f"{label}: {len(hits)}")
    for hit in hits:
        if hit.source.startswith("db_") or hit.book_task_id is not None:
            where = (
                f"DB {hit.source} sol#{hit.solution_id} "
                f"public_id={hit.task_id} "
                f"{hit.author} {hit.year} v{hit.variant} t{hit.task_number}"
            )
        else:
            where = f"JSON {hit.json_path} @ {hit.json_pointer}"
        print(f"  • {where}")
        if hit.reason:
            print(f"    reason: {hit.reason}")
        if hit.markers:
            print(f"    markers: {', '.join(hit.markers)}")
        elif force or args.from_integrity:
            print("    force: перегенерация (Self-Consistency для part2)")
        print(f"    preview: {hit.preview}")

    if args.dry_run:
        _write_report(args.report, hits, [])
        print(f"Dry-run: отчёт записан в {args.report}")
        return 0

    if not hits:
        _write_report(args.report, hits, [])
        print("Нечего перегенерировать.")
        return 0

    done = _load_checkpoint(args.checkpoint) if args.resume else set()
    results: list[RegenResult] = []
    processed = 0

    for hit in hits:
        key = _hit_key(hit)
        if key in done:
            results.append(RegenResult(hit=asdict(hit), status="skipped"))
            continue
        if args.limit is not None and processed >= args.limit:
            break

        print(f"\n→ Перегенерация {key} …")
        if hit.reason:
            print(f"  reason: {hit.reason}")
        result = regenerate_one(hit)
        results.append(result)
        processed += 1
        if result.status == "ok":
            print("  OK")
            done.add(key)
        elif result.status == "still_tainted":
            print(f"  WARN: снова маркеры: {result.new_markers}")
            done.add(key)
        else:
            print(f"  ERROR: {result.error}")

        _save_checkpoint(args.checkpoint, done, results)
        _write_report(args.report, hits, results)

        if args.sleep > 0 and processed < len(hits):
            time.sleep(args.sleep)

    ok = sum(1 for r in results if r.status == "ok")
    tainted = sum(1 for r in results if r.status == "still_tainted")
    errors = sum(1 for r in results if r.status == "error")
    skipped = sum(1 for r in results if r.status == "skipped")
    print(
        f"\nГотово: ok={ok}, still_tainted={tainted}, errors={errors}, skipped={skipped}. "
        f"Отчёт: {args.report}"
    )
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
