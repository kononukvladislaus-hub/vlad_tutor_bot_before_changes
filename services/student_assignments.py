"""Список назначенных работ и прохождение домашних заданий."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from database import (
    MockExamAssignment,
    MockExamAssignmentStatus,
    PracticeMode,
    PracticeSession,
    PracticeSessionStatus,
    SourceType,
    WorkAssignment,
    WorkAssignmentStatus,
    WorkTemplateType,
    get_user_by_telegram_id,
)
from services.assignments import serialize_assignment
from services.practice_tasks_student import (
    get_assignment_attempt_stats,
    get_practice_tasks_by_ids,
    list_practice_tasks,
    serialize_practice_task_for_student,
)


def _status_label(status: str) -> str:
    labels = {
        "assigned": "Назначено",
        "in_progress": "В процессе",
        "submitted": "Сдано",
        "completed": "Проверено",
        "cancelled": "Отменено",
    }
    return labels.get(status, status)


async def _get_mock_exam_for_work_assignment(
    session: AsyncSession,
    work_assignment_id: int,
) -> MockExamAssignment | None:
    result = await session.execute(
        select(MockExamAssignment)
        .options(selectinload(MockExamAssignment.work_template))
        .where(MockExamAssignment.work_assignment_id == work_assignment_id)
        .order_by(MockExamAssignment.created_at.desc())
    )
    return result.scalar_one_or_none()


async def _serialize_work_assignment(
    session: AsyncSession,
    assignment: WorkAssignment,
) -> dict[str, Any]:
    template = assignment.work_template
    tasks_json = template.tasks_json or {}
    task_ids = [int(item) for item in tasks_json.get("task_ids", [])]
    progress = await get_assignment_attempt_stats(
        session,
        work_assignment_id=assignment.id,
        user_id=assignment.student_id,
        task_ids=task_ids,
    )

    item: dict[str, Any] = {
        "work_assignment_id": assignment.id,
        "assignment_type": template.type.value,
        "title": template.title,
        "subject": template.subject.value,
        "status": assignment.status.value,
        "status_label": _status_label(assignment.status.value),
        "deadline": assignment.deadline.isoformat() if assignment.deadline else None,
        "note": assignment.note,
        "created_at": assignment.created_at.isoformat() if assignment.created_at else None,
        "task_count": len(task_ids) if template.type == WorkTemplateType.HOMEWORK else 0,
        "progress": progress,
        "session_id": assignment.session_id,
        "can_open": assignment.status
        not in {WorkAssignmentStatus.CANCELLED, WorkAssignmentStatus.COMPLETED},
        "can_submit": assignment.status == WorkAssignmentStatus.IN_PROGRESS,
    }

    if template.type == WorkTemplateType.MOCK_EXAM:
        mock = await _get_mock_exam_for_work_assignment(session, assignment.id)
        if mock is not None:
            mock_data = serialize_assignment(mock)
            item.update(
                {
                    "mock_exam_assignment_id": mock.id,
                    "book_author": mock_data["book_author"],
                    "book_year": mock_data["book_year"],
                    "variant_number": mock_data["variant_number"],
                    "label": mock_data["label"],
                    "can_start_mock_exam": mock_data["can_start_mock_exam"],
                    "can_continue_mock_exam": mock_data["can_continue_mock_exam"],
                }
            )
        else:
            item.update(
                {
                    "book_author": tasks_json.get("book_author"),
                    "book_year": tasks_json.get("book_year"),
                    "variant_number": tasks_json.get("variant_number"),
                    "label": template.title,
                    "can_start_mock_exam": assignment.status == WorkAssignmentStatus.ASSIGNED,
                    "can_continue_mock_exam": assignment.status == WorkAssignmentStatus.IN_PROGRESS,
                }
            )
    return item


async def list_student_assignments(
    session: AsyncSession,
    telegram_id: int,
    *,
    include_completed: bool = False,
) -> list[dict[str, Any]]:
    user = await get_user_by_telegram_id(session, telegram_id)
    if user is None:
        return []

    statuses = [
        WorkAssignmentStatus.ASSIGNED,
        WorkAssignmentStatus.IN_PROGRESS,
        WorkAssignmentStatus.SUBMITTED,
    ]
    if include_completed:
        statuses.append(WorkAssignmentStatus.COMPLETED)

    work_result = await session.execute(
        select(WorkAssignment)
        .options(selectinload(WorkAssignment.work_template))
        .where(
            WorkAssignment.student_id == user.id,
            WorkAssignment.status.in_(statuses),
        )
        .order_by(WorkAssignment.created_at.desc())
    )
    items = [
        await _serialize_work_assignment(session, assignment)
        for assignment in work_result.scalars().all()
    ]

    mock_statuses = [
        MockExamAssignmentStatus.ASSIGNED,
        MockExamAssignmentStatus.IN_PROGRESS,
        MockExamAssignmentStatus.SUBMITTED,
    ]
    if include_completed:
        mock_statuses.append(MockExamAssignmentStatus.COMPLETED)

    mock_result = await session.execute(
        select(MockExamAssignment)
        .options(selectinload(MockExamAssignment.work_template))
        .where(
            MockExamAssignment.student_id == user.id,
            MockExamAssignment.work_assignment_id.is_(None),
            MockExamAssignment.status.in_(mock_statuses),
        )
        .order_by(MockExamAssignment.created_at.desc())
    )
    for mock in mock_result.scalars().all():
        mock_data = serialize_assignment(mock)
        items.append(
            {
                "work_assignment_id": None,
                "assignment_type": "mock_exam",
                "mock_exam_assignment_id": mock.id,
                "title": mock_data.get("work_template_title") or mock_data["label"],
                "subject": mock_data["subject"],
                "status": mock_data["status"],
                "status_label": _status_label(mock_data["status"]),
                "deadline": None,
                "note": mock_data.get("note"),
                "created_at": mock_data.get("created_at"),
                "task_count": 0,
                "progress": {"answered": 0, "total": 0, "correct": 0},
                "session_id": mock_data.get("session_id"),
                "book_author": mock_data["book_author"],
                "book_year": mock_data["book_year"],
                "variant_number": mock_data["variant_number"],
                "label": mock_data["label"],
                "can_start_mock_exam": mock_data["can_start_mock_exam"],
                "can_continue_mock_exam": mock_data["can_continue_mock_exam"],
                "can_open": mock_data["can_start_mock_exam"] or mock_data["can_continue_mock_exam"],
                "can_submit": False,
            }
        )

    items.sort(key=lambda row: row.get("created_at") or "", reverse=True)
    return items


async def get_student_assignment_detail(
    session: AsyncSession,
    telegram_id: int,
    work_assignment_id: int,
) -> dict[str, Any] | None:
    user = await get_user_by_telegram_id(session, telegram_id)
    if user is None:
        return None

    result = await session.execute(
        select(WorkAssignment)
        .options(selectinload(WorkAssignment.work_template))
        .where(
            WorkAssignment.id == work_assignment_id,
            WorkAssignment.student_id == user.id,
        )
    )
    assignment = result.scalar_one_or_none()
    if assignment is None:
        return None

    payload = await _serialize_work_assignment(session, assignment)
    template = assignment.work_template
    if template.type != WorkTemplateType.HOMEWORK:
        return payload

    task_ids = [int(item) for item in (template.tasks_json or {}).get("task_ids", [])]
    payload["tasks"] = await list_practice_tasks(session, task_ids=task_ids)
    return payload


async def start_homework_assignment(
    session: AsyncSession,
    telegram_id: int,
    work_assignment_id: int,
) -> dict[str, Any]:
    user = await get_user_by_telegram_id(session, telegram_id)
    if user is None:
        raise ValueError("User not found")

    result = await session.execute(
        select(WorkAssignment)
        .options(selectinload(WorkAssignment.work_template))
        .where(
            WorkAssignment.id == work_assignment_id,
            WorkAssignment.student_id == user.id,
        )
    )
    assignment = result.scalar_one_or_none()
    if assignment is None:
        raise ValueError("Assignment not found")

    template = assignment.work_template
    if template.type != WorkTemplateType.HOMEWORK:
        raise ValueError("Only homework assignments can be started here")

    if assignment.status == WorkAssignmentStatus.CANCELLED:
        raise ValueError("Assignment is cancelled")
    if assignment.status in {
        WorkAssignmentStatus.SUBMITTED,
        WorkAssignmentStatus.COMPLETED,
    }:
        raise ValueError("Assignment is already submitted")

    if assignment.session_id is None:
        practice_session = PracticeSession(
            user_id=user.id,
            mode=PracticeMode.DRILL,
            subject=template.subject,
            source_type=SourceType.AUTHOR,
            status=PracticeSessionStatus.IN_PROGRESS,
        )
        session.add(practice_session)
        await session.flush()
        assignment.session_id = practice_session.id
        assignment.status = WorkAssignmentStatus.IN_PROGRESS
        await session.commit()
        await session.refresh(assignment)
        await session.refresh(practice_session)
    elif assignment.status == WorkAssignmentStatus.ASSIGNED:
        assignment.status = WorkAssignmentStatus.IN_PROGRESS
        await session.commit()
        await session.refresh(assignment)

    return await get_student_assignment_detail(session, telegram_id, work_assignment_id) or {}


async def submit_homework_assignment(
    session: AsyncSession,
    telegram_id: int,
    work_assignment_id: int,
) -> dict[str, Any]:
    user = await get_user_by_telegram_id(session, telegram_id)
    if user is None:
        raise ValueError("User not found")

    result = await session.execute(
        select(WorkAssignment)
        .options(selectinload(WorkAssignment.work_template))
        .where(
            WorkAssignment.id == work_assignment_id,
            WorkAssignment.student_id == user.id,
        )
    )
    assignment = result.scalar_one_or_none()
    if assignment is None:
        raise ValueError("Assignment not found")

    template = assignment.work_template
    if template.type != WorkTemplateType.HOMEWORK:
        raise ValueError("Only homework assignments can be submitted here")

    if assignment.status not in {
        WorkAssignmentStatus.IN_PROGRESS,
        WorkAssignmentStatus.ASSIGNED,
    }:
        raise ValueError("Assignment cannot be submitted")

    task_ids = [int(item) for item in (template.tasks_json or {}).get("task_ids", [])]
    progress = await get_assignment_attempt_stats(
        session,
        work_assignment_id=assignment.id,
        user_id=user.id,
        task_ids=task_ids,
    )
    if progress["answered"] < progress["total"]:
        raise ValueError("Answer all tasks before submitting homework")

    assignment.status = WorkAssignmentStatus.SUBMITTED
    if assignment.session_id is not None:
        practice_session = await session.get(PracticeSession, assignment.session_id)
        if practice_session is not None:
            practice_session.status = PracticeSessionStatus.COMPLETED

    await session.commit()
    await session.refresh(assignment)

    payload = await _serialize_work_assignment(session, assignment)
    payload["tasks"] = [
        serialize_practice_task_for_student(task)
        for task in await get_practice_tasks_by_ids(session, task_ids)
    ]
    return payload
