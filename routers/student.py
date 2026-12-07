from typing import AsyncGenerator

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from database import Database, PracticeMode, TaskSubject, TaskUsageMode, User
from services.practice_tasks_student import (
    list_practice_tasks,
    list_practice_topics,
    submit_practice_task_answer,
)
from services.student_assignments import (
    get_student_assignment_detail,
    list_student_assignments,
    start_homework_assignment,
    submit_homework_assignment,
)
from services.schedule_events import list_student_schedule_events
from services.student_groups import (
    enroll_student,
    list_directions_for_student,
    list_student_memberships,
    transfer_student_group,
)
from services.webapp_auth import build_webapp_auth_dependencies


class AssignmentProgressOut(BaseModel):
    answered: int
    total: int
    correct: int


class StudentAssignmentOut(BaseModel):
    work_assignment_id: int | None
    assignment_type: str
    title: str
    subject: str
    status: str
    status_label: str
    deadline: str | None = None
    note: str | None = None
    created_at: str | None = None
    task_count: int = 0
    progress: AssignmentProgressOut
    session_id: int | None = None
    can_open: bool = True
    can_submit: bool = False
    mock_exam_assignment_id: int | None = None
    book_author: str | None = None
    book_year: int | None = None
    variant_number: int | None = None
    label: str | None = None
    can_start_mock_exam: bool = False
    can_continue_mock_exam: bool = False


class PracticeTopicOut(BaseModel):
    topic: str
    task_count: int
    subject: str


class PracticeTaskOut(BaseModel):
    id: int
    subject: str
    topic: str
    number: int
    part: int
    text: str
    image_url: str | None = None
    source_type: str
    usage_mode: str
    has_reference_answer: bool


class StudentAssignmentDetailOut(StudentAssignmentOut):
    tasks: list[PracticeTaskOut] = Field(default_factory=list)


class SubmitPracticeTaskRequest(BaseModel):
    answer: str = Field(..., min_length=1, max_length=512)
    session_id: int | None = None
    work_assignment_id: int | None = None
    practice_mode: str | None = None


class SubmitPracticeTaskResponse(BaseModel):
    feedback: str
    is_correct: bool | None
    auto_check: bool
    attempt_id: int
    session_id: int | None = None
    work_assignment_id: int | None = None
    practice_mode: str | None = None


class ScheduleEventOut(BaseModel):
    event_id: int
    title: str
    description: str | None
    subject: str
    subject_label: str | None = None
    group_id: int | None
    group_name: str | None
    group_direction: str | None = None
    group_slot: str | None = None
    audience_label: str
    start_time: str
    end_time: str
    meeting_url: str | None
    status: str
    created_at: str | None


class EnrollRequest(BaseModel):
    direction: str = Field(..., min_length=1, max_length=32)
    slot: str = Field(default="A", min_length=1, max_length=8)


class TransferRequest(BaseModel):
    direction: str = Field(..., min_length=1, max_length=32)
    target_slot: str = Field(..., min_length=1, max_length=8)


