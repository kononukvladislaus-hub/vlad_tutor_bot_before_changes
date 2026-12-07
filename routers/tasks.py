from typing import AsyncGenerator, Literal
import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from database import (
    BOOK_VARIANTS,
    BookAuthor,
    Database,
    PracticeMode,
    Task,
    TaskSubject,
    Topic,
    User,
    get_book_task_by_public_id,
    get_book_task_numbers,
    get_book_tasks,
    get_book_variants,
    get_latest_task_attempt,
    get_solution_by_task_id,
    get_tasks_by_topic,
    get_topics_with_task_counts,
    is_part1_task,
    kim_task_count,
    save_solution,
    serialize_book_task,
    submit_task_answer,
)
from services.llm import (
    LLMNotConfiguredError,
    LLMServiceError,
    generate_task_solution,
    normalize_task_content_for_llm,
)
from services.webapp_auth import AuthenticatedTelegramUser, build_webapp_auth_dependencies

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["tasks"])


class TopicOut(BaseModel):
    id: int
    name: str
    parent_id: int | None
    subject: str
    sort_order: int
    task_count: int


class TaskOut(BaseModel):
    id: int
    topic_id: int | None = None
    content_html: str
    answer: str | None
    source_type: str | None = None
    book_author: str | None = None
    book_year: int | None = None
    variant_number: int | None = None
    task_number: int | None = None
    subject: str | None = None


class TasksResponse(BaseModel):
    items: list[TaskOut]
    total: int
    limit: int
    offset: int


class BookVariantOut(BaseModel):
    variant_number: int
    book_year: int
    book_author: str
    task_count: int
    label: str


class BookTaskNumberOut(BaseModel):
    task_number: int
    book_year: int
    book_author: str
    variant_count: int
    label: str


class SubmitAnswerRequest(BaseModel):
    answer: str = Field(..., min_length=1, max_length=512)
    telegram_id: int | None = None
    username: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    session_id: int | None = None
    practice_mode: str | None = None


class SubmitAnswerResponse(BaseModel):
    feedback: str
    is_correct: bool | None
    auto_check: bool
    attempt_id: int
    session_id: int | None = None
    practice_mode: str | None = None


class TaskSolutionResponse(BaseModel):
    solution: str
    cached: bool = False
    is_correct: bool | None = None


class TaskErrorReportRequest(BaseModel):
    comment: str = Field(..., min_length=3, max_length=2000)


class TaskErrorReportResponse(BaseModel):
    ok: bool
    delivered: bool


class PublicConfigResponse(BaseModel):
    author_telegram_url: str
    webapp_build: str = ""
    webapp_dist_dir: str = ""


