"""Агрегированная аналитика для админ-панели преподавателя."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import (
    BookTask,
    BookTaskAttempt,
    MockExamAssignment,
    MockExamAssignmentStatus,
    Task,
    TaskAttempt,
    Topic,
    User,
    WorkAssignment,
    WorkAssignmentStatus,
    WorkTemplate,
    WorkTemplateType,
)
from services.stats import get_daily_activity, get_drill_stats, get_mock_exam_history
from services.student_groups import get_student_group


def _student_label(user: User | None) -> str:
    if user is None:
        return "Неизвестный ученик"
    name = " ".join(part for part in [user.first_name, user.last_name] if part).strip()
    if name:
        return name
    if user.username:
        return f"@{user.username}"
    return str(user.telegram_id)


def _completion_rate(completed: int, total: int) -> int:
    if total <= 0:
        return 0
    return round((completed / total) * 100)


async def _collect_weak_topics(
    session: AsyncSession,
    student_ids: list[int],
    *,
    limit: int = 8,
) -> list[dict[str, Any]]:
    if not student_ids:
        return []

    topic_errors: dict[str, dict[str, int]] = defaultdict(
        lambda: {"errors": 0, "attempts": 0},
    )

    fipi_query = (
        select(Topic.name, TaskAttempt.is_correct)
        .join(Task, Task.id == TaskAttempt.task_id)
        .join(Topic, Topic.id == Task.topic_id)
        .where(
            TaskAttempt.user_id.in_(student_ids),
            TaskAttempt.is_correct.is_not(None),
        )
    )
    fipi_result = await session.execute(fipi_query)
    for topic_name, is_correct in fipi_result.all():
        bucket = topic_errors[topic_name or "FIPI"]
        bucket["attempts"] += 1
        if not is_correct:
            bucket["errors"] += 1

    book_query = (
        select(BookTask.subject, BookTask.task_number, BookTaskAttempt.is_correct)
        .join(BookTask, BookTask.id == BookTaskAttempt.book_task_id)
        .where(
            BookTaskAttempt.user_id.in_(student_ids),
            BookTaskAttempt.is_correct.is_not(None),
        )
    )
    book_result = await session.execute(book_query)
    for subject, task_number, is_correct in book_result.all():
        label = f"{subject.value} · задание {task_number}"
        bucket = topic_errors[label]
        bucket["attempts"] += 1
        if not is_correct:
            bucket["errors"] += 1

    ranked = sorted(
        topic_errors.items(),
        key=lambda item: (item[1]["errors"], item[1]["attempts"]),
        reverse=True,
    )

    weak_topics: list[dict[str, Any]] = []
    for topic, stats in ranked:
        if stats["errors"] <= 0:
            continue
        weak_topics.append(
            {
                "topic": topic,
                "errors": stats["errors"],
                "attempts": stats["attempts"],
                "error_rate_percent": _completion_rate(stats["errors"], stats["attempts"]),
            }
        )
        if len(weak_topics) >= limit:
            break

    return weak_topics


async def _student_metrics(
    session: AsyncSession,
    user: User,
) -> dict[str, Any]:
    drill = await get_drill_stats(session, user.telegram_id)
    mock_history = await get_mock_exam_history(session, user.telegram_id, limit=10)

    test_scores = [
        item["test_score"]
        for item in mock_history
        if item.get("test_score") is not None
    ]
    avg_test_score = round(sum(test_scores) / len(test_scores), 1) if test_scores else None

    hw_total = hw_completed = 0
    hw_result = await session.execute(
        select(WorkAssignment, WorkTemplate)
        .join(WorkTemplate, WorkTemplate.id == WorkAssignment.work_template_id)
        .where(
            WorkAssignment.student_id == user.id,
            WorkTemplate.type == WorkTemplateType.HOMEWORK,
            WorkAssignment.status != WorkAssignmentStatus.CANCELLED,
        )
    )
    for assignment, template in hw_result.all():
        hw_total += 1
        if assignment.status in {
            WorkAssignmentStatus.SUBMITTED,
            WorkAssignmentStatus.COMPLETED,
        }:
            hw_completed += 1

    mock_total = mock_completed = 0
    mock_result = await session.execute(
        select(MockExamAssignment).where(
            MockExamAssignment.student_id == user.id,
            MockExamAssignment.status != MockExamAssignmentStatus.CANCELLED,
        )
    )
    for assignment in mock_result.scalars().all():
        mock_total += 1
        if assignment.status == MockExamAssignmentStatus.COMPLETED:
            mock_completed += 1

    weak_topics = await _collect_weak_topics(session, [user.id], limit=5)

    return {
        "student_id": user.id,
        "student_telegram_id": user.telegram_id,
        "display_name": _student_label(user),
        "drill_accuracy_percent": drill["accuracy_percent"],
        "drill_total_solved": drill["total_solved"],
        "average_test_score": avg_test_score,
        "mock_exams_count": len(mock_history),
        "homework_completion_percent": _completion_rate(hw_completed, hw_total),
        "mock_exam_completion_percent": _completion_rate(mock_completed, mock_total),
        "homework_assigned": hw_total,
        "homework_completed": hw_completed,
        "mock_exam_assigned": mock_total,
        "mock_exam_completed": mock_completed,
        "weak_topics": weak_topics,
        "recent_mock_exams": mock_history[:5],
    }


async def get_group_analytics(
    session: AsyncSession,
    group_id: int,
) -> dict[str, Any] | None:
    group = await get_student_group(session, group_id)
    if group is None:
        return None

    student_ids = [member.student_id for member in group.members if member.student]
    students = [member.student for member in group.members if member.student]

    student_rows: list[dict[str, Any]] = []
    test_scores: list[float] = []
    hw_assigned = hw_completed = 0
    mock_assigned = mock_completed = 0

    for user in students:
        row = await _student_metrics(session, user)
        student_rows.append(row)
        if row["average_test_score"] is not None:
            test_scores.append(row["average_test_score"])
        hw_assigned += row["homework_assigned"]
        hw_completed += row["homework_completed"]
        mock_assigned += row["mock_exam_assigned"]
        mock_completed += row["mock_exam_completed"]

    weak_topics = await _collect_weak_topics(session, student_ids)

    recent_work: list[dict[str, Any]] = []
    work_result = await session.execute(
        select(WorkAssignment, WorkTemplate, User)
        .join(WorkTemplate, WorkTemplate.id == WorkAssignment.work_template_id)
        .join(User, User.id == WorkAssignment.student_id)
        .where(
            WorkAssignment.group_id == group_id,
            WorkAssignment.status != WorkAssignmentStatus.CANCELLED,
        )
        .order_by(WorkAssignment.created_at.desc())
        .limit(20)
    )
    for assignment, template, user in work_result.all():
        recent_work.append(
            {
                "assignment_id": assignment.id,
                "student_id": user.id,
                "student_display_name": _student_label(user),
                "template_title": template.title,
                "template_type": template.type.value,
                "status": assignment.status.value,
                "created_at": assignment.created_at.isoformat()
                if assignment.created_at
                else None,
            }
        )

    return {
        "group_id": group.id,
        "group_name": group.name,
        "description": group.description,
        "member_count": len(students),
        "average_test_score": round(sum(test_scores) / len(test_scores), 1)
        if test_scores
        else None,
        "homework_completion_percent": _completion_rate(hw_completed, hw_assigned),
        "mock_exam_completion_percent": _completion_rate(mock_completed, mock_assigned),
        "homework_assigned_total": hw_assigned,
        "homework_completed_total": hw_completed,
        "mock_exam_assigned_total": mock_assigned,
        "mock_exam_completed_total": mock_completed,
        "weak_topics": weak_topics,
        "students": student_rows,
        "recent_assignments": recent_work,
    }


async def get_student_analytics(
    session: AsyncSession,
    student_id: int,
) -> dict[str, Any] | None:
    result = await session.execute(select(User).where(User.id == student_id))
    user = result.scalar_one_or_none()
    if user is None:
        return None

    profile = await _student_metrics(session, user)
    mock_history = await get_mock_exam_history(session, user.telegram_id, limit=30)
    daily = await get_daily_activity(session, user.telegram_id, days=14)

    work_items: list[dict[str, Any]] = []
    work_result = await session.execute(
        select(WorkAssignment, WorkTemplate)
        .join(WorkTemplate, WorkTemplate.id == WorkAssignment.work_template_id)
        .where(
            WorkAssignment.student_id == user.id,
            WorkAssignment.status != WorkAssignmentStatus.CANCELLED,
        )
        .order_by(WorkAssignment.created_at.desc())
        .limit(30)
    )
    for assignment, template in work_result.all():
        work_items.append(
            {
                "work_assignment_id": assignment.id,
                "template_id": template.id,
                "template_title": template.title,
                "template_type": template.type.value,
                "subject": template.subject.value,
                "status": assignment.status.value,
                "note": assignment.note,
                "created_at": assignment.created_at.isoformat()
                if assignment.created_at
                else None,
            }
        )

    mock_assignments: list[dict[str, Any]] = []
    mock_result = await session.execute(
        select(MockExamAssignment)
        .where(
            MockExamAssignment.student_id == user.id,
            MockExamAssignment.status != MockExamAssignmentStatus.CANCELLED,
        )
        .order_by(MockExamAssignment.created_at.desc())
        .limit(30)
    )
    for item in mock_result.scalars().all():
        mock_assignments.append(
            {
                "assignment_id": item.id,
                "subject": item.subject.value,
                "book_author": item.book_author.value,
                "book_year": item.book_year,
                "variant_number": item.variant_number,
                "status": item.status.value,
                "session_id": item.session_id,
                "created_at": item.created_at.isoformat() if item.created_at else None,
            }
        )

    score_timeline = [
        {
            "date": item["finished_at"] or item["started_at"],
            "test_score": item["test_score"],
            "test_score_max": item["test_score_max"],
            "label": item["label"],
            "subject": item["subject"],
        }
        for item in mock_history
        if item.get("test_score") is not None
    ]

    subject_stats: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"sessions": 0, "test_scores": [], "part1_correct": 0, "part1_total": 0},
    )
    for item in mock_history:
        bucket = subject_stats[item["subject"]]
        bucket["sessions"] += 1
        if item.get("test_score") is not None:
            bucket["test_scores"].append(item["test_score"])
        bucket["part1_correct"] += item.get("part1_correct") or 0
        bucket["part1_total"] += item.get("part1_total") or 0

    subjects = []
    for subject, bucket in subject_stats.items():
        scores = bucket["test_scores"]
        subjects.append(
            {
                "subject": subject,
                "sessions": bucket["sessions"],
                "average_test_score": round(sum(scores) / len(scores), 1) if scores else None,
                "part1_accuracy_percent": _completion_rate(
                    bucket["part1_correct"],
                    bucket["part1_total"],
                ),
            }
        )

    incorrect_samples: list[dict[str, Any]] = []
    attempts_query = (
        select(BookTaskAttempt, BookTask)
        .join(BookTask, BookTask.id == BookTaskAttempt.book_task_id)
        .where(
            BookTaskAttempt.user_id == user.id,
            BookTaskAttempt.is_correct.is_(False),
        )
        .order_by(BookTaskAttempt.created_at.desc())
        .limit(15)
    )
    attempts_result = await session.execute(attempts_query)
    for attempt, book_task in attempts_result.all():
        incorrect_samples.append(
            {
                "source": "book",
                "subject": book_task.subject.value,
                "task_number": book_task.task_number,
                "user_answer": attempt.user_answer,
                "created_at": attempt.created_at.isoformat() if attempt.created_at else None,
            }
        )

    return {
        **profile,
        "daily_activity": daily,
        "mock_exam_history": mock_history,
        "work_assignments": work_items,
        "mock_exam_assignments": mock_assignments,
        "score_timeline": score_timeline,
        "subjects": subjects,
        "recent_errors": incorrect_samples,
    }
