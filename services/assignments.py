"""Назначение пробников ученикам."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from database import (
    BookAuthor,
    MockExamAssignment,
    MockExamAssignmentStatus,
    TaskSubject,
    User,
    UserRole,
    get_or_create_user,
    get_user_by_telegram_id,
)


class AssignmentNotAllowed(Exception):
    pass


class AssignmentNotFound(Exception):
    pass


ACTIVE_ASSIGNMENT_STATUSES = {
    MockExamAssignmentStatus.ASSIGNED,
    MockExamAssignmentStatus.IN_PROGRESS,
    MockExamAssignmentStatus.SUBMITTED,
}


def _student_label(user: User | None) -> str:
    if user is None:
        return "Неизвестный ученик"
    name = " ".join(part for part in [user.first_name, user.last_name] if part).strip()
    if name:
        return name
    if user.username:
        return f"@{user.username}"
    return str(user.telegram_id)


def serialize_assignment(assignment: MockExamAssignment) -> dict[str, Any]:
    student = assignment.student
    template_title = None
    if assignment.work_template is not None:
        template_title = assignment.work_template.title
    return {
        "assignment_id": assignment.id,
        "student_id": assignment.student_id,
        "student_telegram_id": student.telegram_id if student else None,
        "student_display_name": _student_label(student),
        "subject": assignment.subject.value,
        "book_author": assignment.book_author.value,
        "book_year": assignment.book_year,
        "variant_number": assignment.variant_number,
        "status": assignment.status.value,
        "session_id": assignment.session_id,
        "note": assignment.note,
        "work_template_id": assignment.work_template_id,
        "work_template_title": template_title,
        "group_id": assignment.group_id,
        "work_assignment_id": assignment.work_assignment_id,
        "label": (
            f"{assignment.subject.value} · {assignment.book_author.value} "
            f"{assignment.book_year} · вар. {assignment.variant_number}"
        ),
        "created_at": assignment.created_at.isoformat() if assignment.created_at else None,
        "can_start_mock_exam": assignment.status == MockExamAssignmentStatus.ASSIGNED,
        "can_continue_mock_exam": assignment.status == MockExamAssignmentStatus.IN_PROGRESS,
    }


async def create_mock_exam_assignment(
    session: AsyncSession,
    *,
    student_telegram_id: int,
    subject: TaskSubject,
    book_author: BookAuthor,
    book_year: int,
    variant_number: int,
    assigned_by_id: int | None = None,
    note: str | None = None,
) -> MockExamAssignment:
    student = await get_user_by_telegram_id(session, student_telegram_id)
    if student is None:
        student = await get_or_create_user(session, telegram_id=student_telegram_id)
    if student.role != UserRole.STUDENT:
        raise ValueError("Mock exam assignments are only for students")

    existing = await session.execute(
        select(MockExamAssignment).where(
            MockExamAssignment.student_id == student.id,
            MockExamAssignment.subject == subject,
            MockExamAssignment.book_author == book_author,
            MockExamAssignment.book_year == book_year,
            MockExamAssignment.variant_number == variant_number,
            MockExamAssignment.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise ValueError("This variant is already assigned to the student")

    assignment = MockExamAssignment(
        student_id=student.id,
        assigned_by_id=assigned_by_id,
        subject=subject,
        book_author=book_author,
        book_year=book_year,
        variant_number=variant_number,
        status=MockExamAssignmentStatus.ASSIGNED,
        note=(note or "").strip() or None,
    )
    session.add(assignment)
    await session.commit()
    await session.refresh(assignment)
    return assignment


async def list_student_assignments(
    session: AsyncSession,
    telegram_id: int,
    *,
    include_completed: bool = False,
) -> list[dict[str, Any]]:
    user = await get_user_by_telegram_id(session, telegram_id)
    if user is None:
        return []

    statuses = list(ACTIVE_ASSIGNMENT_STATUSES)
    if include_completed:
        statuses.append(MockExamAssignmentStatus.COMPLETED)

    result = await session.execute(
        select(MockExamAssignment)
        .options(
            selectinload(MockExamAssignment.student),
            selectinload(MockExamAssignment.work_template),
        )
        .where(
            MockExamAssignment.student_id == user.id,
            MockExamAssignment.status.in_(statuses),
        )
        .order_by(MockExamAssignment.created_at.desc())
    )
    return [serialize_assignment(item) for item in result.scalars().all()]


async def list_admin_assignments(
    session: AsyncSession,
    *,
    student_telegram_id: int | None = None,
    status: MockExamAssignmentStatus | None = None,
) -> list[dict[str, Any]]:
    query = (
        select(MockExamAssignment)
        .options(
            selectinload(MockExamAssignment.student),
            selectinload(MockExamAssignment.work_template),
        )
        .order_by(MockExamAssignment.created_at.desc())
    )
    if student_telegram_id is not None:
        user = await get_user_by_telegram_id(session, student_telegram_id)
        if user is None:
            return []
        query = query.where(MockExamAssignment.student_id == user.id)
    if status is not None:
        query = query.where(MockExamAssignment.status == status)

    result = await session.execute(query)
    return [serialize_assignment(item) for item in result.scalars().all()]


async def get_assignment_for_mock_exam(
    session: AsyncSession,
    *,
    student_id: int,
    subject: TaskSubject,
    book_author: BookAuthor,
    book_year: int,
    variant_number: int,
) -> MockExamAssignment:
    result = await session.execute(
        select(MockExamAssignment)
        .where(
            MockExamAssignment.student_id == student_id,
            MockExamAssignment.subject == subject,
            MockExamAssignment.book_author == book_author,
            MockExamAssignment.book_year == book_year,
            MockExamAssignment.variant_number == variant_number,
            MockExamAssignment.status.in_(
                [
                    MockExamAssignmentStatus.ASSIGNED,
                    MockExamAssignmentStatus.IN_PROGRESS,
                ]
            ),
        )
        .order_by(MockExamAssignment.created_at.desc())
    )
    assignment = result.scalar_one_or_none()
    if assignment is None:
        raise AssignmentNotAllowed(
            "This variant was not assigned to you. Contact your tutor to get a mock exam.",
        )
    return assignment


async def bind_assignment_to_session(
    session: AsyncSession,
    assignment: MockExamAssignment,
    session_id: int,
) -> None:
    assignment.session_id = session_id
    assignment.status = MockExamAssignmentStatus.IN_PROGRESS
    await session.commit()
    await session.refresh(assignment)


async def mark_assignment_submitted(
    session: AsyncSession,
    session_id: int,
) -> None:
    result = await session.execute(
        select(MockExamAssignment).where(MockExamAssignment.session_id == session_id)
    )
    assignment = result.scalar_one_or_none()
    if assignment is None:
        return
    assignment.status = MockExamAssignmentStatus.SUBMITTED
    await session.commit()


async def mark_assignment_completed(
    session: AsyncSession,
    session_id: int,
) -> None:
    result = await session.execute(
        select(MockExamAssignment).where(MockExamAssignment.session_id == session_id)
    )
    assignment = result.scalar_one_or_none()
    if assignment is None:
        return
    assignment.status = MockExamAssignmentStatus.COMPLETED
    await session.commit()


async def cancel_assignment(
    session: AsyncSession,
    assignment_id: int,
) -> MockExamAssignment:
    assignment = await session.get(MockExamAssignment, assignment_id)
    if assignment is None:
        raise AssignmentNotFound("Assignment not found")
    if assignment.status in {
        MockExamAssignmentStatus.COMPLETED,
        MockExamAssignmentStatus.CANCELLED,
    }:
        raise ValueError("Assignment cannot be cancelled")
    assignment.status = MockExamAssignmentStatus.CANCELLED
    await session.commit()
    await session.refresh(assignment)
    return assignment
