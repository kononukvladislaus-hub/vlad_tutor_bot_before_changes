"""Назначение шаблонов работ ученикам и группам."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from database import (
    BookAuthor,
    TaskSubject,
    UserRole,
    WorkAssignment,
    WorkAssignmentStatus,
    WorkTemplateType,
    get_or_create_user,
    get_user_by_telegram_id,
)
from services.assignments import create_mock_exam_assignment
from services.student_groups import get_group_member_telegram_ids
from services.work_templates import get_work_template, serialize_work_template


async def _ensure_student(session: AsyncSession, telegram_id: int):
    from services.subscription import default_subscription_days, extend_subscription

    user = await get_user_by_telegram_id(session, telegram_id)
    if user is None:
        user = await get_or_create_user(session, telegram_id=telegram_id)
    if user.role == UserRole.ADMIN:
        return user
    if user.role != UserRole.STUDENT or user.subscription_until is None:
        user = await extend_subscription(
            session,
            telegram_id=telegram_id,
            days=default_subscription_days(),
        )
    return user


async def assign_work_template(
    session: AsyncSession,
    *,
    template_id: int,
    assigned_by_id: int | None,
    student_telegram_id: int | None = None,
    group_id: int | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    if (student_telegram_id is None) == (group_id is None):
        raise ValueError("Provide either student_telegram_id or group_id")

    template = await get_work_template(session, template_id)
    if template is None:
        raise ValueError("Template not found")

    if group_id is not None:
        telegram_ids = await get_group_member_telegram_ids(session, group_id)
    else:
        telegram_ids = [int(student_telegram_id)]

    created_assignments: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for telegram_id in telegram_ids:
        try:
            item = await _assign_template_to_student(
                session,
                template=template,
                student_telegram_id=telegram_id,
                assigned_by_id=assigned_by_id,
                group_id=group_id,
                note=note,
            )
            created_assignments.append(item)
        except ValueError as exc:
            errors.append(
                {
                    "student_telegram_id": telegram_id,
                    "message": str(exc),
                }
            )

    if not created_assignments and errors:
        raise ValueError(errors[0]["message"])

    return {
        "template": serialize_work_template(template),
        "assigned_count": len(created_assignments),
        "failed_count": len(errors),
        "assignments": created_assignments,
        "errors": errors,
    }


async def _assign_template_to_student(
    session: AsyncSession,
    *,
    template,
    student_telegram_id: int,
    assigned_by_id: int | None,
    group_id: int | None,
    note: str | None,
) -> dict[str, Any]:
    student = await _ensure_student(session, student_telegram_id)
    if student.role != UserRole.STUDENT:
        raise ValueError(f"User {student_telegram_id} is not a student")

    work_assignment = WorkAssignment(
        work_template_id=template.id,
        student_id=student.id,
        assigned_by_id=assigned_by_id,
        group_id=group_id,
        status=WorkAssignmentStatus.ASSIGNED,
        note=(note or "").strip() or None,
        deadline=template.deadline,
    )
    session.add(work_assignment)
    await session.flush()

    result: dict[str, Any] = {
        "work_assignment_id": work_assignment.id,
        "student_telegram_id": student.telegram_id,
        "student_display_name": (
            " ".join(
                part for part in [student.first_name, student.last_name] if part
            ).strip()
            or (f"@{student.username}" if student.username else str(student.telegram_id))
        ),
        "template_id": template.id,
        "template_title": template.title,
        "template_type": template.type.value,
        "subject": template.subject.value,
        "group_id": group_id,
    }

    tasks_json = template.tasks_json or {}

    if template.type == WorkTemplateType.MOCK_EXAM:
        mock_assignment = await create_mock_exam_assignment(
            session,
            student_telegram_id=student_telegram_id,
            subject=TaskSubject(template.subject.value),
            book_author=BookAuthor(tasks_json["book_author"]),
            book_year=int(tasks_json["book_year"]),
            variant_number=int(tasks_json["variant_number"]),
            assigned_by_id=assigned_by_id,
            note=note,
        )
        mock_assignment.work_template_id = template.id
        mock_assignment.group_id = group_id
        mock_assignment.work_assignment_id = work_assignment.id
        await session.commit()
        await session.refresh(mock_assignment)

        from services.assignments import serialize_assignment

        result["mock_exam_assignment"] = serialize_assignment(mock_assignment)
        result["assignment_id"] = mock_assignment.id
    else:
        await session.commit()
        await session.refresh(work_assignment)
        result["assignment_id"] = work_assignment.id
        result["task_ids"] = tasks_json.get("task_ids", [])

    return result
