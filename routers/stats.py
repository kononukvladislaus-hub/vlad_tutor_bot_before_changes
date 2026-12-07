from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from database import Database, PracticeMode, TaskSubject, User
from services.stats import (
    backfill_attempt_user_ids,
    get_daily_activity,
    get_drill_stats,
    get_mock_exam_history,
)
from services.webapp_auth import build_webapp_auth_dependencies


class DrillStatsOut(BaseModel):
    total_solved: int
    total_correct: int
    accuracy_percent: int
    streak_days: int


class DailyActivityItem(BaseModel):
    date: str
    label: str
    correct: int
    incorrect: int


class MockExamHistoryItem(BaseModel):
    session_id: int
    subject: str
    source_type: str
    book_author: str | None
    book_year: int | None
    variant_number: int | None
    status: str
    label: str
    started_at: str | None
    finished_at: str | None
    part1_primary_score: int | None
    part1_primary_max: int | None
    part1_correct: int | None
    part1_total: int | None
    test_score: float | None
    test_score_max: int | None
    part2_review_status: str


class StatsSummaryOut(BaseModel):
    drill: DrillStatsOut
    daily: list[DailyActivityItem]
    mock_exams: list[MockExamHistoryItem]


def create_stats_router(db: Database) -> APIRouter:
    router = APIRouter(prefix="/api/stats", tags=["stats"])

    async def get_session():
        async for session in db.get_session():
            yield session

    auth = build_webapp_auth_dependencies(get_session)

    @router.get("/summary", response_model=StatsSummaryOut)
    async def stats_summary(
        days: int = Query(default=7, ge=1, le=30),
        session: AsyncSession = Depends(get_session),
        user: User = Depends(auth.get_current_user),
    ) -> StatsSummaryOut:
        await backfill_attempt_user_ids(session)
        drill = await get_drill_stats(session, user.telegram_id)
        daily = await get_daily_activity(
            session,
            user.telegram_id,
            days=days,
            practice_mode=PracticeMode.DRILL,
        )
        mock_exams = await get_mock_exam_history(session, user.telegram_id)
        return StatsSummaryOut(
            drill=DrillStatsOut(**drill),
            daily=[DailyActivityItem(**item) for item in daily],
            mock_exams=[MockExamHistoryItem(**item) for item in mock_exams],
        )

    @router.get("/drill", response_model=DrillStatsOut)
    async def drill_stats(
        session: AsyncSession = Depends(get_session),
        user: User = Depends(auth.get_current_user),
    ) -> DrillStatsOut:
        await backfill_attempt_user_ids(session)
        data = await get_drill_stats(session, user.telegram_id)
        return DrillStatsOut(**data)

    @router.get("/daily", response_model=list[DailyActivityItem])
    async def daily_activity(
        days: int = Query(default=7, ge=1, le=30),
        mode: Literal["drill", "mock_exam"] = Query(default="drill"),
        session: AsyncSession = Depends(get_session),
        user: User = Depends(auth.get_current_user),
    ) -> list[DailyActivityItem]:
        await backfill_attempt_user_ids(session)
        practice_mode = (
            PracticeMode.MOCK_EXAM if mode == "mock_exam" else PracticeMode.DRILL
        )
        data = await get_daily_activity(
            session,
            user.telegram_id,
            days=days,
            practice_mode=practice_mode,
        )
        return [DailyActivityItem(**item) for item in data]

    @router.get("/mock-exams", response_model=list[MockExamHistoryItem])
    async def mock_exam_history(
        limit: int = Query(default=20, ge=1, le=100),
        session: AsyncSession = Depends(get_session),
        user: User = Depends(auth.get_current_user),
    ) -> list[MockExamHistoryItem]:
        data = await get_mock_exam_history(session, user.telegram_id, limit=limit)
        return [MockExamHistoryItem(**item) for item in data]

    return router
