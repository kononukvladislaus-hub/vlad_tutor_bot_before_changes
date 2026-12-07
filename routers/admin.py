from datetime import datetime

from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from database import (
    BookAuthor,
    Database,
    SessionLocal,
    TaskSubject,
    TaskUsageMode,
    User,
    WorkTemplateType,
)
from services.manual_book_solution import set_manual_book_solution
from services.admin_sessions import (
    get_admin_session_detail,
    list_admin_sessions,
    score_admin_session,
)
from services.admin_tasks import (
    create_practice_task,
    delete_practice_task,
    list_practice_tasks,
)
from services.assignments import (
    cancel_assignment,
    create_mock_exam_assignment,
    list_admin_assignments,
)
from services.webapp_auth import build_webapp_auth_dependencies
from services.student_groups import (
    add_group_member,
    create_student_group,
    delete_student_group,
    ensure_direction_groups,
    list_student_groups,
    remove_group_member,
    update_group_weekly_schedule,
)
from services.task_import import import_practice_tasks_from_file
from services.telegram_notify import (
    notify_student_session_reviewed,
    notify_student_new_assignment,
    notify_students_about_new_assignments,
)
from services.work_assignments import assign_work_template
from services.work_templates import (
    create_work_template,
    delete_work_template,
    list_work_templates,
)
from services.admin_analytics import get_group_analytics, get_student_analytics
from services.schedule_events import (
    create_schedule_event,
    delete_schedule_event,
    list_admin_schedule_events,
    sync_group_weekly_events,
    update_schedule_event,
)


class AdminStudentOut(BaseModel):
    telegram_id: int | None
    username: str | None
    first_name: str | None
    last_name: str | None
    display_name: str


class AdminSessionItemOut(BaseModel):
    session_id: int
    student: AdminStudentOut
    subject: str
    book_author: str | None
    book_year: int | None
    variant_number: int | None
    label: str
    status: str
    part2_review_status: str
    review_status: str
    part1_primary_score: int | None
    part1_primary_max: int | None
    part1_correct: int | None
    part1_total: int | None
    test_score: float | None
    test_score_max: int | None
    started_at: str | None
    finished_at: str | None
    part2_submissions_count: int
    part2_pending_count: int


class Part1AttemptOut(BaseModel):
    attempt_id: int
    task_number: int
    user_answer: str
    is_correct: bool | None
    auto_check: bool
    primary_max: int
    reference_answer: str | None


class Part2SubmissionOut(BaseModel):
    submission_id: int
    task_number: int
    answer_text: str | None
    attachment_url: str | None
    status: str
    primary_score: int | None
    primary_max: int | None
    reference_answer: str | None
    teacher_comment: str | None
    created_at: str | None
    reviewed_at: str | None


class AdminSessionDetailOut(AdminSessionItemOut):
    part1_attempts: list[Part1AttemptOut]
    part2_submissions: list[Part2SubmissionOut]
    part2_primary_max: int


class ScoreItemIn(BaseModel):
    submission_id: int
    primary_score: int = Field(..., ge=0)
    teacher_comment: str | None = Field(default=None, max_length=2000)


class ScoreSessionRequest(BaseModel):
    scores: list[ScoreItemIn] = Field(..., min_length=1)
    notify_student: bool = True


class ScoreSessionResponse(BaseModel):
    session_id: int
    part2_review_status: str
    test_score: float | None
    test_score_max: int | None
    part1_primary_score: int | None
    part2_primary_score: int
    student_notified: bool


class AssignmentOut(BaseModel):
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
    work_template_id: int | None = None
    work_template_title: str | None = None
    group_id: int | None = None
    work_assignment_id: int | None = None
    created_at: str | None
    can_start_mock_exam: bool
    can_continue_mock_exam: bool


class CreateAssignmentRequest(BaseModel):
    student_telegram_id: int | None = None
    group_id: int | None = None
    work_template_id: int | None = None
    subject: TaskSubject | None = None
    book_author: BookAuthor | None = None
    book_year: int | None = Field(default=None, ge=2020, le=2100)
    variant_number: int | None = Field(default=None, ge=1, le=36)
    note: str | None = Field(default=None, max_length=512)


