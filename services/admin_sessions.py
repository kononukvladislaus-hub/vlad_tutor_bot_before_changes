"""Админ-панель: просмотр и проверка пробников."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from database import (
    BookTask,
    BookTaskAttempt,
    Part2ReviewStatus,
    Part2Submission,
    Part2SubmissionStatus,
    PracticeMode,
    PracticeSession,
    PracticeSessionStatus,
    User,
    is_part1_task,
    part2_primary_max,
)
from services.assignments import mark_assignment_completed
from services.answer_keys import get_reference_answer
from services.scoring import compute_test_score, task_primary_points

ReviewFilter = Literal["all", "pending", "reviewed"]

PENDING_REVIEW_STATUSES = {
    Part2ReviewStatus.PENDING,
    Part2ReviewStatus.IN_REVIEW,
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


def _session_label(session: PracticeSession) -> str:
    author = session.book_author.value if session.book_author else "—"
    return (
        f"{session.subject.value} · {author} "
        f"{session.book_year or ''} · вар. {session.variant_number or '—'}"
    ).strip()


def _review_status_key(session: PracticeSession) -> str:
    if session.part2_review_status == Part2ReviewStatus.REVIEWED:
        return "reviewed"
    if session.part2_review_status in PENDING_REVIEW_STATUSES:
        return "pending"
    return "other"


def serialize_admin_session_item(session: PracticeSession, user: User | None) -> dict[str, Any]:
    return {
        "session_id": session.id,
        "student": {
            "telegram_id": user.telegram_id if user else None,
            "username": user.username if user else None,
            "first_name": user.first_name if user else None,
            "last_name": user.last_name if user else None,
            "display_name": _student_label(user),
        },
        "subject": session.subject.value,
        "book_author": session.book_author.value if session.book_author else None,
        "book_year": session.book_year,
        "variant_number": session.variant_number,
        "label": _session_label(session),
        "status": session.status.value,
        "part2_review_status": session.part2_review_status.value,
        "review_status": _review_status_key(session),
        "part1_primary_score": session.part1_primary_score,
        "part1_primary_max": session.part1_primary_max,
        "part1_correct": session.part1_correct,
        "part1_total": session.part1_total,
        "test_score": session.test_score,
        "test_score_max": session.test_score_max,
        "started_at": session.started_at.isoformat() if session.started_at else None,
        "finished_at": session.finished_at.isoformat() if session.finished_at else None,
        "part2_submissions_count": len(session.part2_submissions),
        "part2_pending_count": sum(
            1
            for item in session.part2_submissions
            if item.status == Part2SubmissionStatus.PENDING
        ),
    }


async def list_admin_sessions(
    session: AsyncSession,
    *,
    review_status: ReviewFilter = "all",
) -> list[dict[str, Any]]:
    query = (
        select(PracticeSession)
        .options(
            selectinload(PracticeSession.user),
            selectinload(PracticeSession.part2_submissions),
        )
        .where(
            PracticeSession.mode == PracticeMode.MOCK_EXAM,
            PracticeSession.status == PracticeSessionStatus.COMPLETED,
            PracticeSession.part2_review_status != Part2ReviewStatus.NOT_REQUIRED,
        )
        .order_by(PracticeSession.finished_at.desc(), PracticeSession.id.desc())
    )
    result = await session.execute(query)
    sessions = list(result.scalars().unique().all())

    items = [
        serialize_admin_session_item(item, item.user)
        for item in sessions
    ]

    if review_status == "pending":
        return [item for item in items if item["review_status"] == "pending"]
    if review_status == "reviewed":
        return [item for item in items if item["review_status"] == "reviewed"]
    return items


async def get_admin_session_detail(
    session: AsyncSession,
    session_id: int,
) -> dict[str, Any] | None:
    result = await session.execute(
        select(PracticeSession)
        .options(
            selectinload(PracticeSession.user),
            selectinload(PracticeSession.part2_submissions),
            selectinload(PracticeSession.book_attempts).selectinload(BookTaskAttempt.task),
        )
        .where(PracticeSession.id == session_id)
    )
    practice_session = result.scalar_one_or_none()
    if practice_session is None:
        return None
    if practice_session.mode != PracticeMode.MOCK_EXAM:
        return None

    part1_attempts: list[dict[str, Any]] = []
    for attempt in sorted(
        practice_session.book_attempts,
        key=lambda item: item.task.task_number if item.task else 0,
    ):
        book_task = attempt.task
        if book_task is None:
            continue
        if not is_part1_task(practice_session.subject, book_task.task_number):
            continue
        part1_attempts.append(
            {
                "attempt_id": attempt.id,
                "task_number": book_task.task_number,
                "user_answer": attempt.user_answer,
                "is_correct": attempt.is_correct,
                "auto_check": attempt.auto_check,
                "primary_max": task_primary_points(
                    practice_session.subject,
                    book_task.task_number,
                ),
                "reference_answer": get_reference_answer(
                    subject=practice_session.subject,
                    book_author=practice_session.book_author,
                    book_year=practice_session.book_year,
                    variant_number=practice_session.variant_number,
                    task_number=book_task.task_number,
                    fallback=book_task.answer,
                ),
            }
        )

    part2_submissions = [
        {
            "submission_id": item.id,
            "task_number": item.task_number,
            "answer_text": item.answer_text,
            "attachment_url": item.attachment_url,
            "status": item.status.value,
            "primary_score": item.primary_score,
            "primary_max": item.primary_max,
            "reference_answer": get_reference_answer(
                subject=practice_session.subject,
                book_author=practice_session.book_author,
                book_year=practice_session.book_year,
                variant_number=practice_session.variant_number,
                task_number=item.task_number,
            ),
            "teacher_comment": item.teacher_comment,
            "created_at": item.created_at.isoformat() if item.created_at else None,
            "reviewed_at": item.reviewed_at.isoformat() if item.reviewed_at else None,
        }
        for item in sorted(practice_session.part2_submissions, key=lambda row: row.task_number)
    ]

    base = serialize_admin_session_item(practice_session, practice_session.user)
    base.update(
        {
            "part1_attempts": part1_attempts,
            "part2_submissions": part2_submissions,
            "part2_primary_max": part2_primary_max(practice_session.subject),
        }
    )
    return base


async def score_admin_session(
    session: AsyncSession,
    session_id: int,
    scores: list[dict[str, Any]],
    *,
    notify_student: bool = True,
) -> dict[str, Any]:
    result = await session.execute(
        select(PracticeSession)
        .options(
            selectinload(PracticeSession.user),
            selectinload(PracticeSession.part2_submissions),
        )
        .where(PracticeSession.id == session_id)
    )
    practice_session = result.scalar_one_or_none()
    if practice_session is None:
        raise ValueError("Session not found")

    submissions_by_id = {item.id: item for item in practice_session.part2_submissions}
    if not submissions_by_id:
        raise ValueError("Session has no part 2 submissions")

    scored_ids: set[int] = set()
    for item in scores:
        submission_id = int(item["submission_id"])
        primary_score = int(item["primary_score"])
        if submission_id in scored_ids:
            raise ValueError(f"Duplicate score for submission_id={submission_id}")
        scored_ids.add(submission_id)

        submission = submissions_by_id.get(submission_id)
        if submission is None:
            raise ValueError(f"Submission {submission_id} does not belong to this session")

        primary_max = submission.primary_max or 0
        if primary_score < 0 or primary_score > primary_max:
            raise ValueError(
                f"Score for task {submission.task_number} must be between 0 and {primary_max}",
            )

        submission.primary_score = primary_score
        submission.status = Part2SubmissionStatus.REVIEWED
        submission.reviewed_at = datetime.now(timezone.utc)
        comment = item.get("teacher_comment")
        if comment is not None:
            submission.teacher_comment = str(comment).strip() or None

    missing = set(submissions_by_id) - scored_ids
    if missing:
        raise ValueError("Provide scores for all part 2 submissions")

    part2_primary_total = sum(
        submission.primary_score or 0 for submission in practice_session.part2_submissions
    )
    part1_score = practice_session.part1_primary_score or 0
    test_score = compute_test_score(
        practice_session.subject,
        part1_primary_score=part1_score,
        part2_primary_score=part2_primary_total,
    )

    practice_session.part2_review_status = Part2ReviewStatus.REVIEWED
    practice_session.test_score = float(test_score) if test_score is not None else None

    await session.commit()
    await session.refresh(practice_session)

    await mark_assignment_completed(session, session_id)

    student_telegram_id = (
        practice_session.user.telegram_id if practice_session.user else None
    )

    return {
        "session_id": practice_session.id,
        "part2_review_status": practice_session.part2_review_status.value,
        "test_score": practice_session.test_score,
        "test_score_max": practice_session.test_score_max,
        "part1_primary_score": practice_session.part1_primary_score,
        "part2_primary_score": part2_primary_total,
        "student_telegram_id": student_telegram_id,
        "notify_student": notify_student,
    }
