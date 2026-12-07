"""Шаблоны работ (ДЗ и пробники)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from database import (
    BookAuthor,
    TaskSubject,
    WorkTemplate,
    WorkTemplateType,
)


def normalize_tasks_json(payload: dict[str, Any] | None) -> dict[str, Any]:
    data = dict(payload or {})
    task_ids = data.get("task_ids", [])
    if not isinstance(task_ids, list):
        raise ValueError("task_ids must be a list")
    data["task_ids"] = [int(item) for item in task_ids]
    return data


def validate_template_payload(
    *,
    template_type: WorkTemplateType,
    subject: TaskSubject,
    tasks_json: dict[str, Any],
) -> dict[str, Any]:
    data = normalize_tasks_json(tasks_json)

    if template_type == WorkTemplateType.HOMEWORK:
        if not data["task_ids"]:
            raise ValueError("Homework template must include at least one task_id")
        return data

    book_author = data.get("book_author")
    book_year = data.get("book_year")
    variant_number = data.get("variant_number")
    if not book_author or book_year is None or variant_number is None:
        raise ValueError(
            "Mock exam template requires book_author, book_year and variant_number",
        )

    try:
        data["book_author"] = BookAuthor(str(book_author)).value
    except ValueError as exc:
        raise ValueError("Invalid book_author") from exc
    data["book_year"] = int(book_year)
    data["variant_number"] = int(variant_number)
    return data


def serialize_work_template(template: WorkTemplate) -> dict[str, Any]:
    tasks_json = template.tasks_json or {}
    task_ids = tasks_json.get("task_ids", [])
    label = template.title
    if template.type == WorkTemplateType.MOCK_EXAM:
        author = tasks_json.get("book_author", "—")
        year = tasks_json.get("book_year", "—")
        variant = tasks_json.get("variant_number", "—")
        label = f"{template.title} · {author} {year} вар.{variant}"

    return {
        "template_id": template.id,
        "title": template.title,
        "subject": template.subject.value,
        "type": template.type.value,
        "tasks_json": tasks_json,
        "task_count": len(task_ids),
        "description": template.description,
        "label": label,
        "created_at": template.created_at.isoformat() if template.created_at else None,
    }


async def create_work_template(
    session: AsyncSession,
    *,
    title: str,
    subject: TaskSubject,
    template_type: WorkTemplateType,
    tasks_json: dict[str, Any],
    description: str | None = None,
    created_by_id: int | None = None,
) -> dict[str, Any]:
    title_clean = title.strip()
    if not title_clean:
        raise ValueError("title is required")

    normalized = validate_template_payload(
        template_type=template_type,
        subject=subject,
        tasks_json=tasks_json,
    )

    template = WorkTemplate(
        title=title_clean,
        subject=subject,
        type=template_type,
        tasks_json=normalized,
        description=(description or "").strip() or None,
        created_by_id=created_by_id,
    )
    session.add(template)
    await session.commit()
    await session.refresh(template)
    return serialize_work_template(template)


async def list_work_templates(
    session: AsyncSession,
    *,
    subject: TaskSubject | None = None,
    template_type: WorkTemplateType | None = None,
) -> list[dict[str, Any]]:
    query = select(WorkTemplate).order_by(
        WorkTemplate.created_at.desc(),
        WorkTemplate.id.desc(),
    )
    if subject is not None:
        query = query.where(WorkTemplate.subject == subject)
    if template_type is not None:
        query = query.where(WorkTemplate.type == template_type)

    result = await session.execute(query)
    return [serialize_work_template(item) for item in result.scalars().all()]


async def get_work_template(
    session: AsyncSession,
    template_id: int,
) -> WorkTemplate | None:
    result = await session.execute(
        select(WorkTemplate)
        .options(selectinload(WorkTemplate.created_by))
        .where(WorkTemplate.id == template_id)
    )
    return result.scalar_one_or_none()


async def delete_work_template(session: AsyncSession, template_id: int) -> dict[str, Any] | None:
    template = await get_work_template(session, template_id)
    if template is None:
        return None

    payload = serialize_work_template(template)
    await session.delete(template)
    await session.commit()
    return payload
