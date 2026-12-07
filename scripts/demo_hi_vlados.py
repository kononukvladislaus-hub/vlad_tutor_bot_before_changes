#!/usr/bin/env python3
"""Демо-данные для съёмок WebApp ученика @Hi_Vlados.

Telegram ID: 1770110739

Что делает seed:
  • решённые задания по разным темам (ФИПИ + сборник);
  • историю пробников с прогрессом 54 → 76 → 82 (19.07 / 26.07 / 01.08);
  • непрерывный streak ровно 5 дней (сегодня … сегодня−4),
    с разрывом на сегодня−5, чтобы стрик не уехал дальше.

Очистка удаляет ТОЛЬКО помеченные демо-записи, живые данные ученика не трогает.

Примеры:
  python scripts/demo_hi_vlados.py seed
  python scripts/demo_hi_vlados.py clean
  python scripts/demo_hi_vlados.py status
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import delete, func, or_, select

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env")

from database import (  # noqa: E402
    BookAuthor,
    BookTask,
    BookTaskAttempt,
    Database,
    Part2ReviewStatus,
    PracticeMode,
    PracticeSession,
    PracticeSessionStatus,
    SourceType,
    Task,
    TaskAttempt,
    TaskSubject,
    Topic,
    UserRole,
    get_or_create_user,
    get_user_by_telegram_id,
    set_user_role,
)
from services.stats import get_drill_stats, get_mock_exam_history  # noqa: E402

DEMO_TELEGRAM_ID = 1770110739
DEMO_USERNAME = "Hi_Vlados"
DEMO_FIRST_NAME = "Влад"
DEMO_LAST_NAME = "Кононюк"
DEMO_MARKER = "__DEMO_HI_VLADOS__"
MANIFEST_PATH = Path(__file__).resolve().parent / ".demo_hi_vlados_manifest.json"
STREAK_DAYS = 5


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _day_at(offset_days: int, hour: int = 14, minute: int = 30) -> datetime:
    """Момент внутри календарного UTC-дня: today - offset_days."""
    base = _utc_now().replace(hour=0, minute=0, second=0, microsecond=0)
    return base - timedelta(days=offset_days) + timedelta(hours=hour, minutes=minute)


def _at_date(
    year: int,
    month: int,
    day: int,
    hour: int = 10,
    minute: int = 0,
) -> datetime:
    """Фиксированная дата в UTC (для хронологии пробников)."""
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


def _load_manifest() -> dict:
    if not MANIFEST_PATH.exists():
        return {
            "telegram_id": DEMO_TELEGRAM_ID,
            "task_attempt_ids": [],
            "book_attempt_ids": [],
            "session_ids": [],
        }
    try:
        return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {
            "telegram_id": DEMO_TELEGRAM_ID,
            "task_attempt_ids": [],
            "book_attempt_ids": [],
            "session_ids": [],
        }


def _save_manifest(data: dict) -> None:
    MANIFEST_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _demo_answer(tag: str) -> str:
    return f"{DEMO_MARKER}:{tag}"


async def _ensure_demo_user(session) -> object:
    user = await get_or_create_user(
        session,
        telegram_id=DEMO_TELEGRAM_ID,
        username=DEMO_USERNAME,
        first_name=DEMO_FIRST_NAME,
        last_name=DEMO_LAST_NAME,
    )
    if user.role != UserRole.STUDENT:
        user = await set_user_role(session, DEMO_TELEGRAM_ID, UserRole.STUDENT)
    return user


async def clean_demo_data(session) -> dict[str, int]:
    """Полная очистка демо-данных @Hi_Vlados (по маркеру и манифесту)."""
    manifest = _load_manifest()
    removed = {
        "task_attempts": 0,
        "book_attempts": 0,
        "sessions": 0,
    }

    # 1) Попытки с маркером в ответе
    task_q = await session.execute(
        select(TaskAttempt.id).where(
            TaskAttempt.telegram_id == DEMO_TELEGRAM_ID,
            TaskAttempt.user_answer.like(f"{DEMO_MARKER}%"),
        )
    )
    task_ids = {row[0] for row in task_q.all()}
    task_ids.update(manifest.get("task_attempt_ids") or [])

    book_q = await session.execute(
        select(BookTaskAttempt.id).where(
            BookTaskAttempt.telegram_id == DEMO_TELEGRAM_ID,
            BookTaskAttempt.user_answer.like(f"{DEMO_MARKER}%"),
        )
    )
    book_ids = {row[0] for row in book_q.all()}
    book_ids.update(manifest.get("book_attempt_ids") or [])

    session_ids = set(manifest.get("session_ids") or [])

    if task_ids:
        result = await session.execute(
            delete(TaskAttempt).where(TaskAttempt.id.in_(list(task_ids)))
        )
        removed["task_attempts"] = result.rowcount or 0

    if book_ids:
        result = await session.execute(
            delete(BookTaskAttempt).where(BookTaskAttempt.id.in_(list(book_ids)))
        )
        removed["book_attempts"] = result.rowcount or 0

    if session_ids:
        # Сначала попытки, привязанные к демо-сессиям (на случай без маркера).
        await session.execute(
            delete(TaskAttempt).where(TaskAttempt.session_id.in_(list(session_ids)))
        )
        await session.execute(
            delete(BookTaskAttempt).where(
                BookTaskAttempt.session_id.in_(list(session_ids))
            )
        )
        result = await session.execute(
            delete(PracticeSession).where(PracticeSession.id.in_(list(session_ids)))
        )
        removed["sessions"] = result.rowcount or 0

    await session.commit()
    if MANIFEST_PATH.exists():
        MANIFEST_PATH.unlink()

    return removed


async def _pick_topic_tasks(session, *, limit_topics: int = 6, per_topic: int = 8):
    """Темы с достаточным числом FIPI-задач (физика + математика)."""
    bundles: list[tuple[Topic, list[Task]]] = []

    for subject in (TaskSubject.PHYSICS, TaskSubject.MATH):
        topic_rows = await session.execute(
            select(Topic, func.count(Task.id))
            .join(Task, Task.topic_id == Topic.id)
            .where(Topic.subject == subject)
            .group_by(Topic.id)
            .having(func.count(Task.id) >= 3)
            .order_by(func.count(Task.id).desc())
            .limit(limit_topics)
        )
        for topic, _count in topic_rows.all():
            tasks = (
                await session.execute(
                    select(Task)
                    .where(Task.topic_id == topic.id)
                    .order_by(Task.id)
                    .limit(per_topic)
                )
            ).scalars().all()
            if tasks:
                bundles.append((topic, list(tasks)))

    return bundles


async def _pick_book_tasks(session, *, limit: int = 24) -> list[BookTask]:
    rows = await session.execute(
        select(BookTask)
        .where(
            or_(
                BookTask.subject == TaskSubject.PHYSICS,
                BookTask.subject == TaskSubject.MATH,
            )
        )
        .order_by(BookTask.id)
        .limit(limit)
    )
    return list(rows.scalars().all())


async def seed_demo_data(session) -> dict:
    """Генерирует демо-прогресс и записывает манифест для последующей очистки."""
    # Идемпотентность: сначала сносим прошлое демо.
    cleaned = await clean_demo_data(session)
    user = await _ensure_demo_user(session)

    topic_bundles = await _pick_topic_tasks(session)
    book_tasks = await _pick_book_tasks(session)
    if not topic_bundles and not book_tasks:
        raise RuntimeError("В базе нет задач для демо. Сначала импортируйте FIPI/сборники.")

    task_attempt_ids: list[int] = []
    book_attempt_ids: list[int] = []
    session_ids: list[int] = []

    # --- Streak ровно 5 дней: today … today-4; разрыв на today-5 ---
    streak_plan = [
        # (day_offset, correct_count, incorrect_count)
        (0, 6, 1),
        (1, 5, 2),
        (2, 7, 1),
        (3, 4, 2),
        (4, 5, 1),
    ]

    flat_fipi: list[tuple[Topic, Task]] = [
        (topic, task) for topic, tasks in topic_bundles for task in tasks
    ]
    if not flat_fipi and book_tasks:
        # fallback: только сборник
        flat_fipi = []

    cursor = 0

    def next_fipi() -> tuple[Topic | None, Task | None]:
        nonlocal cursor
        if not flat_fipi:
            return None, None
        topic, task = flat_fipi[cursor % len(flat_fipi)]
        cursor += 1
        return topic, task

    def next_book() -> BookTask | None:
        nonlocal cursor
        if not book_tasks:
            return None
        task = book_tasks[cursor % len(book_tasks)]
        cursor += 1
        return task

    for day_offset, correct_n, incorrect_n in streak_plan:
        hour = 11
        for i in range(correct_n):
            created = _day_at(day_offset, hour=hour + i, minute=10 + i)
            topic, task = next_fipi()
            if task is not None:
                attempt = TaskAttempt(
                    task_id=task.id,
                    telegram_id=DEMO_TELEGRAM_ID,
                    user_id=user.id,
                    practice_mode=PracticeMode.DRILL,
                    user_answer=_demo_answer(f"streak:d{day_offset}:ok:{i}"),
                    is_correct=True,
                    auto_check=True,
                    created_at=created,
                )
                session.add(attempt)
                await session.flush()
                task_attempt_ids.append(attempt.id)
            else:
                book = next_book()
                if book is None:
                    continue
                attempt = BookTaskAttempt(
                    book_task_id=book.id,
                    telegram_id=DEMO_TELEGRAM_ID,
                    user_id=user.id,
                    practice_mode=PracticeMode.DRILL,
                    user_answer=_demo_answer(f"streak:d{day_offset}:ok:{i}"),
                    is_correct=True,
                    auto_check=True,
                    created_at=created,
                )
                session.add(attempt)
                await session.flush()
                book_attempt_ids.append(attempt.id)

        for i in range(incorrect_n):
            created = _day_at(day_offset, hour=18, minute=5 + i)
            topic, task = next_fipi()
            if task is not None:
                attempt = TaskAttempt(
                    task_id=task.id,
                    telegram_id=DEMO_TELEGRAM_ID,
                    user_id=user.id,
                    practice_mode=PracticeMode.DRILL,
                    user_answer=_demo_answer(f"streak:d{day_offset}:bad:{i}"),
                    is_correct=False,
                    auto_check=True,
                    created_at=created,
                )
                session.add(attempt)
                await session.flush()
                task_attempt_ids.append(attempt.id)
            else:
                book = next_book()
                if book is None:
                    continue
                attempt = BookTaskAttempt(
                    book_task_id=book.id,
                    telegram_id=DEMO_TELEGRAM_ID,
                    user_id=user.id,
                    practice_mode=PracticeMode.DRILL,
                    user_answer=_demo_answer(f"streak:d{day_offset}:bad:{i}"),
                    is_correct=False,
                    auto_check=True,
                    created_at=created,
                )
                session.add(attempt)
                await session.flush()
                book_attempt_ids.append(attempt.id)

    # --- Доп. решённые по темам (старше стрика, с разрывом на day 5) ---
    # day 5 пустой → streak останавливается на 5.
    extra_days = [7, 8, 10, 12, 14, 18, 21]
    for day_offset in extra_days:
        for i, (topic, tasks) in enumerate(topic_bundles[:8]):
            if i >= len(tasks):
                continue
            task = tasks[i % len(tasks)]
            created = _day_at(day_offset, hour=12 + (i % 6), minute=15 + i)
            attempt = TaskAttempt(
                task_id=task.id,
                telegram_id=DEMO_TELEGRAM_ID,
                user_id=user.id,
                practice_mode=PracticeMode.DRILL,
                user_answer=_demo_answer(f"topic:{topic.id}:d{day_offset}:{i}"),
                is_correct=True,
                auto_check=True,
                created_at=created,
            )
            session.add(attempt)
            await session.flush()
            task_attempt_ids.append(attempt.id)

    for i, book in enumerate(book_tasks[:12]):
        created = _day_at(9 + (i % 5), hour=16, minute=20 + i)
        # пропускаем day_offset==5 через формулу 9+
        attempt = BookTaskAttempt(
            book_task_id=book.id,
            telegram_id=DEMO_TELEGRAM_ID,
            user_id=user.id,
            practice_mode=PracticeMode.DRILL,
            user_answer=_demo_answer(f"book:{book.id}:{i}"),
            is_correct=bool(i % 5),  # чуть ошибок для реализма
            auto_check=True,
            created_at=created,
        )
        session.add(attempt)
        await session.flush()
        book_attempt_ids.append(attempt.id)

    # --- История пробников: естественный прогресс 54 → 76 → 82 ---
    mock_specs = [
        {
            "subject": TaskSubject.PHYSICS,
            "author": BookAuthor.DEMIDOVA,
            "book_year": 2026,
            "variant_number": 3,
            "test_score": 54.0,
            "test_score_max": 100,
            "part1_correct": 14,
            "part1_total": 20,
            "part1_primary_score": 18,
            "part1_primary_max": 26,
            "started_at": _at_date(2026, 7, 19, hour=10, minute=0),
            "label": "50plus",
        },
        {
            "subject": TaskSubject.MATH,
            "author": BookAuthor.YASHCHENKO,
            "book_year": 2026,
            "variant_number": 5,
            "test_score": 76.0,
            "test_score_max": 100,
            "part1_correct": 16,
            "part1_total": 19,
            "part1_primary_score": 24,
            "part1_primary_max": 31,
            "started_at": _at_date(2026, 7, 26, hour=10, minute=0),
            "label": "70plus",
        },
        {
            "subject": TaskSubject.PHYSICS,
            "author": BookAuthor.DEMIDOVA,
            "book_year": 2025,
            "variant_number": 7,
            "test_score": 82.0,
            "test_score_max": 100,
            "part1_correct": 18,
            "part1_total": 20,
            "part1_primary_score": 22,
            "part1_primary_max": 26,
            "started_at": _at_date(2026, 8, 1, hour=10, minute=0),
            "label": "80plus",
        },
    ]

    for spec in mock_specs:
        started = spec["started_at"]
        finished = started + timedelta(hours=3, minutes=20)
        practice = PracticeSession(
            user_id=user.id,
            mode=PracticeMode.MOCK_EXAM,
            subject=spec["subject"],
            source_type=SourceType.BOOK,
            book_author=spec["author"],
            book_year=spec["book_year"],
            variant_number=spec["variant_number"],
            status=PracticeSessionStatus.COMPLETED,
            part1_correct=spec["part1_correct"],
            part1_total=spec["part1_total"],
            part1_primary_score=spec["part1_primary_score"],
            part1_primary_max=spec["part1_primary_max"],
            test_score=spec["test_score"],
            test_score_max=spec["test_score_max"],
            part2_review_status=Part2ReviewStatus.REVIEWED,
            started_at=started,
            finished_at=finished,
        )
        session.add(practice)
        await session.flush()
        session_ids.append(practice.id)

        # Несколько попыток 1-й части внутри сессии (для полноты).
        for j in range(5):
            book = next_book()
            if book is None:
                break
            attempt = BookTaskAttempt(
                book_task_id=book.id,
                telegram_id=DEMO_TELEGRAM_ID,
                user_id=user.id,
                session_id=practice.id,
                practice_mode=PracticeMode.MOCK_EXAM,
                user_answer=_demo_answer(f"mock:{spec['label']}:{j}"),
                is_correct=j < 4,
                auto_check=True,
                created_at=started + timedelta(minutes=15 * (j + 1)),
            )
            session.add(attempt)
            await session.flush()
            book_attempt_ids.append(attempt.id)

    await session.commit()

    manifest = {
        "telegram_id": DEMO_TELEGRAM_ID,
        "username": DEMO_USERNAME,
        "seeded_at": _utc_now().isoformat(),
        "task_attempt_ids": task_attempt_ids,
        "book_attempt_ids": book_attempt_ids,
        "session_ids": session_ids,
        "streak_days": STREAK_DAYS,
        "previous_clean": cleaned,
    }
    _save_manifest(manifest)

    drill = await get_drill_stats(session, DEMO_TELEGRAM_ID)
    mocks = await get_mock_exam_history(session, DEMO_TELEGRAM_ID, limit=10)

    return {
        "user_id": user.id,
        "telegram_id": DEMO_TELEGRAM_ID,
        "task_attempts": len(task_attempt_ids),
        "book_attempts": len(book_attempt_ids),
        "mock_sessions": len(session_ids),
        "topics_used": len(topic_bundles),
        "drill": drill,
        "mock_scores": [m.get("test_score") for m in mocks],
        "manifest": str(MANIFEST_PATH),
    }


async def show_status(session) -> dict:
    user = await get_user_by_telegram_id(session, DEMO_TELEGRAM_ID)
    drill = await get_drill_stats(session, DEMO_TELEGRAM_ID)
    mocks = await get_mock_exam_history(session, DEMO_TELEGRAM_ID, limit=10)
    demo_tasks = (
        await session.execute(
            select(func.count())
            .select_from(TaskAttempt)
            .where(
                TaskAttempt.telegram_id == DEMO_TELEGRAM_ID,
                TaskAttempt.user_answer.like(f"{DEMO_MARKER}%"),
            )
        )
    ).scalar() or 0
    demo_books = (
        await session.execute(
            select(func.count())
            .select_from(BookTaskAttempt)
            .where(
                BookTaskAttempt.telegram_id == DEMO_TELEGRAM_ID,
                BookTaskAttempt.user_answer.like(f"{DEMO_MARKER}%"),
            )
        )
    ).scalar() or 0
    return {
        "user": None
        if user is None
        else {
            "id": user.id,
            "telegram_id": user.telegram_id,
            "username": user.username,
            "role": user.role.value,
        },
        "demo_task_attempts": demo_tasks,
        "demo_book_attempts": demo_books,
        "manifest_exists": MANIFEST_PATH.exists(),
        "drill": drill,
        "mock_exams": [
            {
                "session_id": m["session_id"],
                "label": m["label"],
                "test_score": m["test_score"],
                "status": m["status"],
            }
            for m in mocks
        ],
    }


async def _run(action: str) -> int:
    database_url = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./bot.db")
    db = Database(database_url)
    await db.create_tables()

    try:
        async for session in db.get_session():
            if action == "seed":
                result = await seed_demo_data(session)
                print("✅ Демо-данные для @Hi_Vlados залиты")
                print(json.dumps(result, ensure_ascii=False, indent=2))
                streak = result["drill"].get("streak_days")
                if streak != STREAK_DAYS:
                    print(
                        f"⚠️  Ожидали streak={STREAK_DAYS}, получили {streak}. "
                        "Возможно, у ученика есть живые попытки на сегодня−5."
                    )
                else:
                    print(f"🔥 Streak = {streak} дн.")
                return 0

            if action == "clean":
                removed = await clean_demo_data(session)
                print("🧹 Демо-данные удалены")
                print(json.dumps(removed, ensure_ascii=False, indent=2))
                return 0

            if action == "status":
                status = await show_status(session)
                print(json.dumps(status, ensure_ascii=False, indent=2))
                return 0

            print(f"Неизвестная команда: {action}", file=sys.stderr)
            return 2
    finally:
        await db.close()

    return 1


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Демо-данные @Hi_Vlados для съёмок статистики WebApp",
    )
    parser.add_argument(
        "action",
        choices=("seed", "clean", "status"),
        help="seed — залить демо; clean — полностью убрать; status — проверить",
    )
    args = parser.parse_args()
    raise SystemExit(asyncio.run(_run(args.action)))


if __name__ == "__main__":
    main()
