"""Подписки учеников: статус, продление, истечение, напоминания."""

from __future__ import annotations

import logging
import os
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import User, UserRole

logger = logging.getLogger(__name__)

ROLE_LABELS = {
    UserRole.USER: "Пользователь",
    UserRole.STUDENT: "Ученик",
    UserRole.ADMIN: "Администратор",
}

REMINDER_DAYS_BEFORE = 3


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def default_subscription_days() -> int:
    try:
        return max(1, int(os.getenv("SUBSCRIPTION_DEFAULT_DAYS", "30")))
    except ValueError:
        return 30


def as_aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def role_label(role: UserRole | str) -> str:
    if isinstance(role, str):
        try:
            role = UserRole(role)
        except ValueError:
            return role
    return ROLE_LABELS.get(role, str(role))


def format_subscription_until(value: datetime | None) -> str:
    aware = as_aware(value)
    if aware is None:
        return "не указан"
    return aware.astimezone().strftime("%d.%m.%Y")


def is_subscription_active(user: User, *, now: datetime | None = None) -> bool:
    """Активна ли платная подписка (без учёта роли ADMIN)."""
    until = as_aware(user.subscription_until)
    if until is None:
        return False
    return until > (now or utc_now())


def effective_role(user: User) -> UserRole:
    if user.role == UserRole.ADMIN:
        return UserRole.ADMIN
    if user.role == UserRole.STUDENT and is_subscription_active(user):
        return UserRole.STUDENT
    if user.role == UserRole.STUDENT and user.subscription_until is None:
        # Старые ученики без даты — считаем учениками, пока админ не задаст срок.
        return UserRole.STUDENT
    return UserRole.USER


async def sync_user_subscription_status(
    session: AsyncSession,
    user: User,
    *,
    commit: bool = True,
) -> User:
    """Понижает STUDENT → USER, если срок подписки истёк."""
    if user.role != UserRole.STUDENT:
        return user

    until = as_aware(user.subscription_until)
    if until is None:
        return user

    if until > utc_now():
        return user

    user.role = UserRole.USER
    from services.student_groups import clear_user_learning_memberships

    cleared = await clear_user_learning_memberships(
        session,
        user_id=user.id,
        commit=False,
    )
    if commit:
        await session.commit()
        await session.refresh(user)
    else:
        await session.flush()
    logger.info(
        "Subscription expired: demoted telegram_id=%s to USER (until=%s) "
        "removed_memberships=%s rejected_requests=%s",
        user.telegram_id,
        until.isoformat(),
        cleared["removed_memberships"],
        cleared["rejected_requests"],
    )
    return user


async def extend_subscription(
    session: AsyncSession,
    *,
    telegram_id: int,
    days: int | None = None,
    until: datetime | date | None = None,
) -> User | None:
    """Продлевает подписку и ставит роль STUDENT (не трогает ADMIN)."""
    from database import get_user_by_telegram_id

    user = await get_user_by_telegram_id(session, telegram_id)
    if user is None:
        return None

    if days is not None and days <= 0:
        raise ValueError("days must be positive")

    now = utc_now()
    if until is not None:
        if isinstance(until, date) and not isinstance(until, datetime):
            until_dt = datetime(until.year, until.month, until.day, 23, 59, 59, tzinfo=timezone.utc)
        else:
            until_dt = as_aware(until)  # type: ignore[arg-type]
            if until_dt is None:
                raise ValueError("until is required")
    else:
        add_days = days if days is not None else default_subscription_days()
        base = as_aware(user.subscription_until)
        if base is None or base < now:
            base = now
        until_dt = base + timedelta(days=add_days)

    user.subscription_until = until_dt
    user.subscription_reminder_for = None
    if user.role != UserRole.ADMIN:
        user.role = UserRole.STUDENT

    await session.commit()
    await session.refresh(user)
    return user


