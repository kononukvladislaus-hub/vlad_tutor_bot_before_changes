import logging
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from database import BookAuthor, Database, TaskSubject, User, book_task_internal_id
from services.assignments import list_student_assignments
from services.auth import AccessDenied
from services.sessions import (
    create_mock_exam_session,
    finish_mock_exam_session,
    get_session_for_user,
    serialize_session,
    submit_part2_solution,
    submit_session_for_review,
)
from services.telegram_notify import notify_admin_part2_review
from services.webapp_auth import build_webapp_auth_dependencies

logger = logging.getLogger(__name__)

SUBMISSIONS_DIR = (
    Path(__file__).resolve().parents[1] / "static" / "media" / "submissions"
)


class StartMockExamRequest(BaseModel):
    subject: TaskSubject
    book_author: BookAuthor
    book_year: int = Field(..., ge=2020, le=2100)
    variant_number: int = Field(..., ge=1, le=36)


class Part2SubmissionRequest(BaseModel):
    task_number: int = Field(..., ge=1, le=30)
    answer_text: str | None = Field(default=None, max_length=10000)
    attachment_url: str | None = Field(default=None, max_length=1024)
    book_task_id: int | None = None


class SessionOut(BaseModel):
    session_id: int
    mode: str
    subject: str
    source_type: str
    book_author: str | None
    book_year: int | None
    variant_number: int | None
    status: str
    part1_correct: int | None
    part1_total: int | None
    part1_primary_score: int | None
    part1_primary_max: int | None
    part2_primary_max: int
    test_score: float | None
    test_score_max: int | None
    part2_review_status: str
    started_at: str | None
    finished_at: str | None


class UploadOut(BaseModel):
    attachment_url: str


class MockExamAssignmentOut(BaseModel):
    assignment_id: int
    student_id: int
    student_telegram_id: int | None
    student_display_name: str
    subject: str
    book_author: str
    book_year: int
    variant_number: int
    status: str
    session_id: int | None
    note: str | None
    label: str
    created_at: str | None
    can_start_mock_exam: bool
    can_continue_mock_exam: bool


def create_sessions_router(db: Database) -> APIRouter:
    router = APIRouter(prefix="/api/sessions", tags=["sessions"])
    SUBMISSIONS_DIR.mkdir(parents=True, exist_ok=True)

    async def get_session():
        async for session in db.get_session():
            yield session

    auth = build_webapp_auth_dependencies(get_session)

    @router.get("/assignments", response_model=list[MockExamAssignmentOut])
    async def list_my_assignments(
        include_completed: bool = Query(default=False),
        session: AsyncSession = Depends(get_session),
        student: User = Depends(auth.require_student),
    ) -> list[MockExamAssignmentOut]:
        items = await list_student_assignments(
            session,
            student.telegram_id,
            include_completed=include_completed,
        )
        return [MockExamAssignmentOut(**item) for item in items]

    @router.post("/mock-exam", response_model=SessionOut)
    async def start_mock_exam(
        payload: StartMockExamRequest,
        session: AsyncSession = Depends(get_session),
        student: User = Depends(auth.require_student),
    ) -> SessionOut:
        try:
            practice_session = await create_mock_exam_session(
                session,
                telegram_id=student.telegram_id,
                subject=payload.subject,
                book_author=payload.book_author,
                book_year=payload.book_year,
                variant_number=payload.variant_number,
                username=student.username,
                first_name=student.first_name,
                last_name=student.last_name,
            )
        except AccessDenied as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except ValueError as exc:
            detail = str(exc)
            status_code = 403 if "not assigned" in detail.lower() else 400
            raise HTTPException(status_code=status_code, detail=detail) from exc

        return SessionOut(**serialize_session(practice_session))

    @router.get("/{session_id}", response_model=SessionOut)
    async def get_session_state(
        session_id: int,
        session: AsyncSession = Depends(get_session),
        student: User = Depends(auth.require_student),
    ) -> SessionOut:
        practice_session = await get_session_for_user(
            session,
            session_id,
            student.telegram_id,
        )
        if practice_session is None:
            raise HTTPException(status_code=404, detail="Session not found")
        return SessionOut(**serialize_session(practice_session))

    @router.post("/{session_id}/finish", response_model=SessionOut)
    async def finish_session(
        session_id: int,
        session: AsyncSession = Depends(get_session),
        student: User = Depends(auth.require_student),
    ) -> SessionOut:
        try:
            data = await finish_mock_exam_session(
                session,
                session_id,
                student.telegram_id,
            )
        except AccessDenied as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return SessionOut(**data)

    @router.post("/{session_id}/part2", response_model=dict)
    async def submit_part2(
        session_id: int,
        payload: Part2SubmissionRequest,
        session: AsyncSession = Depends(get_session),
        student: User = Depends(auth.require_student),
    ) -> dict:
        try:
            internal_book_task_id = None
            if payload.book_task_id is not None:
                internal_book_task_id = book_task_internal_id(payload.book_task_id)

            submission = await submit_part2_solution(
                session,
                session_id=session_id,
                telegram_id=student.telegram_id,
                task_number=payload.task_number,
                answer_text=payload.answer_text,
                attachment_url=payload.attachment_url,
                book_task_id=internal_book_task_id,
            )
        except AccessDenied as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return {
            "submission_id": submission.id,
            "status": submission.status.value,
            "task_number": submission.task_number,
        }

    @router.post("/{session_id}/part2/upload", response_model=UploadOut)
    async def upload_part2_attachment(
        session_id: int,
        task_number: int = Query(..., ge=1, le=30),
        file: UploadFile = File(...),
        session: AsyncSession = Depends(get_session),
        student: User = Depends(auth.require_student),
    ) -> UploadOut:
        practice_session = await get_session_for_user(
            session,
            session_id,
            student.telegram_id,
        )
        if practice_session is None:
            raise HTTPException(status_code=404, detail="Session not found")

        if not file.content_type or not file.content_type.startswith("image/"):
            raise HTTPException(status_code=400, detail="Only image uploads are supported")

        suffix = Path(file.filename or "photo.jpg").suffix or ".jpg"
        filename = f"s{session_id}_t{task_number}_{uuid.uuid4().hex}{suffix}"
        target_dir = SUBMISSIONS_DIR / str(session_id)
        target_dir.mkdir(parents=True, exist_ok=True)
        target_path = target_dir / filename

        content = await file.read()
        if len(content) > 10 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="File is too large (max 10 MB)")

        target_path.write_bytes(content)
        attachment_url = f"/media/submissions/{session_id}/{filename}"
        return UploadOut(attachment_url=attachment_url)

    @router.post("/{session_id}/submit-for-review", response_model=dict)
    async def submit_for_review(
        session_id: int,
        session: AsyncSession = Depends(get_session),
        student: User = Depends(auth.require_student),
    ) -> dict:
        try:
            practice_session = await submit_session_for_review(
                session,
                session_id,
                student.telegram_id,
            )
            sent_messages = await notify_admin_part2_review(session, practice_session)
        except AccessDenied as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            logger.exception("Telegram notify failed for session_id=%s", session_id)
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        return {
            "session_id": practice_session.id,
            "part2_review_status": practice_session.part2_review_status.value,
            "part1_primary_score": practice_session.part1_primary_score,
            "part1_primary_max": practice_session.part1_primary_max,
            "test_score": practice_session.test_score,
            "admin_notified": sent_messages,
        }

    return router
