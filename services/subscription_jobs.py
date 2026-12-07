"""Фоновые задачи по подпискам: истечение и напоминания за 3 дня."""

from __future__ import annotations

import asyncio
import logging
import os

from aiogram import Bot

from database import Database
from services.subscription import (
    REMINDER_DAYS_BEFORE,
    list_expired_students,
    list_students_for_reminder,
    sync_user_subscription_status,
)
from services.telegram_notify import (
    notify_admin_subscription_expiring_soon,
    notify_subscription_expiring_soon,
)

logger = logging.getLogger(__name__)


def subscription_job_interval_seconds() -> int:
    try:
        # По умолчанию раз в час; для «ровно 3 дня» достаточно ежедневной проверки.
        return max(60, int(os.getenv("SUBSCRIPTION_JOB_INTERVAL_SECONDS", "3600")))
    except ValueError:
        return 3600


async def run_subscription_maintenance(db: Database) -> dict[str, int]:
    demoted = 0
    reminded = 0

    async for session in db.get_session():
        expired = await list_expired_students(session)
        for user in expired:
            await sync_user_subscription_status(session, user, commit=True)
            demoted += 1

        pending = await list_students_for_reminder(session, days_before=REMINDER_DAYS_BEFORE)
        for user in pending:
            student_ok = await notify_subscription_expiring_soon(
                user,
                days_left=REMINDER_DAYS_BEFORE,
            )
            admin_ok = await notify_admin_subscription_expiring_soon(
                user,
                days_left=REMINDER_DAYS_BEFORE,
            )
            if student_ok or admin_ok:
                user.subscription_reminder_for = user.subscription_until
                await session.commit()
                reminded += 1
            else:
                logger.warning(
                    "Failed to deliver subscription reminder for telegram_id=%s",
                    user.telegram_id,
                )

    if demoted or reminded:
        logger.info(
            "Subscription maintenance: demoted=%s reminded=%s",
            demoted,
            reminded,
        )
    return {"demoted": demoted, "reminded": reminded}


async def subscription_scheduler_loop(db: Database, bot: Bot | None = None) -> None:
    """Бесконечный цикл проверки подписок (запускается из main.py)."""
    del bot  # reserved for future direct Bot API usage
    interval = subscription_job_interval_seconds()
    logger.info("Subscription scheduler started (interval=%ss)", interval)
    while True:
        try:
            await run_subscription_maintenance(db)
        except Exception:
            logger.exception("Subscription maintenance failed")
        await asyncio.sleep(interval)
