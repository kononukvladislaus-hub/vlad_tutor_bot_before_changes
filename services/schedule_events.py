"""Расписание занятий и вебинаров."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from database import GroupMember, ScheduleEvent, get_user_by_telegram_id
from services.learning_directions import (
    LearningDirection,
    direction_label,
    normalize_weekly_schedule,
)
from services.student_groups import get_student_group


def _ensure_aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _normalize_subject(subject: str | LearningDirection) -> str:
    if isinstance(subject, LearningDirection):
        return subject.value
    value = str(subject).strip().lower()
    try:
        return LearningDirection(value).value
    except ValueError as exc:
        # backward-compat: старые math/physics уже валидны; прочее отклоняем
        raise ValueError(f"Unknown subject/direction: {subject}") from exc


def serialize_schedule_event(event: ScheduleEvent) -> dict[str, Any]:
    group_name = event.group.name if event.group is not None else None
    now = datetime.now(timezone.utc)
    start = _ensure_aware(event.start_time)
    end = _ensure_aware(event.end_time)

    if end < now:
        status = "past"
    elif start <= now <= end:
        status = "live"
    else:
        status = "upcoming"

    subject_value = event.subject.value if hasattr(event.subject, "value") else str(event.subject)

    return {
        "event_id": event.id,
        "title": event.title,
        "description": event.description,
        "subject": subject_value,
        "subject_label": direction_label(subject_value),
        "group_id": event.group_id,
        "group_name": group_name,
        "group_direction": event.group.direction if event.group else None,
        "group_slot": event.group.slot if event.group else None,
        "audience_label": group_name or "Все ученики",
        "start_time": start.isoformat(),
        "end_time": end.isoformat(),
        "meeting_url": event.meeting_url,
        "status": status,
        "created_at": event.created_at.isoformat() if event.created_at else None,
    }


async def list_admin_schedule_events(
    session: AsyncSession,
    *,
    include_past: bool = True,
    group_id: int | None = None,
) -> list[dict[str, Any]]:
    query = (
        select(ScheduleEvent)
        .options(selectinload(ScheduleEvent.group))
        .order_by(ScheduleEvent.start_time.desc())
    )
    if group_id is not None:
        query = query.where(ScheduleEvent.group_id == group_id)
    if not include_past:
        now = datetime.now(timezone.utc)
        query = query.where(ScheduleEvent.end_time >= now)

    result = await session.execute(query)
    return [serialize_schedule_event(item) for item in result.scalars().all()]


async def create_schedule_event(
    session: AsyncSession,
    *,
    title: str,
    subject: str | LearningDirection,
    start_time: datetime,
    end_time: datetime,
    description: str | None = None,
    group_id: int | None = None,
    meeting_url: str | None = None,
    created_by_id: int | None = None,
) -> dict[str, Any]:
    title_clean = title.strip()
    if not title_clean:
        raise ValueError("title is required")

    subject_value = _normalize_subject(subject)
    start = _ensure_aware(start_time)
    end = _ensure_aware(end_time)
    if end <= start:
        raise ValueError("end_time must be after start_time")

    if group_id is not None:
        group = await get_student_group(session, group_id)
        if group is None:
            raise ValueError("Group not found")

    meeting_clean = (meeting_url or "").strip() or None

    event = ScheduleEvent(
        title=title_clean,
        description=(description or "").strip() or None,
        subject=subject_value,
        group_id=group_id,
        start_time=start,
        end_time=end,
        meeting_url=meeting_clean,
        created_by_id=created_by_id,
    )
    session.add(event)
    await session.commit()
    await session.refresh(event, attribute_names=["group"])
    return serialize_schedule_event(event)


async def update_schedule_event(
    session: AsyncSession,
    event_id: int,
    *,
    title: str | None = None,
    subject: str | LearningDirection | None = None,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    description: str | None = None,
    group_id: int | None = None,
    meeting_url: str | None = None,
    clear_group: bool = False,
) -> dict[str, Any] | None:
    result = await session.execute(
        select(ScheduleEvent)
        .options(selectinload(ScheduleEvent.group))
        .where(ScheduleEvent.id == event_id)
    )
    event = result.scalar_one_or_none()
    if event is None:
        return None

    if title is not None:
        title_clean = title.strip()
        if not title_clean:
            raise ValueError("title is required")
        event.title = title_clean
    if subject is not None:
        event.subject = _normalize_subject(subject)
    if description is not None:
        event.description = description.strip() or None
    if meeting_url is not None:
        event.meeting_url = meeting_url.strip() or None
    if clear_group:
        event.group_id = None
    elif group_id is not None:
        group = await get_student_group(session, group_id)
        if group is None:
            raise ValueError("Group not found")
        event.group_id = group_id

    start = _ensure_aware(start_time) if start_time is not None else _ensure_aware(event.start_time)
    end = _ensure_aware(end_time) if end_time is not None else _ensure_aware(event.end_time)
    if end <= start:
        raise ValueError("end_time must be after start_time")
    event.start_time = start
    event.end_time = end

    await session.commit()
    await session.refresh(event, attribute_names=["group"])
    return serialize_schedule_event(event)


async def delete_schedule_event(
    session: AsyncSession,
    event_id: int,
) -> dict[str, Any] | None:
    result = await session.execute(
        select(ScheduleEvent)
        .options(selectinload(ScheduleEvent.group))
        .where(ScheduleEvent.id == event_id)
    )
    event = result.scalar_one_or_none()
    if event is None:
        return None

    payload = serialize_schedule_event(event)
    await session.delete(event)
    await session.commit()
    return payload


def _next_occurrences(
    *,
    weekday: int,
    hour: int,
    minute: int,
    weeks: int = 4,
) -> list[datetime]:
    """Ближайшие даты для weekday (пн=0) на weeks недель вперёд (UTC)."""
    now = datetime.now(timezone.utc)
    today = now.date()
    # Python weekday: Mon=0
    days_ahead = (weekday - today.weekday()) % 7
    first = datetime(
        today.year,
        today.month,
        today.day,
        hour,
        minute,
        tzinfo=timezone.utc,
    ) + timedelta(days=days_ahead)
    if first <= now:
        first += timedelta(days=7)

    return [first + timedelta(weeks=offset) for offset in range(weeks)]


async def sync_group_weekly_events(
    session: AsyncSession,
    group_id: int,
    *,
    weeks_ahead: int = 4,
    created_by_id: int | None = None,
) -> list[dict[str, Any]]:
    """
    Пересобирает ближайшие вебинары группы из weekly_schedule (ровно 3 слота/нед.).
    Удаляет будущие события этой группы и создаёт новые на weeks_ahead недель.
    """
    group = await get_student_group(session, group_id)
    if group is None:
        raise ValueError("Group not found")

    from services.learning_directions import is_individual_slot

    if is_individual_slot(group.slot) or not group.weekly_schedule:
        # Индивидуальный формат — без автоматических вебинаров.
        return []

    weekly = normalize_weekly_schedule(group.weekly_schedule)
    group.weekly_schedule = weekly
    subject = group.direction or LearningDirection.PHYSICS.value

    now = datetime.now(timezone.utc)
    await session.execute(
        delete(ScheduleEvent).where(
            ScheduleEvent.group_id == group_id,
            ScheduleEvent.start_time >= now,
        )
    )

    created: list[ScheduleEvent] = []
    for slot in weekly:
        hour_s, minute_s = slot["time"].split(":")
        duration = int(slot["duration_min"])
        for start in _next_occurrences(
            weekday=int(slot["weekday"]),
            hour=int(hour_s),
            minute=int(minute_s),
            weeks=weeks_ahead,
        ):
            event = ScheduleEvent(
                title=slot["title"],
                description=f"{group.name} · еженедельный вебинар",
                subject=subject,
                group_id=group.id,
                start_time=start,
                end_time=start + timedelta(minutes=duration),
                meeting_url=None,
                created_by_id=created_by_id,
            )
            session.add(event)
            created.append(event)

    await session.commit()

    result = await session.execute(
        select(ScheduleEvent)
        .options(selectinload(ScheduleEvent.group))
        .where(ScheduleEvent.group_id == group_id)
        .where(ScheduleEvent.start_time >= now)
        .order_by(ScheduleEvent.start_time.asc())
    )
    return [serialize_schedule_event(item) for item in result.scalars().all()]


async def list_student_schedule_events(
    session: AsyncSession,
    telegram_id: int,
    *,
    include_past: bool = False,
) -> list[dict[str, Any]]:
    user = await get_user_by_telegram_id(session, telegram_id)

    query = (
        select(ScheduleEvent)
        .options(selectinload(ScheduleEvent.group))
        .order_by(ScheduleEvent.start_time.asc())
    )

    if user is None:
        query = query.where(ScheduleEvent.group_id.is_(None))
    else:
        group_result = await session.execute(
            select(GroupMember.group_id).where(GroupMember.student_id == user.id)
        )
        group_ids = [row[0] for row in group_result.all()]

        if group_ids:
            query = query.where(
                or_(
                    ScheduleEvent.group_id.is_(None),
                    ScheduleEvent.group_id.in_(group_ids),
                )
            )
        else:
            query = query.where(ScheduleEvent.group_id.is_(None))

    if not include_past:
        now = datetime.now(timezone.utc)
        query = query.where(ScheduleEvent.end_time >= now)

    result = await session.execute(query)
    return [serialize_schedule_event(item) for item in result.scalars().all()]
