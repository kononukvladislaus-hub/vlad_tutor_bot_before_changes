"""Пакетный импорт авторских задач из .docx и JSON."""

from __future__ import annotations

import io
import json
import re
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from database import TaskSubject, TaskUsageMode
from services.admin_tasks import create_practice_task
from services.scoring import is_part1_task

MAX_IMPORT_FILE_BYTES = 15 * 1024 * 1024

TASK_HEADER_RE = re.compile(
    r"^(?:#{1,3}\s*)?(?:Задание|задание|Task|TASK)\s*№?\s*(\d+)\s*$",
    re.IGNORECASE,
)
TASK_HEADER_SHORT_RE = re.compile(r"^№\s*(\d+)\s*$")
TOPIC_RE = re.compile(r"^(?:Тема|тема|Topic)\s*[:：]\s*(.+)$", re.IGNORECASE)
PART_RE = re.compile(r"^(?:Часть|часть|Part)\s*[:：]\s*([12])\s*$", re.IGNORECASE)
ANSWER_RE = re.compile(
    r"^(?:Ответ|ответ|Answer|Ключ|ключ)\s*[:：]\s*(.*)$",
    re.IGNORECASE,
)
SOLUTION_RE = re.compile(
    r"^(?:Разбор|разбор|Решение|решение|Solution)\s*[:：]\s*(.*)$",
    re.IGNORECASE,
)


@dataclass
class ParsedTaskDraft:
    task_number: int
    topic: str
    part: int | None = None
    text_lines: list[str] = field(default_factory=list)
    answer: str | None = None
    solution_text: str | None = None
    source_line: int | None = None

    def to_payload(self, *, subject: TaskSubject) -> dict[str, Any]:
        part = self.part
        if part is None:
            part = 1 if is_part1_task(subject, self.task_number) else 2
        return {
            "task_number": self.task_number,
            "topic": self.topic.strip(),
            "part": part,
            "text": "\n".join(line for line in self.text_lines if line.strip()).strip(),
            "answer": (self.answer or "").strip() or None,
            "solution_text": (self.solution_text or "").strip() or None,
        }


def _expected_part(subject: TaskSubject, task_number: int) -> int:
    return 1 if is_part1_task(subject, task_number) else 2


def parse_task_lines(
    lines: list[str],
    *,
    default_topic: str,
) -> list[ParsedTaskDraft]:
    current_topic = default_topic.strip() or "Импорт"
    current: ParsedTaskDraft | None = None
    parsed: list[ParsedTaskDraft] = []
    capture_mode: str | None = None

    def flush() -> None:
        nonlocal current, capture_mode
        if current is None:
            return
        if current.text_lines or current.answer or current.solution_text:
            parsed.append(current)
        current = None
        capture_mode = None

    for line_no, raw_line in enumerate(lines, start=1):
        line = raw_line.strip()
        if not line:
            if capture_mode == "text" and current is not None:
                current.text_lines.append("")
            elif capture_mode == "solution" and current is not None and current.solution_text:
                current.solution_text += "\n"
            continue

        topic_match = TOPIC_RE.match(line)
        if topic_match:
            flush()
            current_topic = topic_match.group(1).strip()
            continue

        header_match = TASK_HEADER_RE.match(line) or TASK_HEADER_SHORT_RE.match(line)
        if header_match:
            flush()
            current = ParsedTaskDraft(
                task_number=int(header_match.group(1)),
                topic=current_topic,
                source_line=line_no,
            )
            capture_mode = "text"
            continue

        if current is None:
            continue

        part_match = PART_RE.match(line)
        if part_match:
            current.part = int(part_match.group(1))
            capture_mode = "text"
            continue

        answer_match = ANSWER_RE.match(line)
        if answer_match:
            current.answer = answer_match.group(1).strip()
            capture_mode = "answer"
            if current.answer:
                continue

        solution_match = SOLUTION_RE.match(line)
        if solution_match:
            current.solution_text = solution_match.group(1).strip()
            capture_mode = "solution"
            if current.solution_text:
                continue

        if capture_mode == "answer":
            current.answer = "\n".join(
                part for part in [current.answer, line] if part
            ).strip()
            continue

        if capture_mode == "solution":
            current.solution_text = "\n".join(
                part for part in [current.solution_text, line] if part
            ).strip()
            continue

        current.text_lines.append(line)
        capture_mode = "text"

    flush()
    return parsed


def _parse_table_rows(rows: list[list[str]], *, default_topic: str) -> list[ParsedTaskDraft]:
    parsed: list[ParsedTaskDraft] = []
    for row in rows:
        if not row or not row[0].isdigit():
            continue

        task_number = int(row[0])
        if len(row) >= 4:
            topic = row[1].strip() or default_topic
            text = row[2].strip()
            answer = row[3].strip() or None
        elif len(row) == 3:
            topic = default_topic
            text = row[1].strip()
            answer = row[2].strip() or None
        else:
            topic = default_topic
            text = row[1].strip()
            answer = None

        if not text:
            continue

        parsed.append(
            ParsedTaskDraft(
                task_number=task_number,
                topic=topic,
                text_lines=[text],
                answer=answer,
            )
        )
    return parsed


