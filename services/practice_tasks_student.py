"""Студенческий API для авторских задач (practice_tasks)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from database import (
    PracticeMode,
    PracticeSession,
    PracticeSessionStatus,
    PracticeTask,
    PracticeTaskAttempt,
    TaskSubject,
    TaskUsageMode,
    WorkAssignment,
    answers_match,
    get_or_create_user,
    get_user_by_telegram_id,
)


def serialize_practice_task_for_student(task: PracticeTask) -> dict[str, Any]:
    return {
        "id": task.id,
        "subject": task.subject.value,
        "topic": task.topic,
        "number": task.task_number,
        "part": task.part,
        "text": task.text,
        "image_url": task.image_url,
        "source_type": "author",
        "usage_mode": task.usage_mode.value,
        "has_reference_answer": bool((task.answer or "").strip()),
    }


async def list_practice_topics(
    session: AsyncSession,
    subject: TaskSubject,
    *,
    usage_mode: TaskUsageMode = TaskUsageMode.PRACTICE,
) -> list[dict[str, Any]]:
    result = await session.execute(
        select(
            PracticeTask.topic,
            func.count(PracticeTask.id),
        )
        .where(
            PracticeTask.subject == subject,
            PracticeTask.usage_mode == usage_mode,
        )
        .group_by(PracticeTask.topic)
        .order_by(PracticeTask.topic)
    )
    return [
        {
            "topic": topic,
            "task_count": count,
            "subject": subject.value,
        }
        for topic, count in result.all()
    ]


async def list_practice_tasks(
    session: AsyncSession,
    *,
    subject: TaskSubject | None = None,
    topic: str | None = None,
    task_ids: list[int] | None = None,
    usage_mode: TaskUsageMode = TaskUsageMode.PRACTICE,
    limit: int = 100,
    offset: int = 0,
) -> list[dict[str, Any]]:
    query = select(PracticeTask).order_by(
        PracticeTask.task_number,
        PracticeTask.id,
    )

    if task_ids:
        query = query.where(PracticeTask.id.in_(task_ids))
    else:
        query = query.where(PracticeTask.usage_mode == usage_mode)
        if subject is not None:
            query = query.where(PracticeTask.subject == subject)
        if topic:
            query = query.where(PracticeTask.topic == topic.strip())

    query = query.offset(offset).limit(limit)
    result = await session.execute(query)
    tasks = list(result.scalars().all())

    if task_ids:
        order = {task_id: index for index, task_id in enumerate(task_ids)}
        tasks.sort(key=lambda item: order.get(item.id, item.id))

    return [serialize_practice_task_for_student(task) for task in tasks]


async def get_practice_tasks_by_ids(
    session: AsyncSession,
    task_ids: list[int],
) -> list[PracticeTask]:
    if not task_ids:
        return []
    result = await session.execute(
        select(PracticeTask).where(PracticeTask.id.in_(task_ids))
    )
    tasks = list(result.scalars().all())
    order = {task_id: index for index, task_id in enumerate(task_ids)}
    tasks.sort(key=lambda item: order.get(item.id, item.id))
    return tasks


async def submit_practice_task_answer(
    session: AsyncSession,
    *,
    task_id: int,
    user_answer: str,
    telegram_id: int | None = None,
    username: str | None = None,
    first_name: str | None = None,
    last_name: str | None = None,
    session_id: int | None = None,
    work_assignment_id: int | None = None,
    practice_mode: PracticeMode | None = None,
) -> dict[str, Any]:
    trimmed_answer = user_answer.strip()
    if not trimmed_answer:
        raise ValueError("Answer is empty")

    result = await session.execute(
        select(PracticeTask).where(PracticeTask.id == task_id)
    )
    task = result.scalar_one_or_none()
    if task is None:
        raise ValueError("Task not found")

    user_id: int | None = None
    if telegram_id is not None:
        user = await get_or_create_user(
            session,
            telegram_id=telegram_id,
            username=username,
            first_name=first_name,
            last_name=last_name,
        )
        user_id = user.id

    resolved_mode = practice_mode
    if session_id is not None:
        practice_session = await session.get(PracticeSession, session_id)
        if practice_session is None:
            raise ValueError("Session not found")
        if user_id is not None and practice_session.user_id != user_id:
            raise ValueError("Session does not belong to user")
        resolved_mode = practice_session.mode

    if work_assignment_id is not None and user_id is not None:
        assignment = await session.get(WorkAssignment, work_assignment_id)
        if assignment is None:
            raise ValueError("Assignment not found")
        if assignment.student_id != user_id:
            raise ValueError("Assignment does not belong to user")

    has_reference_answer = bool((task.answer or "").strip())
    if has_reference_answer and task.part == 1:
        is_correct = answers_match(trimmed_answer, task.answer)
        feedback = "correct" if is_correct else "incorrect"
        auto_check = True
    else:
        is_correct = None
        feedback = "no_reference"
        auto_check = False

    attempt = PracticeTaskAttempt(
        practice_task_id=task.id,
        telegram_id=telegram_id,
        user_id=user_id,
        session_id=session_id,
        work_assignment_id=work_assignment_id,
        practice_mode=resolved_mode.value if resolved_mode else PracticeMode.DRILL.value,
        user_answer=trimmed_answer,
        is_correct=is_correct,
        auto_check=auto_check,
    )
    session.add(attempt)
    await session.commit()
    await session.refresh(attempt)

    return {
        "feedback": feedback,
        "is_correct": is_correct,
        "auto_check": auto_check,
        "attempt_id": attempt.id,
        "session_id": session_id,
        "work_assignment_id": work_assignment_id,
        "practice_mode": resolved_mode.value if resolved_mode else PracticeMode.DRILL.value,
    }


async def get_assignment_attempt_stats(
    session: AsyncSession,
    *,
    work_assignment_id: int,
    user_id: int,
    task_ids: list[int],
) -> dict[str, int]:
    if not task_ids:
        return {"answered": 0, "total": 0, "correct": 0}

    result = await session.execute(
        select(
            PracticeTaskAttempt.practice_task_id,
            PracticeTaskAttempt.is_correct,
        )
        .where(
            PracticeTaskAttempt.work_assignment_id == work_assignment_id,
            PracticeTaskAttempt.user_id == user_id,
            PracticeTaskAttempt.practice_task_id.in_(task_ids),
        )
        .order_by(PracticeTaskAttempt.created_at.desc())
    )

    latest: dict[int, bool | None] = {}
    for task_id, is_correct in result.all():
        if task_id not in latest:
            latest[task_id] = is_correct

    answered = len(latest)
    correct = sum(1 for value in latest.values() if value is True)
    return {
        "answered": answered,
        "total": len(task_ids),
        "correct": correct,
    }
