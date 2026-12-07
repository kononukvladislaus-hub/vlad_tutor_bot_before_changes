"""Сессии практики: пробники и привязка попыток."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from database import (
    BookAuthor,
    BookTask,
    BookTaskAttempt,
    MockExamAssignmentStatus,
    Part2ReviewStatus,
    Part2Submission,
    Part2SubmissionStatus,
    PracticeMode,
    PracticeSession,
    PracticeSessionStatus,
    SourceType,
    TaskSubject,
    get_or_create_user,
    get_user_by_telegram_id,
    is_part1_task,
    part1_primary_max,
    part2_primary_max,
    part2_primary_points,
)
from services.assignments import (
    AssignmentNotAllowed,
    bind_assignment_to_session,
    get_assignment_for_mock_exam,
    mark_assignment_completed,
    mark_assignment_submitted,
)
from services.scoring import compute_test_score, task_primary_points


async def create_mock_exam_session(
    session: AsyncSession,
    *,
    telegram_id: int,
    subject: TaskSubject,
    book_author: BookAuthor,
    book_year: int,
    variant_number: int,
    username: str | None = None,
    first_name: str | None = None,
    last_name: str | None = None,
) -> PracticeSession:
    user = await get_or_create_user(
        session,
        telegram_id=telegram_id,
        username=username,
        first_name=first_name,
        last_name=last_name,
    )

    try:
        assignment = await get_assignment_for_mock_exam(
            session,
            student_id=user.id,
            subject=subject,
            book_author=book_author,
            book_year=book_year,
            variant_number=variant_number,
        )
    except AssignmentNotAllowed as exc:
        raise ValueError(str(exc)) from exc

    if (
        assignment.status == MockExamAssignmentStatus.IN_PROGRESS
        and assignment.session_id is not None
    ):
        existing = await session.get(PracticeSession, assignment.session_id)
        if existing is not None:
            return existing

    practice_session = PracticeSession(
        user_id=user.id,
        mode=PracticeMode.MOCK_EXAM,
        subject=subject,
        source_type=SourceType.BOOK,
        book_author=book_author,
        book_year=book_year,
        variant_number=variant_number,
        status=PracticeSessionStatus.IN_PROGRESS,
        part1_primary_max=part1_primary_max(subject),
        part2_review_status=Part2ReviewStatus.PENDING,
        test_score_max=100,
    )
    session.add(practice_session)
    await session.flush()
    await bind_assignment_to_session(session, assignment, practice_session.id)
    await session.refresh(practice_session)
    return practice_session


async def get_session_for_user(
    session: AsyncSession,
    session_id: int,
    telegram_id: int,
) -> PracticeSession | None:
    user = await get_user_by_telegram_id(session, telegram_id)
    if user is None:
        return None

    practice_session = await session.get(PracticeSession, session_id)
    if practice_session is None or practice_session.user_id != user.id:
        return None
    return practice_session


async def finish_mock_exam_session(
    session: AsyncSession,
    session_id: int,
    telegram_id: int,
) -> dict[str, Any]:
    practice_session = await get_session_for_user(session, session_id, telegram_id)
    if practice_session is None:
        raise ValueError("Session not found")

    if practice_session.status == PracticeSessionStatus.COMPLETED:
        return serialize_session(practice_session)

    attempts_query = await session.execute(
        select(BookTask.task_number, BookTaskAttempt.is_correct)
        .join(BookTask, BookTask.id == BookTaskAttempt.book_task_id)
        .where(
            BookTaskAttempt.session_id == session_id,
            BookTaskAttempt.practice_mode == PracticeMode.MOCK_EXAM.value,
        )
        .order_by(BookTaskAttempt.id.desc())
    )

    part1_correct = 0
    part1_total = 0
    part1_primary_score = 0

    scored_task_numbers: set[int] = set()
    for task_number, is_correct in attempts_query.all():
        if task_number in scored_task_numbers:
            continue
        scored_task_numbers.add(task_number)
        if not is_part1_task(practice_session.subject, task_number) or is_correct is None:
            continue
        part1_total += 1
        if is_correct:
            part1_correct += 1
            part1_primary_score += task_primary_points(
                practice_session.subject,
                task_number,
            )

    practice_session.part1_correct = part1_correct
    practice_session.part1_total = part1_total
    practice_session.part1_primary_score = part1_primary_score
    practice_session.part1_primary_max = part1_primary_max(practice_session.subject)
    practice_session.status = PracticeSessionStatus.COMPLETED
    practice_session.finished_at = datetime.now(timezone.utc)

    part2_pending = await session.execute(
        select(func.count(Part2Submission.id))
        .where(
            Part2Submission.session_id == session_id,
            Part2Submission.status == Part2SubmissionStatus.PENDING,
        )
    )
    pending_count = part2_pending.scalar_one()
    if pending_count:
        practice_session.part2_review_status = Part2ReviewStatus.PENDING
    else:
        practice_session.part2_review_status = Part2ReviewStatus.NOT_REQUIRED
        practice_session.test_score = float(
            compute_test_score(
                practice_session.subject,
                part1_primary_score=part1_primary_score,
                part2_primary_score=0,
            ) or 0
        )

    await session.commit()
    await session.refresh(practice_session)
    return serialize_session(practice_session)


async def submit_part2_solution(
    session: AsyncSession,
    *,
    session_id: int,
    telegram_id: int,
    task_number: int,
    answer_text: str | None = None,
    attachment_url: str | None = None,
    book_task_id: int | None = None,
) -> Part2Submission:
    practice_session = await get_session_for_user(session, session_id, telegram_id)
    if practice_session is None:
        raise ValueError("Session not found")
    if practice_session.mode != PracticeMode.MOCK_EXAM:
        raise ValueError("Part 2 submissions are only allowed in mock exam mode")
    if is_part1_task(practice_session.subject, task_number):
        raise ValueError("Task belongs to part 1 and cannot be submitted for review")

    if not (answer_text or attachment_url):
        raise ValueError("Provide answer_text or attachment_url")

    submission = Part2Submission(
        session_id=session_id,
        book_task_id=book_task_id,
        task_number=task_number,
        answer_text=(answer_text or "").strip() or None,
        attachment_url=attachment_url,
        status=Part2SubmissionStatus.PENDING,
        primary_max=part2_primary_points(practice_session.subject, task_number),
    )
    session.add(submission)
    practice_session.part2_review_status = Part2ReviewStatus.PENDING
    await session.commit()
    await session.refresh(submission)
    return submission


async def submit_session_for_review(
    session: AsyncSession,
    session_id: int,
    telegram_id: int,
) -> PracticeSession:
    practice_session = await get_session_for_user(session, session_id, telegram_id)
    if practice_session is None:
        raise ValueError("Session not found")
    if practice_session.mode != PracticeMode.MOCK_EXAM:
        raise ValueError("Only mock exam sessions can be submitted for review")

    if practice_session.status != PracticeSessionStatus.COMPLETED:
        await finish_mock_exam_session(session, session_id, telegram_id)
        practice_session = await session.get(PracticeSession, session_id)
        if practice_session is None:
            raise ValueError("Session not found")

    practice_session.part2_review_status = Part2ReviewStatus.IN_REVIEW
    await session.commit()
    await session.refresh(practice_session)
    await mark_assignment_submitted(session, session_id)
    return practice_session


async def score_part2_submission(
    session: AsyncSession,
    submission_id: int,
    primary_score: int,
) -> dict[str, Any]:
    submission = await session.get(Part2Submission, submission_id)
    if submission is None:
        raise ValueError("Submission not found")

    primary_max = submission.primary_max or 0
    if primary_score < 0 or primary_score > primary_max:
        raise ValueError(f"Score must be between 0 and {primary_max}")

    submission.primary_score = primary_score
    submission.status = Part2SubmissionStatus.REVIEWED
    submission.reviewed_at = datetime.now(timezone.utc)
    await session.flush()

    practice_session = await session.get(PracticeSession, submission.session_id)
    if practice_session is None:
        raise ValueError("Session not found")

    pending = await session.execute(
        select(func.count(Part2Submission.id)).where(
            Part2Submission.session_id == practice_session.id,
            Part2Submission.status == Part2SubmissionStatus.PENDING,
        )
    )
    pending_count = pending.scalar_one()

    part2_score_result = await session.execute(
        select(func.coalesce(func.sum(Part2Submission.primary_score), 0)).where(
            Part2Submission.session_id == practice_session.id,
            Part2Submission.status == Part2SubmissionStatus.REVIEWED,
        )
    )
    part2_primary_total = int(part2_score_result.scalar_one())

    part1_score = practice_session.part1_primary_score or 0
    test_score = compute_test_score(
        practice_session.subject,
        part1_primary_score=part1_score,
        part2_primary_score=part2_primary_total,
    )

    if pending_count == 0:
        practice_session.part2_review_status = Part2ReviewStatus.REVIEWED
        practice_session.test_score = float(test_score) if test_score is not None else None

    await session.commit()
    await session.refresh(submission)
    if practice_session:
        await session.refresh(practice_session)

    return {
        "submission_id": submission.id,
        "task_number": submission.task_number,
        "primary_score": submission.primary_score,
        "session_id": practice_session.id,
        "part2_review_status": practice_session.part2_review_status.value,
        "test_score": practice_session.test_score,
        "pending_count": pending_count,
    }


def serialize_session(practice_session: PracticeSession) -> dict[str, Any]:
    return {
        "session_id": practice_session.id,
        "mode": practice_session.mode.value,
        "subject": practice_session.subject.value,
        "source_type": practice_session.source_type.value,
        "book_author": (
            practice_session.book_author.value if practice_session.book_author else None
        ),
        "book_year": practice_session.book_year,
        "variant_number": practice_session.variant_number,
        "status": practice_session.status.value,
        "part1_correct": practice_session.part1_correct,
        "part1_total": practice_session.part1_total,
        "part1_primary_score": practice_session.part1_primary_score,
        "part1_primary_max": practice_session.part1_primary_max,
        "part2_primary_max": part2_primary_max(practice_session.subject),
        "test_score": practice_session.test_score,
        "test_score_max": practice_session.test_score_max,
        "part2_review_status": practice_session.part2_review_status.value,
        "started_at": (
            practice_session.started_at.isoformat() if practice_session.started_at else None
        ),
        "finished_at": (
            practice_session.finished_at.isoformat() if practice_session.finished_at else None
        ),
    }