def parse_docx_bytes(content: bytes, *, default_topic: str) -> list[ParsedTaskDraft]:
    try:
        from docx import Document
    except ImportError as exc:
        raise ValueError(
            "Импорт .docx недоступен: установите пакет python-docx",
        ) from exc

    document = Document(io.BytesIO(content))
    lines: list[str] = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if text:
            lines.append(text)

    table_rows: list[list[str]] = []
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                table_rows.append(cells)

    line_tasks = parse_task_lines(lines, default_topic=default_topic)
    if line_tasks:
        return line_tasks
    return _parse_table_rows(table_rows, default_topic=default_topic)


def parse_json_bytes(content: bytes, *, default_topic: str) -> list[ParsedTaskDraft]:
    try:
        payload = json.loads(content.decode("utf-8"))
    except UnicodeDecodeError as exc:
        raise ValueError("JSON-файл должен быть в кодировке UTF-8") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"Некорректный JSON: {exc.msg}") from exc

    if isinstance(payload, dict):
        items = payload.get("tasks", payload.get("items", []))
    elif isinstance(payload, list):
        items = payload
    else:
        raise ValueError("JSON должен быть массивом задач или объектом с полем tasks")

    if not isinstance(items, list):
        raise ValueError("Поле tasks должно быть массивом")

    parsed: list[ParsedTaskDraft] = []
    for index, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"Задача #{index} должна быть объектом")

        number = item.get("number", item.get("task_number"))
        if number is None:
            raise ValueError(f"Задача #{index}: не указан number/task_number")

        text = item.get("text", item.get("content", ""))
        topic = str(item.get("topic", default_topic)).strip() or default_topic
        part_value = item.get("part")
        part = int(part_value) if part_value is not None else None

        parsed.append(
            ParsedTaskDraft(
                task_number=int(number),
                topic=topic,
                part=part,
                text_lines=[str(text).strip()] if str(text).strip() else [],
                answer=str(item.get("answer", "")).strip() or None,
                solution_text=str(item.get("solution_text", item.get("solution", ""))).strip()
                or None,
                source_line=index,
            )
        )

    return parsed


def parse_import_file(
    content: bytes,
    filename: str,
    *,
    default_topic: str,
) -> list[ParsedTaskDraft]:
    if len(content) > MAX_IMPORT_FILE_BYTES:
        raise ValueError("Файл слишком большой (максимум 15 МБ)")

    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if suffix == "docx":
        tasks = parse_docx_bytes(content, default_topic=default_topic)
    elif suffix in {"json", "jsonl"}:
        if suffix == "jsonl":
            lines = content.decode("utf-8").splitlines()
            merged = [json.loads(line) for line in lines if line.strip()]
            tasks = parse_json_bytes(
                json.dumps(merged, ensure_ascii=False).encode("utf-8"),
                default_topic=default_topic,
            )
        else:
            tasks = parse_json_bytes(content, default_topic=default_topic)
    else:
        raise ValueError("Поддерживаются файлы .docx, .json и .jsonl")

    if not tasks:
        raise ValueError(
            "Не найдено ни одной задачи. Для .docx используйте блоки вида "
            "«Задание 1», «Ответ: …», «Тема: …»",
        )

    return tasks


async def import_practice_tasks_from_file(
    session: AsyncSession,
    *,
    content: bytes,
    filename: str,
    subject: TaskSubject,
    usage_mode: TaskUsageMode,
    default_topic: str,
) -> dict[str, Any]:
    drafts = parse_import_file(content, filename, default_topic=default_topic)

    imported: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for draft in drafts:
        payload = draft.to_payload(subject=subject)
        label = payload["task_number"]
        try:
            if not payload["text"]:
                raise ValueError("Пустой текст условия")

            if (
                usage_mode == TaskUsageMode.MOCK_EXAM
                and payload["part"] != _expected_part(subject, payload["task_number"])
            ):
                payload["part"] = _expected_part(subject, payload["task_number"])

            created = await create_practice_task(
                session,
                subject=subject,
                topic=payload["topic"],
                task_number=payload["task_number"],
                text=payload["text"],
                part=payload["part"],
                usage_mode=usage_mode,
                answer=payload["answer"],
                solution_text=payload["solution_text"],
            )
            imported.append(created)
        except ValueError as exc:
            errors.append(
                {
                    "task_number": label,
                    "line": draft.source_line,
                    "message": str(exc),
                }
            )

    return {
        "imported_count": len(imported),
        "failed_count": len(errors),
        "total_parsed": len(drafts),
        "tasks": imported,
        "errors": errors,
    }