def build_profile_text(user: User, *, solved_count: int = 0) -> str:
    """Сообщение «Мой профиль и статус»."""
    from services.author_contact import author_telegram_username

    name_parts = [user.first_name or "", user.last_name or ""]
    display_name = " ".join(p for p in name_parts if p).strip() or "—"
    username = f"@{user.username}" if user.username else "—"
    role = effective_role(user)
    label = role_label(role)
    until = as_aware(user.subscription_until)

    if role == UserRole.ADMIN:
        abonement = "не требуется"
        abonement_status = "администратор"
        until_line = "—"
    elif role == UserRole.STUDENT:
        abonement = "есть"
        if until is None:
            abonement_status = "активен (срок не задан)"
            until_line = "не указан"
        else:
            abonement_status = "активен"
            until_line = format_subscription_until(until)
    else:
        abonement = "нет"
        if until is not None and until <= utc_now():
            abonement_status = "истёк"
            until_line = format_subscription_until(until)
        else:
            abonement_status = "неактивен"
            until_line = "—"

    return "\n".join(
        [
            "<b>👤 Профиль</b>",
            "",
            f"Имя: {display_name}",
            f"Username: {username}",
            f"ID: <code>{user.telegram_id}</code>",
            f"Статус: <b>{label}</b>",
            f"Решено задач: <b>{int(solved_count)}</b>",
            f"Абонемент: {abonement}",
            f"Статус абонемента: <b>{abonement_status}</b>",
            f"Действует до: <b>{until_line}</b>",
            "",
            "Для того, чтобы продлить абонемент, напишите автору "
            f"@{author_telegram_username()} "
            "и укажите свой Telegram ID из этого сообщения.",
        ]
    )


def build_tariffs_text(prices_text: str | None = None) -> str:
    """Текст «Тарифы и абонементы» — HTML от админа, без экранирования тегов."""
    from services.app_settings import DEFAULT_SUBSCRIPTION_PRICES

    prices = (prices_text or "").strip() or DEFAULT_SUBSCRIPTION_PRICES
    return prices


# Обратная совместимость для старых вызовов.
def build_status_text(user: User, *, prices_text: str | None = None) -> str:
    del prices_text
    return build_profile_text(user)


async def list_expired_students(session: AsyncSession) -> list[User]:
    now = utc_now()
    result = await session.execute(
        select(User).where(
            User.role == UserRole.STUDENT,
            User.subscription_until.is_not(None),
            User.subscription_until <= now,
        )
    )
    return list(result.scalars().all())


async def list_students_for_reminder(
    session: AsyncSession,
    *,
    days_before: int = REMINDER_DAYS_BEFORE,
) -> list[User]:
    """Ученики, у которых до конца подписки осталось ровно `days_before` календарных дней."""
    today = utc_now().date()
    target = today + timedelta(days=days_before)
    result = await session.execute(
        select(User).where(
            User.role == UserRole.STUDENT,
            User.subscription_until.is_not(None),
        )
    )
    users: list[User] = []
    for user in result.scalars().all():
        until = as_aware(user.subscription_until)
        if until is None:
            continue
        if until.date() != target:
            continue
        reminded = as_aware(user.subscription_reminder_for)
        if reminded is not None and reminded.date() == until.date():
            continue
        users.append(user)
    return users


async def revoke_student_status(
    session: AsyncSession,
    *,
    telegram_id: int,
) -> User | None:
    """Снимает статус ученика → обычный пользователь (не трогает ADMIN).

    Также убирает из всех групп/индивидуальных форматов по направлениям
    и отклоняет незакрытые заявки на запись/перевод.
    """
    from database import get_user_by_telegram_id
    from services.student_groups import clear_user_learning_memberships

    user = await get_user_by_telegram_id(session, telegram_id)
    if user is None:
        return None
    if user.role == UserRole.ADMIN:
        raise ValueError("Нельзя снять статус у администратора")

    user.role = UserRole.USER
    user.subscription_until = None
    user.subscription_reminder_for = None
    cleared = await clear_user_learning_memberships(
        session,
        user_id=user.id,
        commit=False,
    )
    await session.commit()
    await session.refresh(user)
    logger.info(
        "Student demoted to USER: telegram_id=%s removed_memberships=%s "
        "rejected_requests=%s",
        telegram_id,
        cleared["removed_memberships"],
        cleared["rejected_requests"],
    )
    return user


def subscription_public_payload(user: User) -> dict[str, Any]:
    role = effective_role(user)
    until = as_aware(user.subscription_until)
    return {
        "role": role.value,
        "role_label": role_label(role),
        "subscription_until": until.isoformat() if until else None,
        "subscription_active": is_subscription_active(user) or (
            role == UserRole.STUDENT and until is None
        ),
        "subscription_until_display": format_subscription_until(until)
        if until
        else None,
    }