class AssignTemplateRequest(BaseModel):
    work_template_id: int
    student_telegram_id: int | None = None
    group_id: int | None = None
    note: str | None = Field(default=None, max_length=512)


class AssignTemplateErrorOut(BaseModel):
    student_telegram_id: int | None = None
    message: str


class AssignTemplateResponse(BaseModel):
    template_id: int
    template_title: str
    template_type: str
    assigned_count: int
    failed_count: int
    assignments: list[dict]
    errors: list[AssignTemplateErrorOut]
    notifications_sent: int = 0
    notifications_failed: int = 0
    notification_warnings: list[str] = Field(default_factory=list)


class WorkTemplateOut(BaseModel):
    template_id: int
    title: str
    subject: str
    type: str
    tasks_json: dict
    task_count: int
    description: str | None
    label: str
    created_at: str | None


class CreateWorkTemplateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    subject: TaskSubject
    type: WorkTemplateType
    tasks_json: dict = Field(default_factory=dict)
    description: str | None = Field(default=None, max_length=512)


class GroupMemberOut(BaseModel):
    member_id: int
    student_id: int
    student_telegram_id: int | None
    student_display_name: str
    joined_at: str | None
    role: str | None = None
    subscription_until: str | None = None
    subscription_until_display: str | None = None
    subscription_active: bool | None = None


class ExtendSubscriptionRequest(BaseModel):
    days: int | None = Field(default=None, ge=1, le=3650)
    until: str | None = Field(default=None, description="YYYY-MM-DD")


class SubscriptionOut(BaseModel):
    telegram_id: int
    role: str
    role_label: str
    first_name: str | None
    last_name: str | None
    username: str | None
    subscription_until: str | None
    subscription_until_display: str | None
    subscription_active: bool


class SubscriptionPricesOut(BaseModel):
    text: str


class SubscriptionPricesUpdateRequest(BaseModel):
    text: str = Field(..., max_length=8000)


class WeeklySlotOut(BaseModel):
    weekday: int
    time: str
    duration_min: int
    title: str
    weekday_label: str | None = None


class StudentGroupOut(BaseModel):
    group_id: int
    name: str
    description: str | None
    direction: str | None = None
    direction_label: str | None = None
    slot: str | None = None
    weekly_schedule: list[WeeklySlotOut] = Field(default_factory=list)
    member_count: int
    members: list[GroupMemberOut]
    created_at: str | None


class CreateGroupRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=512)


class UpdateWeeklyScheduleRequest(BaseModel):
    weekly_schedule: list[dict] = Field(..., min_length=3, max_length=3)


class GroupMemberRequest(BaseModel):
    student_telegram_id: int


class AdminTaskOut(BaseModel):
    id: int
    subject: str
    topic: str
    number: int
    text: str
    image_url: str | None
    answer: str | None
    primary_max: int
    part: int
    usage_mode: str
    source: str
    solution_text: str | None
    created_at: str | None
    updated_at: str | None


class ImportTaskErrorOut(BaseModel):
    task_number: int | None = None
    line: int | None = None
    message: str


class ImportTasksResponse(BaseModel):
    imported_count: int
    failed_count: int
    total_parsed: int
    tasks: list[AdminTaskOut]
    errors: list[ImportTaskErrorOut]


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


class CreateScheduleEventRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    subject: str = Field(..., min_length=1, max_length=32)
    start_time: datetime
    end_time: datetime
    description: str | None = None
    group_id: int | None = None
    meeting_url: str | None = None


class UpdateScheduleEventRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    subject: str | None = Field(default=None, min_length=1, max_length=32)
    start_time: datetime | None = None
    end_time: datetime | None = None
    description: str | None = Field(default=None, max_length=2000)
    group_id: int | None = None
    clear_group: bool = False
    meeting_url: str | None = Field(default=None, max_length=1024)


async def _notify_created_assignments(
    assignments: list[dict],
    *,
    template_type: str | None = None,
) -> dict[str, int | list[str]]:
    try:
        return await notify_students_about_new_assignments(
            assignments,
            template_type=template_type,
        )
    except Exception:
        return {"sent": 0, "failed": len(assignments), "warnings": []}


