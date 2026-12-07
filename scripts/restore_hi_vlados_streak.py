#!/usr/bin/env python3
"""Временное восстановление стрика/статистики @Hi_Vlados после тестов.

Начисляет корректные drill-попытки:
  • 06.08.2026 — 4 решённые задачи
  • 07.08.2026 — 7 решённых задач

Примеры:
  python scripts/restore_hi_vlados_streak.py
  python scripts/restore_hi_vlados_streak.py --status
  python scripts/restore_hi_vlados_streak.py --clean
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import delete, select

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env")

from database import (  # noqa: E402
    BookTask,
    BookTaskAttempt,
    Database,
    PracticeMode,
    Task,
    TaskAttempt,
    User,
    get_or_create_user,
)
from services.stats import get_daily_activity, get_drill_stats  # noqa: E402

TELEGRAM_ID = 1770110739
USERNAME = "Hi_Vlados"
MARKER = "__RESTORE_STREAK_HI_VLADOS__"

# Фиксированные даты восстановления (UTC).
PLAN: list[tuple[datetime, int]] = [
    (datetime(2026, 8, 6, 12, 0, tzinfo=timezone.utc), 4),
    (datetime(2026, 8, 7, 12, 0, tzinfo=timezone.utc), 7),
]


def _answer(tag: str) -> str:
    return f"{MARKER}:{tag}"


async def _resolve_user(session) -> User:
    result = await session.execute(
        select(User).where(User.username == USERNAME).limit(1)
    )
    user = result.scalar_one_or_none()
    if user is not None:
        return user
    return await get_or_create_user(
        session,
        telegram_id=TELEGRAM_ID,
        username=USERNAME,
        first_name="Влад",
        last_name="Кононюк",
    )


async def _pick_tasks(session, *, need: int) -> tuple[list[Task], list[BookTask]]:
    fipi = list(
        (
            await session.execute(select(Task).order_by(Task.id).limit(max(need, 20)))
        ).scalars().all()
    )
    books = list(
        (
            await session.execute(
                select(BookTask).order_by(BookTask.id).limit(max(need, 20))
            )
        ).scalars().all()
    )
    if not fipi and not books:
        raise RuntimeError("В базе нет задач — сначала импортируйте FIPI/сборники.")
    return fipi, books


async def clean_restore(session) -> dict[str, int]:
    task_result = await session.execute(
        delete(TaskAttempt).where(
            TaskAttempt.telegram_id == TELEGRAM_ID,
            TaskAttempt.user_answer.like(f"{MARKER}%"),
        )
    )
    book_result = await session.execute(
        delete(BookTaskAttempt).where(
            BookTaskAttempt.telegram_id == TELEGRAM_ID,
            BookTaskAttempt.user_answer.like(f"{MARKER}%"),
        )
    )
    await session.commit()
    return {
        "task_attempts": task_result.rowcount or 0,
        "book_attempts": book_result.rowcount or 0,
    }


async def seed_restore(session) -> dict:
    cleaned = await clean_restore(session)
    user = await _resolve_user(session)
    telegram_id = int(user.telegram_id or TELEGRAM_ID)

    need = sum(count for _, count in PLAN)
    fipi, books = await _pick_tasks(session, need=need)

    created_task = 0
    created_book = 0
    cursor = 0

    for day_dt, count in PLAN:
        day_tag = day_dt.strftime("%Y%m%d")
        for i in range(count):
            created_at = day_dt.replace(hour=12 + (i // 6), minute=10 + i * 3)
            if fipi:
                task = fipi[cursor % len(fipi)]
                cursor += 1
                attempt = TaskAttempt(
                    task_id=task.id,
                    telegram_id=telegram_id,
                    user_id=user.id,
                    practice_mode=PracticeMode.DRILL,
                    user_answer=_answer(f"{day_tag}:ok:{i}"),
                    is_correct=True,
                    auto_check=True,
                    created_at=created_at,
                )
                session.add(attempt)
                created_task += 1
            else:
                book = books[cursor % len(books)]
                cursor += 1
                attempt = BookTaskAttempt(
                    book_task_id=book.id,
                    telegram_id=telegram_id,
                    user_id=user.id,
                    practice_mode=PracticeMode.DRILL,
                    user_answer=_answer(f"{day_tag}:ok:{i}"),
                    is_correct=True,
                    auto_check=True,
                    created_at=created_at,
                )
                session.add(attempt)
                created_book += 1

    await session.commit()

    drill = await get_drill_stats(session, telegram_id)
    daily = await get_daily_activity(session, telegram_id, days=7)
    return {
        "cleaned": cleaned,
        "created_task": created_task,
        "created_book": created_book,
        "telegram_id": telegram_id,
        "username": user.username,
        "drill": drill,
        "daily": daily,
    }


async def show_status(session) -> dict:
    user = await _resolve_user(session)
    telegram_id = int(user.telegram_id or TELEGRAM_ID)
    drill = await get_drill_stats(session, telegram_id)
    daily = await get_daily_activity(session, telegram_id, days=7)
    return {
        "telegram_id": telegram_id,
        "username": user.username,
        "drill": drill,
        "daily": daily,
    }


def _print_status(payload: dict) -> None:
    drill = payload["drill"]
    print(f"👤 @{payload.get('username') or USERNAME} (tg={payload['telegram_id']})")
    print(
        f"📊 total_solved={drill['total_solved']}  "
        f"correct={drill['total_correct']}  "
        f"streak={drill['streak_days']} дн."
    )
    print("📅 Активность (7 дней):")
    for row in payload.get("daily") or []:
        total = int(row.get("correct", 0)) + int(row.get("incorrect", 0))
        if total == 0:
            continue
        print(
            f"  {row['date']}: +{row['correct']} / −{row['incorrect']} "
            f"(всего {total})"
        )


async def main() -> None:
    parser = argparse.ArgumentParser(description="Восстановление стрика @Hi_Vlados")
    parser.add_argument("--status", action="store_true", help="Только показать статистику")
    parser.add_argument("--clean", action="store_true", help="Удалить только restore-попытки")
    args = parser.parse_args()

    database_url = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./bot.db")
    db = Database(database_url)

    try:
        async for session in db.get_session():
            if args.status:
                payload = await show_status(session)
                _print_status(payload)
                return
            if args.clean:
                removed = await clean_restore(session)
                print(f"🧹 Удалено: {removed}")
                payload = await show_status(session)
                _print_status(payload)
                return

            result = await seed_restore(session)
            print(
                f"✅ Добавлено: FIPI={result['created_task']}, "
                f"сборник={result['created_book']} "
                f"(очищено перед этим: {result['cleaned']})"
            )
            print("   06.08.2026 → 4,  07.08.2026 → 7")
            _print_status(result)
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