def create_tasks_router(db: Database) -> APIRouter:
    async def get_session() -> AsyncGenerator[AsyncSession, None]:
        async for session in db.get_session():
            yield session

    auth = build_webapp_auth_dependencies(get_session)

    @router.get("/topics", response_model=list[TopicOut])
    async def list_topics(
        subject: TaskSubject = Query(default=TaskSubject.PHYSICS),
        session: AsyncSession = Depends(get_session),
    ) -> list[TopicOut]:
        topics = await get_topics_with_task_counts(session, subject)
        return [TopicOut(**topic) for topic in topics]

    @router.get("/books/variants", response_model=list[BookVariantOut])
    async def list_book_variants(
        subject: TaskSubject = Query(...),
        year: int | None = Query(default=None, ge=2020, le=2100),
        book_author: BookAuthor | None = Query(default=None),
        session: AsyncSession = Depends(get_session),
    ) -> list[BookVariantOut]:
        variants = await get_book_variants(
            session,
            subject,
            book_year=year,
            book_author=book_author,
        )
        return [BookVariantOut(**item) for item in variants]

    @router.get("/books/task_numbers", response_model=list[BookTaskNumberOut])
    async def list_book_task_numbers(
        subject: TaskSubject = Query(...),
        year: int | None = Query(default=None, ge=2020, le=2100),
        book_author: BookAuthor | None = Query(default=None),
        session: AsyncSession = Depends(get_session),
    ) -> list[BookTaskNumberOut]:
        task_numbers = await get_book_task_numbers(
            session,
            subject,
            book_year=year,
            book_author=book_author,
        )
        return [BookTaskNumberOut(**item) for item in task_numbers]

    @router.get("/tasks", response_model=TasksResponse)
    async def list_tasks(
        source: Literal["fipi", "book"] = Query(default="fipi"),
        subject: TaskSubject = Query(default=TaskSubject.PHYSICS),
        topic_id: int | None = Query(default=None, ge=1),
        variant: int | None = Query(default=None, ge=1, le=BOOK_VARIANTS),
        task_number: int | None = Query(default=None, ge=1, le=30),
        year: int | None = Query(default=None, ge=2020, le=2100),
        book_author: BookAuthor | None = Query(default=None),
        limit: int = Query(10, ge=1, le=100),
        offset: int = Query(0, ge=0),
        session: AsyncSession = Depends(get_session),
    ) -> TasksResponse:
        if source == "book":
            max_task_number = kim_task_count(subject)
            if task_number is not None and task_number > max_task_number:
                raise HTTPException(
                    status_code=400,
                    detail=f"task_number must be between 1 and {max_task_number}",
                )
            if variant is None and task_number is None:
                raise HTTPException(
                    status_code=400,
                    detail="Provide variant or task_number for source=book",
                )

            tasks, total = await get_book_tasks(
                session,
                subject,
                variant_number=variant,
                task_number=task_number,
                book_year=year,
                book_author=book_author,
                limit=limit,
                offset=offset,
            )
            return TasksResponse(
                items=[TaskOut(**serialize_book_task(task)) for task in tasks],
                total=total,
                limit=limit,
                offset=offset,
            )

        if topic_id is None:
            raise HTTPException(status_code=400, detail="topic_id is required for source=fipi")

        tasks, total = await get_tasks_by_topic(
            session,
            topic_id,
            subject,
            limit,
            offset,
        )

        topic_result = await session.get(Topic, topic_id)
        if topic_result is None or topic_result.subject != subject:
            raise HTTPException(status_code=404, detail="Topic not found")

        return TasksResponse(
            items=[_serialize_fipi_task(task) for task in tasks],
            total=total,
            limit=limit,
            offset=offset,
        )

    @router.post("/tasks/{task_id}/submit", response_model=SubmitAnswerResponse)
    async def submit_answer(
        task_id: int,
        payload: SubmitAnswerRequest,
        session: AsyncSession = Depends(get_session),
        user: User = Depends(auth.get_current_user),
    ) -> SubmitAnswerResponse:
        try:
            resolved_mode = None
            if payload.practice_mode:
                resolved_mode = PracticeMode(payload.practice_mode)

            result = await submit_task_answer(
                session,
                task_id=task_id,
                user_answer=payload.answer,
                telegram_id=user.telegram_id,
                username=user.username or payload.username,
                first_name=user.first_name or payload.first_name,
                last_name=user.last_name or payload.last_name,
                session_id=payload.session_id,
                practice_mode=resolved_mode,
            )
        except ValueError as exc:
            detail = str(exc)
            status_code = 404 if detail == "Task not found" else 400
            raise HTTPException(status_code=status_code, detail=detail) from exc

        return SubmitAnswerResponse(**result)

    @router.get("/tasks/{task_id}/solution", response_model=TaskSolutionResponse)
    async def get_task_solution(
        task_id: int,
        student_answer: str | None = Query(default=None, max_length=512),
        session: AsyncSession = Depends(get_session),
        tg_user: AuthenticatedTelegramUser | None = Depends(auth.get_optional_telegram_user),
    ) -> TaskSolutionResponse:
        telegram_id = tg_user.id if tg_user is not None else None
        book_task = await get_book_task_by_public_id(session, task_id)
        if book_task is not None:
            exam_part = (
                1
                if is_part1_task(book_task.subject, book_task.task_number)
                else 2
            )
            return await _generate_solution_response(
                session,
                task_id=task_id,
                task_text=normalize_task_content_for_llm(book_task.content_html),
                topic_name=(
                    f"Сборник {book_task.book_author.value}, "
                    f"вариант {book_task.variant_number}, "
                    f"задание №{book_task.task_number}"
                ),
                reference_answer=book_task.answer,
                student_answer=student_answer,
                telegram_id=telegram_id,
                exam_part=exam_part,
                subject=book_task.subject,
            )

        task = await session.get(Task, task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found")

        topic = await session.get(Topic, task.topic_id)
        topic_name = topic.name if topic else "Без темы"
        return await _generate_solution_response(
            session,
            task_id=task_id,
            task_text=normalize_task_content_for_llm(task.content_html),
            topic_name=topic_name,
            reference_answer=task.answer,
            student_answer=student_answer,
            telegram_id=telegram_id,
            exam_part=None,
            subject=task.subject,
        )

    @router.get("/config/public", response_model=PublicConfigResponse)
    async def public_config() -> PublicConfigResponse:
        from services.author_contact import author_telegram_url
        from services.webapp_static import WEBAPP_DIST_DIR, webapp_build_version

        return PublicConfigResponse(
            author_telegram_url=author_telegram_url(),
            webapp_build=webapp_build_version(),
            webapp_dist_dir=str(WEBAPP_DIST_DIR),
        )

    @router.post("/tasks/{task_id}/report", response_model=TaskErrorReportResponse)
    async def report_task_error(
        task_id: int,
        payload: TaskErrorReportRequest,
        session: AsyncSession = Depends(get_session),
        user: User = Depends(auth.get_current_user),
    ) -> TaskErrorReportResponse:
        from services.telegram_notify import notify_admin_task_error_report

        comment = payload.comment.strip()
        if len(comment) < 3:
            raise HTTPException(status_code=400, detail="Comment is too short")

        book_task = await get_book_task_by_public_id(session, task_id)
        if book_task is not None:
            delivered = await notify_admin_task_error_report(
                user=user,
                comment=comment,
                task_public_id=task_id,
                book_task_id=book_task.id,
                variant_number=book_task.variant_number,
                task_number=book_task.task_number,
                book_author=book_task.book_author.value,
                book_year=book_task.book_year,
                source_type=book_task.source_type.value,
            )
            return TaskErrorReportResponse(ok=True, delivered=delivered)

        task = await session.get(Task, task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found")

        topic = await session.get(Topic, task.topic_id)
        enriched = comment
        if topic is not None:
            enriched = f"[тема: {topic.name}]\n{comment}"

        delivered = await notify_admin_task_error_report(
            user=user,
            comment=enriched,
            task_public_id=task_id,
            book_task_id=None,
            variant_number=None,
            task_number=None,
            book_author=None,
            book_year=None,
            source_type="fipi",
        )
        return TaskErrorReportResponse(ok=True, delivered=delivered)

    return router


async def _generate_solution_response(
    session: AsyncSession,
    *,
    task_id: int,
    task_text: str,
    topic_name: str,
    reference_answer: str | None,
    student_answer: str | None,
    telegram_id: int | None,
    exam_part: int | None = None,
    subject: TaskSubject | None = None,
) -> TaskSolutionResponse:
    resolved_student_answer = (student_answer or "").strip()
    if not resolved_student_answer:
        attempt = await get_latest_task_attempt(
            session,
            task_id,
            telegram_id=telegram_id,
        )
        if attempt is not None:
            resolved_student_answer = attempt.user_answer.strip()

    if not resolved_student_answer:
        resolved_student_answer = "не указан"

    use_cache = resolved_student_answer == "не указан"

    if use_cache:
        cached_solution = await get_solution_by_task_id(session, task_id)
        if cached_solution is not None:
            return TaskSolutionResponse(
                solution=cached_solution.solution_text,
                cached=True,
                is_correct=None,
            )

    if not task_text.strip():
        raise HTTPException(status_code=400, detail="Task text is empty")

    try:
        generated = await asyncio.to_thread(
            generate_task_solution,
            task_text,
            topic_name,
            resolved_student_answer,
            reference_answer,
            exam_part=exam_part,
            subject=subject,
        )
    except LLMNotConfiguredError as exc:
        logger.error("LLM is not configured for task_id=%s: %s", task_id, exc)
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LLMServiceError as exc:
        logger.exception(
            "Failed to generate solution for task_id=%s: %s",
            task_id,
            exc,
        )
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    if use_cache:
        saved = await save_solution(session, task_id, generated.text)
        return TaskSolutionResponse(
            solution=saved.solution_text,
            cached=False,
            is_correct=generated.is_correct,
        )

    return TaskSolutionResponse(
        solution=generated.text,
        cached=False,
        is_correct=generated.is_correct,
    )


def _serialize_fipi_task(task: Task) -> TaskOut:
    return TaskOut(
        id=task.id,
        topic_id=task.topic_id,
        content_html=task.content_html,
        answer=task.answer,
        source_type="fipi",
        subject=task.subject.value,
    )