def create_admin_router(db: Database) -> APIRouter:
    router = APIRouter(prefix="/api/admin", tags=["admin"])

    async def get_session():
        async for session in db.get_session():
            yield session

    auth = build_webapp_auth_dependencies(get_session)

    @router.get("/sessions", response_model=list[AdminSessionItemOut])
    async def admin_list_sessions(
        review_status: Literal["all", "pending", "reviewed"] = Query(default="all"),
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> list[AdminSessionItemOut]:
        items = await list_admin_sessions(session, review_status=review_status)
        return [AdminSessionItemOut(**item) for item in items]

    @router.get("/sessions/{session_id}", response_model=AdminSessionDetailOut)
    async def admin_get_session(
        session_id: int,
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> AdminSessionDetailOut:
        detail = await get_admin_session_detail(session, session_id)
        if detail is None:
            raise HTTPException(status_code=404, detail="Session not found")
        return AdminSessionDetailOut(**detail)

    @router.post("/sessions/{session_id}/score", response_model=ScoreSessionResponse)
    async def admin_score_session(
        session_id: int,
        payload: ScoreSessionRequest,
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> ScoreSessionResponse:
        try:
            result = await score_admin_session(
                session,
                session_id,
                [item.model_dump() for item in payload.scores],
                notify_student=payload.notify_student,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        student_notified = False
        if payload.notify_student and result.get("student_telegram_id"):
            try:
                detail = await get_admin_session_detail(session, session_id)
                if detail is not None:
                    await notify_student_session_reviewed(
                        result["student_telegram_id"],
                        detail,
                    )
                    student_notified = True
            except Exception:
                student_notified = False

        return ScoreSessionResponse(
            session_id=result["session_id"],
            part2_review_status=result["part2_review_status"],
            test_score=result["test_score"],
            test_score_max=result["test_score_max"],
            part1_primary_score=result["part1_primary_score"],
            part2_primary_score=result["part2_primary_score"],
            student_notified=student_notified,
        )

    @router.get("/assignments", response_model=list[AssignmentOut])
    async def admin_list_assignments(
        student_telegram_id: int | None = Query(default=None),
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> list[AssignmentOut]:
        items = await list_admin_assignments(
            session,
            student_telegram_id=student_telegram_id,
        )
        return [AssignmentOut(**item) for item in items]

    @router.post("/assignments", response_model=AssignmentOut | AssignTemplateResponse)
    async def admin_create_assignment(
        payload: CreateAssignmentRequest,
        session: AsyncSession = Depends(get_session),
        admin: User = Depends(auth.require_admin),
    ):
        try:
            if payload.work_template_id is not None:
                result = await assign_work_template(
                    session,
                    template_id=payload.work_template_id,
                    assigned_by_id=admin.id,
                    student_telegram_id=payload.student_telegram_id,
                    group_id=payload.group_id,
                    note=payload.note,
                )
                template = result["template"]
                notifications = await _notify_created_assignments(
                    result["assignments"],
                    template_type=template["type"],
                )
                return AssignTemplateResponse(
                    template_id=template["template_id"],
                    template_title=template["title"],
                    template_type=template["type"],
                    assigned_count=result["assigned_count"],
                    failed_count=result["failed_count"],
                    assignments=result["assignments"],
                    errors=[
                        AssignTemplateErrorOut(**item) for item in result["errors"]
                    ],
                    notifications_sent=int(notifications.get("sent", 0)),
                    notifications_failed=int(notifications.get("failed", 0)),
                    notification_warnings=list(notifications.get("warnings", [])),
                )

            if payload.group_id is not None:
                from services.student_groups import get_group_member_telegram_ids

                telegram_ids = await get_group_member_telegram_ids(session, payload.group_id)
                if payload.subject is None or payload.book_author is None:
                    raise ValueError("subject and book_author are required for group assignment")
                if payload.book_year is None or payload.variant_number is None:
                    raise ValueError("book_year and variant_number are required")

                from services.assignments import serialize_assignment

                assignments = []
                errors = []
                for student_telegram_id in telegram_ids:
                    try:
                        assignment = await create_mock_exam_assignment(
                            session,
                            student_telegram_id=student_telegram_id,
                            subject=payload.subject,
                            book_author=payload.book_author,
                            book_year=payload.book_year,
                            variant_number=payload.variant_number,
                            assigned_by_id=admin.id,
                            note=payload.note,
                        )
                        assignment.group_id = payload.group_id
                        await session.commit()
                        await session.refresh(assignment, attribute_names=["student"])
                        assignments.append(serialize_assignment(assignment))
                    except ValueError as exc:
                        errors.append(
                            {
                                "student_telegram_id": student_telegram_id,
                                "message": str(exc),
                            }
                        )

                if not assignments:
                    raise ValueError(
                        errors[0]["message"] if errors else "No assignments created",
                    )
                notifications = await _notify_created_assignments(
                    assignments,
                    template_type="mock_exam",
                )
                return AssignTemplateResponse(
                    template_id=0,
                    template_title="Пробник (без шаблона)",
                    template_type="mock_exam",
                    assigned_count=len(assignments),
                    failed_count=len(errors),
                    assignments=assignments,
                    errors=[AssignTemplateErrorOut(**item) for item in errors],
                    notifications_sent=int(notifications.get("sent", 0)),
                    notifications_failed=int(notifications.get("failed", 0)),
                    notification_warnings=list(notifications.get("warnings", [])),
                )

            if payload.student_telegram_id is None:
                raise ValueError("Provide student_telegram_id, group_id or work_template_id")
            if (
                payload.subject is None
                or payload.book_author is None
                or payload.book_year is None
                or payload.variant_number is None
            ):
                raise ValueError(
                    "subject, book_author, book_year and variant_number are required",
                )

            assignment = await create_mock_exam_assignment(
                session,
                student_telegram_id=payload.student_telegram_id,
                subject=payload.subject,
                book_author=payload.book_author,
                book_year=payload.book_year,
                variant_number=payload.variant_number,
                assigned_by_id=admin.id,
                note=payload.note,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        from services.assignments import serialize_assignment

        await session.refresh(assignment, attribute_names=["student", "work_template"])
        serialized = serialize_assignment(assignment)
        await notify_student_new_assignment(serialized, template_type="mock_exam")
        return AssignmentOut(**serialized)

    @router.post("/assignments/from-template", response_model=AssignTemplateResponse)
    async def admin_assign_from_template(
        payload: AssignTemplateRequest,
        session: AsyncSession = Depends(get_session),
        admin: User = Depends(auth.require_admin),
    ) -> AssignTemplateResponse:
        try:
            result = await assign_work_template(
                session,
                template_id=payload.work_template_id,
                assigned_by_id=admin.id,
                student_telegram_id=payload.student_telegram_id,
                group_id=payload.group_id,
                note=payload.note,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        template = result["template"]
        notifications = await _notify_created_assignments(
            result["assignments"],
            template_type=template["type"],
        )
        return AssignTemplateResponse(
            template_id=template["template_id"],
            template_title=template["title"],
            template_type=template["type"],
            assigned_count=result["assigned_count"],
            failed_count=result["failed_count"],
            assignments=result["assignments"],
            errors=[AssignTemplateErrorOut(**item) for item in result["errors"]],
            notifications_sent=int(notifications.get("sent", 0)),
            notifications_failed=int(notifications.get("failed", 0)),
            notification_warnings=list(notifications.get("warnings", [])),
        )

    @router.get("/templates", response_model=list[WorkTemplateOut])
    async def admin_list_templates(
        subject: TaskSubject | None = Query(default=None),
        template_type: WorkTemplateType | None = Query(default=None),
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> list[WorkTemplateOut]:
        items = await list_work_templates(
            session,
            subject=subject,
            template_type=template_type,
        )
        return [WorkTemplateOut(**item) for item in items]

    @router.post("/templates", response_model=WorkTemplateOut)
    async def admin_create_template(
        payload: CreateWorkTemplateRequest,
        session: AsyncSession = Depends(get_session),
        admin: User = Depends(auth.require_admin),
    ) -> WorkTemplateOut:
        try:
            item = await create_work_template(
                session,
                title=payload.title,
                subject=payload.subject,
                template_type=payload.type,
                tasks_json=payload.tasks_json,
                description=payload.description,
                created_by_id=admin.id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return WorkTemplateOut(**item)

    @router.delete("/templates/{template_id}", response_model=WorkTemplateOut)
    async def admin_delete_template(
        template_id: int,
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> WorkTemplateOut:
        item = await delete_work_template(session, template_id)

        if item is None:
            raise HTTPException(status_code=404, detail="Template not found")
        return WorkTemplateOut(**item)

    @router.get("/groups", response_model=list[StudentGroupOut])
    async def admin_list_groups(
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> list[StudentGroupOut]:
        items = await list_student_groups(session)
        return [StudentGroupOut(**item) for item in items]

    @router.post("/groups", response_model=StudentGroupOut)
    async def admin_create_group(
        payload: CreateGroupRequest,
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> StudentGroupOut:
        try:
            item = await create_student_group(
                session,
                name=payload.name,
                description=payload.description,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return StudentGroupOut(**item)

    @router.delete("/groups/{group_id}", response_model=StudentGroupOut)
    async def admin_delete_group(
        group_id: int,
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> StudentGroupOut:
        item = await delete_student_group(session, group_id)

        if item is None:
            raise HTTPException(status_code=404, detail="Group not found")
        return StudentGroupOut(**item)

    @router.post("/groups/{group_id}/members", response_model=StudentGroupOut)
    async def admin_add_group_member(
        group_id: int,
        payload: GroupMemberRequest,
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> StudentGroupOut:
        try:
            item = await add_group_member(
                session,
                group_id=group_id,
                student_telegram_id=payload.student_telegram_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return StudentGroupOut(**item)

    @router.delete("/groups/{group_id}/members/{student_telegram_id}", response_model=StudentGroupOut)
    async def admin_remove_group_member(
        group_id: int,
        student_telegram_id: int,
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> StudentGroupOut:
        try:
            item = await remove_group_member(
                session,
                group_id=group_id,
                student_telegram_id=student_telegram_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return StudentGroupOut(**item)

    @router.post(
        "/students/{student_telegram_id}/subscription",
        response_model=SubscriptionOut,
    )
    async def admin_extend_subscription(
        student_telegram_id: int,
        payload: ExtendSubscriptionRequest,
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> SubscriptionOut:
        from datetime import datetime

        from services.subscription import (
            default_subscription_days,
            extend_subscription,
            format_subscription_until,
            subscription_public_payload,
        )

        until_date = None
        if payload.until:
            try:
                until_date = datetime.strptime(payload.until.strip(), "%Y-%m-%d").date()
            except ValueError as exc:
                raise HTTPException(
                    status_code=400,
                    detail="until must be YYYY-MM-DD",
                ) from exc

        days = payload.days
        if until_date is None and days is None:
            days = default_subscription_days()

        try:
            user = await extend_subscription(
                session,
                telegram_id=student_telegram_id,
                days=days,
                until=until_date,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if user is None:
            raise HTTPException(status_code=404, detail="User not found")

        public = subscription_public_payload(user)
        return SubscriptionOut(
            telegram_id=user.telegram_id,
            role=public["role"],
            role_label=public["role_label"],
            first_name=user.first_name,
            last_name=user.last_name,
            username=user.username,
            subscription_until=public["subscription_until"],
            subscription_until_display=public["subscription_until_display"]
            or format_subscription_until(user.subscription_until),
            subscription_active=public["subscription_active"],
        )

    @router.get("/settings/subscription-prices", response_model=SubscriptionPricesOut)
    async def admin_get_subscription_prices(
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> SubscriptionPricesOut:
        from services.app_settings import get_subscription_prices_text

        text = await get_subscription_prices_text(session)
        return SubscriptionPricesOut(text=text)

    @router.put("/settings/subscription-prices", response_model=SubscriptionPricesOut)
    async def admin_put_subscription_prices(
        payload: SubscriptionPricesUpdateRequest,
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> SubscriptionPricesOut:
        from services.app_settings import set_subscription_prices_text

        text = await set_subscription_prices_text(session, payload.text)
        return SubscriptionPricesOut(text=text)

    @router.delete("/assignments/{assignment_id}", response_model=AssignmentOut)
    async def admin_cancel_assignment(
        assignment_id: int,
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> AssignmentOut:
        try:
            assignment = await cancel_assignment(session, assignment_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        from services.assignments import serialize_assignment

        await session.refresh(assignment, attribute_names=["student"])
        return AssignmentOut(**serialize_assignment(assignment))

    @router.get("/tasks", response_model=list[AdminTaskOut])
    async def admin_list_tasks(
        subject: TaskSubject | None = Query(default=None),
        topic: str | None = Query(default=None),
        part: int | None = Query(default=None, ge=1, le=2),
        usage_mode: TaskUsageMode | None = Query(default=None),
        limit: int = Query(default=100, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> list[AdminTaskOut]:
        items = await list_practice_tasks(
            session,
            subject=subject,
            topic=topic,
            part=part,
            usage_mode=usage_mode,
            limit=limit,
            offset=offset,
        )
        return [AdminTaskOut(**item) for item in items]

    @router.post("/tasks", response_model=AdminTaskOut)
    async def admin_create_task(
        subject: TaskSubject = Form(...),
        topic: str = Form(..., min_length=1, max_length=255),
        number: int = Form(..., ge=1, le=30),
        text: str = Form(..., min_length=1),
        part: int = Form(..., ge=1, le=2),
        usage_mode: TaskUsageMode = Form(default=TaskUsageMode.PRACTICE),
        answer: str | None = Form(default=None),
        primary_max: int | None = Form(default=None, ge=1, le=4),
        solution_text: str | None = Form(default=None),
        image: UploadFile | None = File(default=None),
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> AdminTaskOut:
        try:
            image_bytes: bytes | None = None
            if image is not None and image.filename:
                image_bytes = await image.read()
            item = await create_practice_task(
                session,
                subject=subject,
                topic=topic,
                task_number=number,
                text=text,
                part=part,
                usage_mode=usage_mode,
                answer=answer,
                primary_max=primary_max,
                solution_text=solution_text,
                image_bytes=image_bytes,
                image_content_type=image.content_type if image else None,
                image_filename=image.filename if image else None,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return AdminTaskOut(**item)

    @router.post("/tasks/import", response_model=ImportTasksResponse)
    async def admin_import_tasks(
        subject: TaskSubject = Form(...),
        usage_mode: TaskUsageMode = Form(default=TaskUsageMode.PRACTICE),
        default_topic: str = Form(default="Импорт", min_length=1, max_length=255),
        file: UploadFile = File(...),
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> ImportTasksResponse:
        try:
            if not file.filename:
                raise ValueError("File is required")

            content = await file.read()
            result = await import_practice_tasks_from_file(
                session,
                content=content,
                filename=file.filename,
                subject=subject,
                usage_mode=usage_mode,
                default_topic=default_topic.strip(),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return ImportTasksResponse(
            imported_count=result["imported_count"],
            failed_count=result["failed_count"],
            total_parsed=result["total_parsed"],
            tasks=[AdminTaskOut(**item) for item in result["tasks"]],
            errors=[ImportTaskErrorOut(**item) for item in result["errors"]],
        )

    @router.delete("/tasks/{task_id}", response_model=AdminTaskOut)
    async def admin_delete_task(
        task_id: int,
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> AdminTaskOut:
        item = await delete_practice_task(session, task_id)

        if item is None:
            raise HTTPException(status_code=404, detail="Task not found")
        return AdminTaskOut(**item)

    @router.get("/analytics/groups/{group_id}")
    async def admin_group_analytics(
        group_id: int,
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> dict:
        payload = await get_group_analytics(session, group_id)

        if payload is None:
            raise HTTPException(status_code=404, detail="Group not found")
        return payload

    @router.get("/analytics/students/{student_id}")
    async def admin_student_analytics(
        student_id: int,
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> dict:
        payload = await get_student_analytics(session, student_id)

        if payload is None:
            raise HTTPException(status_code=404, detail="Student not found")
        return payload

    @router.get("/schedule", response_model=list[ScheduleEventOut])
    async def admin_list_schedule(
        include_past: bool = Query(default=True),
        group_id: int | None = Query(default=None),
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> list[ScheduleEventOut]:
        items = await list_admin_schedule_events(
            session,
            include_past=include_past,
            group_id=group_id,
        )
        return [ScheduleEventOut(**item) for item in items]

    @router.post("/schedule", response_model=ScheduleEventOut)
    async def admin_create_schedule(
        payload: CreateScheduleEventRequest,
        session: AsyncSession = Depends(get_session),
        admin: User = Depends(auth.require_admin),
    ) -> ScheduleEventOut:
        try:
            item = await create_schedule_event(
                session,
                title=payload.title,
                subject=payload.subject,
                start_time=payload.start_time,
                end_time=payload.end_time,
                description=payload.description,
                group_id=payload.group_id,
                meeting_url=payload.meeting_url,
                created_by_id=admin.id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return ScheduleEventOut(**item)

    @router.patch("/schedule/{event_id}", response_model=ScheduleEventOut)
    async def admin_update_schedule(
        event_id: int,
        payload: UpdateScheduleEventRequest,
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> ScheduleEventOut:
        try:
            item = await update_schedule_event(
                session,
                event_id,
                title=payload.title,
                subject=payload.subject,
                start_time=payload.start_time,
                end_time=payload.end_time,
                description=payload.description,
                group_id=payload.group_id,
                meeting_url=payload.meeting_url,
                clear_group=payload.clear_group,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if item is None:
            raise HTTPException(status_code=404, detail="Event not found")
        return ScheduleEventOut(**item)

    @router.delete("/schedule/{event_id}", response_model=ScheduleEventOut)
    async def admin_delete_schedule(
        event_id: int,
        session: AsyncSession = Depends(get_session),
        _admin: User = Depends(auth.require_admin),
    ) -> ScheduleEventOut:
        item = await delete_schedule_event(session, event_id)

        if item is None:
            raise HTTPException(status_code=404, detail="Event not found")
        return ScheduleEventOut(**item)

    @router.put("/groups/{group_id}/weekly-schedule", response_model=StudentGroupOut)
    async def admin_update_group_weekly_schedule(
        group_id: int,
        payload: UpdateWeeklyScheduleRequest,
        session: AsyncSession = Depends(get_session),
        admin: User = Depends(auth.require_admin),
    ) -> StudentGroupOut:
        try:
            group = await update_group_weekly_schedule(
                session,
                group_id,
                payload.weekly_schedule,
            )
            await sync_group_weekly_events(
                session,
                group_id,
                weeks_ahead=4,
                created_by_id=admin.id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return StudentGroupOut(**group)

    @router.post("/groups/ensure-directions")
    async def admin_ensure_direction_groups(
        session: AsyncSession = Depends(get_session),
        admin: User = Depends(auth.require_admin),
    ) -> dict:
        groups = await ensure_direction_groups(session)
        synced = 0
        for group in groups:
            await sync_group_weekly_events(
                session,
                group["group_id"],
                weeks_ahead=4,
                created_by_id=admin.id,
            )
            synced += 1
        return {"groups": len(groups), "synced_schedules": synced}

    class ManualBookSolutionRequest(BaseModel):
        variant: int = Field(..., ge=1, le=30)
        task: int = Field(..., ge=1, le=32)
        solution: str = Field(..., min_length=1, description="Markdown-текст разбора")
        answer: str | None = Field(
            default=None,
            max_length=512,
            description="Явная правка ключа; по умолчанию берётся BookTask.answer из БД",
        )
        book_year: int = Field(default=2026, ge=2020, le=2030)
        sync_json: bool = True
        sync_keys: bool = True

    @router.post("/book-tasks/manual-solution")
    async def admin_set_manual_book_solution(
        payload: ManualBookSolutionRequest,
        _admin: User = Depends(auth.require_admin),
    ) -> dict:
        """Точечная ручная правка разбора; ключ из БД, если answer не передан."""
        db = SessionLocal()
        try:
            result = set_manual_book_solution(
                db,
                variant=payload.variant,
                task=payload.task,
                answer=payload.answer,
                solution_text=payload.solution,
                book_year=payload.book_year,
                book_author=BookAuthor.DEMIDOVA,
                sync_json=payload.sync_json,
                sync_keys=payload.sync_keys,
            )
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            db.close()
        return result.as_dict()

    return router