def create_student_router(db: Database) -> APIRouter:
    router = APIRouter(prefix="/api/student", tags=["student"])

    async def get_session() -> AsyncGenerator[AsyncSession, None]:
        async for session in db.get_session():
            yield session

    auth = build_webapp_auth_dependencies(get_session)

    @router.get("/assignments", response_model=list[StudentAssignmentOut])
    async def student_list_assignments(
        include_completed: bool = Query(default=False),
        session: AsyncSession = Depends(get_session),
        student: User = Depends(auth.require_student),
    ) -> list[StudentAssignmentOut]:
        items = await list_student_assignments(
            session,
            student.telegram_id,
            include_completed=include_completed,
        )
        return [StudentAssignmentOut(**item) for item in items]

    @router.get("/assignments/{work_assignment_id}", response_model=StudentAssignmentDetailOut)
    async def student_get_assignment(
        work_assignment_id: int,
        session: AsyncSession = Depends(get_session),
        student: User = Depends(auth.require_student),
    ) -> StudentAssignmentDetailOut:
        detail = await get_student_assignment_detail(
            session,
            student.telegram_id,
            work_assignment_id,
        )
        if detail is None:
            raise HTTPException(status_code=404, detail="Assignment not found")
        return StudentAssignmentDetailOut(**detail)

    @router.post("/assignments/{work_assignment_id}/start", response_model=StudentAssignmentDetailOut)
    async def student_start_homework(
        work_assignment_id: int,
        session: AsyncSession = Depends(get_session),
        student: User = Depends(auth.require_student),
    ) -> StudentAssignmentDetailOut:
        try:
            detail = await start_homework_assignment(
                session,
                student.telegram_id,
                work_assignment_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return StudentAssignmentDetailOut(**detail)

    @router.post("/assignments/{work_assignment_id}/submit", response_model=StudentAssignmentDetailOut)
    async def student_submit_homework(
        work_assignment_id: int,
        session: AsyncSession = Depends(get_session),
        student: User = Depends(auth.require_student),
    ) -> StudentAssignmentDetailOut:
        try:
            detail = await submit_homework_assignment(
                session,
                student.telegram_id,
                work_assignment_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return StudentAssignmentDetailOut(**detail)

    @router.get("/practice-topics", response_model=list[PracticeTopicOut])
    async def student_practice_topics(
        subject: TaskSubject = Query(default=TaskSubject.PHYSICS),
        usage_mode: TaskUsageMode = Query(default=TaskUsageMode.PRACTICE),
        session: AsyncSession = Depends(get_session),
    ) -> list[PracticeTopicOut]:
        items = await list_practice_topics(session, subject, usage_mode=usage_mode)
        return [PracticeTopicOut(**item) for item in items]

    @router.get("/practice-tasks", response_model=list[PracticeTaskOut])
    async def student_practice_tasks(
        subject: TaskSubject | None = Query(default=None),
        topic: str | None = Query(default=None),
        ids: str | None = Query(default=None, description="Comma-separated task ids"),
        usage_mode: TaskUsageMode = Query(default=TaskUsageMode.PRACTICE),
        limit: int = Query(default=100, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        session: AsyncSession = Depends(get_session),
    ) -> list[PracticeTaskOut]:
        task_ids = None
        if ids:
            task_ids = [int(item.strip()) for item in ids.split(",") if item.strip()]

        items = await list_practice_tasks(
            session,
            subject=subject,
            topic=topic,
            task_ids=task_ids,
            usage_mode=usage_mode,
            limit=limit,
            offset=offset,
        )
        return [PracticeTaskOut(**item) for item in items]

    @router.post(
        "/practice-tasks/{task_id}/submit",
        response_model=SubmitPracticeTaskResponse,
    )
    async def student_submit_practice_task(
        task_id: int,
        payload: SubmitPracticeTaskRequest,
        session: AsyncSession = Depends(get_session),
        user: User = Depends(auth.get_current_user),
    ) -> SubmitPracticeTaskResponse:
        try:
            resolved_mode = PracticeMode(payload.practice_mode) if payload.practice_mode else None
            result = await submit_practice_task_answer(
                session,
                task_id=task_id,
                user_answer=payload.answer,
                telegram_id=user.telegram_id,
                username=user.username,
                first_name=user.first_name,
                last_name=user.last_name,
                session_id=payload.session_id,
                work_assignment_id=payload.work_assignment_id,
                practice_mode=resolved_mode,
            )
        except ValueError as exc:
            detail = str(exc)
            status_code = 404 if "not found" in detail.lower() else 400
            raise HTTPException(status_code=status_code, detail=detail) from exc

        return SubmitPracticeTaskResponse(**result)

    @router.get("/schedule", response_model=list[ScheduleEventOut])
    async def student_list_schedule(
        include_past: bool = Query(default=False),
        session: AsyncSession = Depends(get_session),
        user: User = Depends(auth.get_current_user),
    ) -> list[ScheduleEventOut]:
        items = await list_student_schedule_events(
            session,
            user.telegram_id,
            include_past=include_past,
        )
        return [ScheduleEventOut(**item) for item in items]

    @router.get("/directions")
    async def student_list_directions(
        session: AsyncSession = Depends(get_session),
        user: User = Depends(auth.get_current_user),
    ) -> list[dict]:
        return await list_directions_for_student(session, user.telegram_id)

    @router.get("/my-groups")
    async def student_my_groups(
        session: AsyncSession = Depends(get_session),
        user: User = Depends(auth.get_current_user),
    ) -> list[dict]:
        return await list_student_memberships(session, user.telegram_id)

    @router.post("/enroll")
    async def student_enroll(
        payload: EnrollRequest,
        session: AsyncSession = Depends(get_session),
        user: User = Depends(auth.get_current_user),
    ) -> dict:
        try:
            return await enroll_student(
                session,
                telegram_id=user.telegram_id,
                direction=payload.direction,
                slot=payload.slot.upper(),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @router.post("/transfer")
    async def student_transfer(
        payload: TransferRequest,
        session: AsyncSession = Depends(get_session),
        user: User = Depends(auth.get_current_user),
    ) -> dict:
        try:
            return await transfer_student_group(
                session,
                telegram_id=user.telegram_id,
                direction=payload.direction,
                target_slot=payload.target_slot.upper(),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    return router
