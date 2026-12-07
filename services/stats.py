"""Агрегация статистики из попыток и сессий в bot.db."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from database import (
    BookTaskAttempt,
    PracticeMode,
    PracticeSession,
    PracticeSessionStatus,
    PracticeTaskAttempt,
    TaskAttempt,
    get_user_by_telegram_id,
)


def _utc_today() -> date:
    return datetime.now(timezone.utc).date()


def _mode_aliases(*modes: PracticeMode) -> list[str]:
    """SQLAlchemy Enum(native_enum=False) мог писать и value («drill»), и name («DRILL»)."""
    aliases: list[str] = []
    for mode in modes:
        aliases.extend([mode.value, mode.name, mode.value.upper(), mode.name.lower()])
    # unique, preserve order
    seen: set[str] = set()
    out: list[str] = []
    for item in aliases:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _drill_attempt_filter(column):
    return or_(
        column.in_(_mode_aliases(PracticeMode.DRILL)),
        column.is_(None),
    )


def _mock_exam_attempt_filter(column):
    return column.in_(_mode_aliases(PracticeMode.MOCK_EXAM))


async def _resolve_user_id(session: AsyncSession, telegram_id: int) -> int | None:
    user = await get_user_by_telegram_id(session, telegram_id)
    return user.id if user else None


def _owner_clause(model, *, user_id: int | None, telegram_id: int):
    """Прогресс ищем и по user_id, и по telegram_id (legacy / смена auth)."""
    clauses = [model.telegram_id == telegram_id]
    if user_id is not None:
        clauses.append(model.user_id == user_id)
    return or_(*clauses)


def _attempt_models() -> tuple[type, ...]:
    # FIPI (TaskAttempt), сборники (BookTaskAttempt), авторские ДЗ (PracticeTaskAttempt)
    return (TaskAttempt, BookTaskAttempt, PracticeTaskAttempt)


async def _count_attempts(
    session: AsyncSession,
    *,
    user_id: int | None,
    telegram_id: int,
    practice_mode: PracticeMode | None = None,
) -> tuple[int, int, int]:
    """Returns (total, correct, incorrect) for auto-checked attempts only."""
    total = correct = incorrect = 0

    for model in _attempt_models():
        query: Select = select(model.id, model.is_correct).where(
            _owner_clause(model, user_id=user_id, telegram_id=telegram_id),
        )
        if practice_mode == PracticeMode.DRILL:
            query = query.where(_drill_attempt_filter(model.practice_mode))
        elif practice_mode == PracticeMode.MOCK_EXAM:
            query = query.where(_mock_exam_attempt_filter(model.practice_mode))

        result = await session.execute(query)
        seen_ids: set[int] = set()
        for attempt_id, is_correct in result.all():
            if attempt_id in seen_ids:
                continue
            seen_ids.add(attempt_id)
            if is_correct is None:
                continue
            total += 1
            if is_correct:
                correct += 1
            else:
                incorrect += 1

    return total, correct, incorrect


def _compute_streak(active_dates: set[date]) -> int:
    if not active_dates:
        return 0

    today = _utc_today()
    cursor = today if today in active_dates else today - timedelta(days=1)
    if cursor not in active_dates:
        return 0

    streak = 0
    while cursor in active_dates:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


async def _collect_active_dates(
    session: AsyncSession,
    *,
    user_id: int | None,
    telegram_id: int,
    practice_mode: PracticeMode | None = PracticeMode.DRILL,
) -> set[date]:
    dates: set[date] = set()

    for model in _attempt_models():
        query = select(model.created_at).where(
            _owner_clause(model, user_id=user_id, telegram_id=telegram_id),
        )
        if practice_mode == PracticeMode.DRILL:
            query = query.where(_drill_attempt_filter(model.practice_mode))
        elif practice_mode == PracticeMode.MOCK_EXAM:
            query = query.where(_mock_exam_attempt_filter(model.practice_mode))

        result = await session.execute(query)
        for (created_at,) in result.all():
            if created_at is None:
                continue
            day = created_at.date() if hasattr(created_at, "date") else created_at
            dates.add(day)

    return dates


async def get_drill_stats(session: AsyncSession, telegram_id: int) -> dict[str, Any]:
    user_id = await _resolve_user_id(session, telegram_id)
    total, correct, _incorrect = await _count_attempts(
        session,
        user_id=user_id,
        telegram_id=telegram_id,
        practice_mode=PracticeMode.DRILL,
    )
    active_dates = await _collect_active_dates(
        session,
        user_id=user_id,
        telegram_id=telegram_id,
        practice_mode=PracticeMode.DRILL,
    )
    streak = _compute_streak(active_dates)

    return {
        "total_solved": total,
        "total_correct": correct,
        "accuracy_percent": round((correct / total) * 100) if total else 0,
        "streak_days": streak,
    }


async def get_lifetime_solved_count(session: AsyncSession, telegram_id: int) -> int:
    """Число автопроверенных заданий за всё время (drill + mock_exam и др.)."""
    user_id = await _resolve_user_id(session, telegram_id)
    total, _correct, _incorrect = await _count_attempts(
        session,
        user_id=user_id,
        telegram_id=telegram_id,
        practice_mode=None,
    )
    return int(total)


async def get_daily_activity(
    session: AsyncSession,
    telegram_id: int,
    *,
    days: int = 7,
    practice_mode: PracticeMode = PracticeMode.DRILL,
) -> list[dict[str, Any]]:
    user_id = await _resolve_user_id(session, telegram_id)
    today = _utc_today()
    start = today - timedelta(days=days - 1)
    buckets: dict[date, dict[str, int]] = {
        start + timedelta(days=offset): {"correct": 0, "incorrect": 0}
        for offset in range(days)
    }

    for model in _attempt_models():
        query = (
            select(model.id, model.created_at, model.is_correct)
            .where(_owner_clause(model, user_id=user_id, telegram_id=telegram_id))
            .where(model.created_at >= datetime.combine(start, datetime.min.time()))
        )
        if practice_mode == PracticeMode.DRILL:
            query = query.where(_drill_attempt_filter(model.practice_mode))
        elif practice_mode == PracticeMode.MOCK_EXAM:
            query = query.where(_mock_exam_attempt_filter(model.practice_mode))

        result = await session.execute(query)
        seen_ids: set[int] = set()
        for attempt_id, created_at, is_correct in result.all():
            if attempt_id in seen_ids:
                continue
            seen_ids.add(attempt_id)
            if is_correct is None or created_at is None:
                continue
            day = created_at.date()
            if day not in buckets:
                continue
            if is_correct:
                buckets[day]["correct"] += 1
            else:
                buckets[day]["incorrect"] += 1

    return [
        {
            "date": day.isoformat(),
            "label": day.strftime("%d.%m"),
            "correct": buckets[day]["correct"],
            "incorrect": buckets[day]["incorrect"],
        }
        for day in sorted(buckets)
    ]


async def get_mock_exam_history(
    session: AsyncSession,
    telegram_id: int,
    *,
    limit: int = 20,
) -> list[dict[str, Any]]:
    user_id = await _resolve_user_id(session, telegram_id)
    if user_id is None:
        return []

    query = (
        select(PracticeSession)
        .where(
            PracticeSession.user_id == user_id,
            PracticeSession.mode == PracticeMode.MOCK_EXAM,
            PracticeSession.status != PracticeSessionStatus.CANCELLED,
        )
        .order_by(
            PracticeSession.finished_at.desc().nulls_last(),
            PracticeSession.started_at.desc(),
        )
        .limit(limit)
    )
    result = await session.execute(query)
    sessions = list(result.scalars().all())

    items: list[dict[str, Any]] = []
    for item in sessions:
        label_parts = [item.subject.value]
        if item.book_author is not None:
            label_parts.append(item.book_author.value)
        if item.book_year is not None:
            label_parts.append(str(item.book_year))
        if item.variant_number is not None:
            label_parts.append(f"вар. {item.variant_number}")

        items.append(
            {
                "session_id": item.id,
                "subject": item.subject.value,
                "source_type": item.source_type.value,
                "book_author": item.book_author.value if item.book_author else None,
                "book_year": item.book_year,
                "variant_number": item.variant_number,
                "status": item.status.value,
                "label": " · ".join(label_parts),
                "started_at": item.started_at.isoformat() if item.started_at else None,
                "finished_at": item.finished_at.isoformat() if item.finished_at else None,
                "part1_primary_score": item.part1_primary_score,
                "part1_primary_max": item.part1_primary_max,
                "part1_correct": item.part1_correct,
                "part1_total": item.part1_total,
                "test_score": item.test_score,
                "test_score_max": item.test_score_max,
                "part2_review_status": item.part2_review_status.value,
            }
        )
    return items


async def backfill_attempt_user_ids(session: AsyncSession) -> int:
    """Связывает legacy-попытки с users по telegram_id и чинит рассинхрон user_id."""
    updated = 0
    for model in _attempt_models():
        query = select(model).where(model.telegram_id.is_not(None))
        result = await session.execute(query)
        for attempt in result.scalars().all():
            owner_id = await _resolve_user_id(session, attempt.telegram_id)
            if owner_id is None:
                continue
            if attempt.user_id != owner_id:
                attempt.user_id = owner_id
                updated += 1

    if updated:
        await session.commit()
    return updated
