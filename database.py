from __future__ import annotations

import enum
import os
import re
from datetime import datetime
from typing import AsyncGenerator

from dotenv import load_dotenv
from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    func,
    select,
)
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker
from sqlalchemy.types import JSON, TypeDecorator

load_dotenv()


def _build_children_map(topics: list[Topic]) -> dict[int, list[int]]:
    children_map: dict[int, list[int]] = {}
    for topic in topics:
        if topic.parent_id is not None:
            children_map.setdefault(topic.parent_id, []).append(topic.id)
    return children_map


def _collect_descendant_ids(topic_id: int, children_map: dict[int, list[int]]) -> list[int]:
    collected: list[int] = []
    stack = [topic_id]

    while stack:
        current = stack.pop()
        collected.append(current)
        stack.extend(children_map.get(current, []))

    return collected


PHYSICS_ROOT_SORT_ORDER: dict[int, int] = {
    1: 1,    # Механика
    44: 2,   # Молекулярная физика и термодинамика
    75: 3,   # Электродинамика
    132: 4,  # Квантовая физика
}


def kes_code_to_sort_order(code: str) -> int:
    parts = [int(part) for part in code.split(".") if part.isdigit()]
    order = 0
    for part in parts[:5]:
        order = order * 100 + part
    return order


def _compute_subtree_task_counts(
    topics: list[Topic],
    direct_counts: dict[int, int],
) -> dict[int, int]:
    children_map = _build_children_map(topics)
    memo: dict[int, int] = {}

    def dfs(topic_id: int) -> int:
        if topic_id in memo:
            return memo[topic_id]

        total = direct_counts.get(topic_id, 0)
        for child_id in children_map.get(topic_id, []):
            total += dfs(child_id)

        memo[topic_id] = total
        return total

    for topic in topics:
        dfs(topic.id)

    return memo


class UserRole(str, enum.Enum):
    USER = "user"
    STUDENT = "student"
    ADMIN = "admin"


class TaskSubject(str, enum.Enum):
    MATH = "math"
    PHYSICS = "physics"


def _task_subject_enum(name: str) -> Enum:
    return Enum(
        TaskSubject,
        name=name,
        native_enum=False,
        values_callable=lambda enum_cls: [member.value for member in enum_cls],
    )


class TaskSource(str, enum.Enum):
    FIPI = "fipi"
    YASHCHENKO = "yashchenko"
    DEMIDOVA = "demidova"
    AUTHOR = "author"


class TaskUsageMode(str, enum.Enum):
    MOCK_EXAM = "mock_exam"
    PRACTICE = "practice"


class SourceType(str, enum.Enum):
    FIPI = "fipi"
    BOOK = "book"
    AUTHOR = "author"


class SolutionSource(str, enum.Enum):
    """Происхождение разбора в book_task_solutions / task_solutions."""

    AI = "ai"
    OFFICIAL = "official"
    # Ручная выверенная правка (не затирается ИИ).
    MANUAL = "manual"


class BookAuthor(str, enum.Enum):
    DEMIDOVA = "demidova"
    YASHCHENKO = "yashchenko"


BOOK_TASK_ID_OFFSET = 2_000_000_000
BOOK_VARIANTS = 36
MATH_KIM_TASK_COUNT = 19
PHYSICS_KIM_TASK_COUNT = 26
MATH_PART1_LAST_TASK = 12
PHYSICS_PART1_LAST_TASK = 20
MATH_PART2_PRIMARY_POINTS: dict[int, int] = {
    13: 2,
    14: 3,
    15: 2,
    16: 2,
    17: 3,
    18: 4,
    19: 4,
}
PHYSICS_PART2_PRIMARY_POINTS: dict[int, int] = {
    21: 3,
    22: 2,
    23: 2,
    24: 3,
    25: 3,
    26: 4,
}
BOOK_YEARS = (2025, 2026)

SUBJECT_BOOK_AUTHOR: dict[TaskSubject, BookAuthor] = {
    TaskSubject.PHYSICS: BookAuthor.DEMIDOVA,
    TaskSubject.MATH: BookAuthor.YASHCHENKO,
}


def _book_author_enum(name: str) -> Enum:
    return Enum(
        BookAuthor,
        name=name,
        native_enum=False,
        values_callable=lambda enum_cls: [member.value for member in enum_cls],
    )


def _source_type_enum(name: str) -> Enum:
    return Enum(
        SourceType,
        name=name,
        native_enum=False,
        values_callable=lambda enum_cls: [member.value for member in enum_cls],
    )


def is_book_task_id(task_id: int) -> bool:
    return task_id >= BOOK_TASK_ID_OFFSET


def book_task_public_id(internal_id: int) -> int:
    return BOOK_TASK_ID_OFFSET + internal_id


def book_task_internal_id(public_id: int) -> int:
    return public_id - BOOK_TASK_ID_OFFSET


class HomeworkSubmissionStatus(str, enum.Enum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"


class PracticeMode(str, enum.Enum):
    DRILL = "drill"
    MOCK_EXAM = "mock_exam"

    @classmethod
    def _missing_(cls, value: object):
        """Принимает и value («drill»), и name («DRILL»), без учёта регистра."""
        if not isinstance(value, str):
            return None
        normalized = value.strip().lower().replace("-", "_")
        for member in cls:
            if member.value == normalized or member.name.lower() == normalized:
                return member
        return None


class _PracticeModeColumn(TypeDecorator):
    """Хранит value («drill»); на чтении принимает и name («DRILL»)."""

    impl = String(32)
    cache_ok = True

    def __init__(self, name: str = "practice_mode") -> None:
        super().__init__()
        self._enum_name = name

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, PracticeMode):
            return value.value
        if isinstance(value, str):
            return PracticeMode(value).value
        raise TypeError(f"Unexpected practice_mode value: {value!r}")

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return PracticeMode(value)


def _practice_mode_enum(name: str) -> _PracticeModeColumn:
    """Пишет/читает PracticeMode.value (drill / mock_exam), не name (DRILL)."""
    return _PracticeModeColumn(name=name)


class PracticeSessionStatus(str, enum.Enum):
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class Part2ReviewStatus(str, enum.Enum):
    NOT_REQUIRED = "not_required"
    PENDING = "pending"
    IN_REVIEW = "in_review"
    REVIEWED = "reviewed"


class Part2SubmissionStatus(str, enum.Enum):
    PENDING = "pending"
    REVIEWED = "reviewed"


class MockExamAssignmentStatus(str, enum.Enum):
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    SUBMITTED = "submitted"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class WorkTemplateType(str, enum.Enum):
    HOMEWORK = "homework"
    MOCK_EXAM = "mock_exam"


class WorkAssignmentStatus(str, enum.Enum):
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    SUBMITTED = "submitted"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True)
    username: Mapped[str | None] = mapped_column(String(255), nullable=True)
    first_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role", native_enum=False),
        default=UserRole.USER,
        server_default=UserRole.USER.value,
    )
    subscription_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    # Дата окончания подписки, по которой уже отправили напоминание «за 3 дня».
    subscription_reminder_for: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    submissions: Mapped[list[HomeworkSubmission]] = relationship(
        back_populates="student",
    )
    practice_sessions: Mapped[list[PracticeSession]] = relationship(
        back_populates="user",
    )
    mock_exam_assignments: Mapped[list[MockExamAssignment]] = relationship(
        back_populates="student",
        foreign_keys="MockExamAssignment.student_id",
    )
    group_memberships: Mapped[list[GroupMember]] = relationship(
        back_populates="student",
    )
    work_assignments: Mapped[list[WorkAssignment]] = relationship(
        back_populates="student",
        foreign_keys="WorkAssignment.student_id",
    )

    def __repr__(self) -> str:
        return f"<User id={self.id} telegram_id={self.telegram_id} role={self.role.value}>"


class AppSetting(Base):
    """Простые ключ-значение настройки (текст абонементов и т.п.)."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    def __repr__(self) -> str:
        return f"<AppSetting key={self.key!r}>"


class PracticeTask(Base):
    __tablename__ = "practice_tasks"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    subject: Mapped[TaskSubject] = mapped_column(
        _task_subject_enum("task_subject"),
        index=True,
    )
    source: Mapped[TaskSource] = mapped_column(
        Enum(TaskSource, name="task_source", native_enum=False),
        default=TaskSource.AUTHOR,
        server_default=TaskSource.AUTHOR.value,
    )
    topic: Mapped[str] = mapped_column(String(255), index=True)
    task_number: Mapped[int] = mapped_column(Integer, index=True)
    part: Mapped[int] = mapped_column(Integer, index=True)
    text: Mapped[str] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    solution_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    answer: Mapped[str | None] = mapped_column(String(512), nullable=True)
    primary_max: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    usage_mode: Mapped[TaskUsageMode] = mapped_column(
        Enum(TaskUsageMode, name="task_usage_mode", native_enum=False),
        default=TaskUsageMode.PRACTICE,
        server_default=TaskUsageMode.PRACTICE.value,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    def __repr__(self) -> str:
        return (
            f"<PracticeTask id={self.id} subject={self.subject.value} "
            f"topic={self.topic} number={self.task_number} part={self.part}>"
        )


class PracticeTaskAttempt(Base):
    __tablename__ = "practice_task_attempts"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    practice_task_id: Mapped[int] = mapped_column(
        ForeignKey("practice_tasks.id"),
        index=True,
    )
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"),
        nullable=True,
        index=True,
    )
    telegram_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)
    user_answer: Mapped[str] = mapped_column(String(512))
    is_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    auto_check: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    session_id: Mapped[int | None] = mapped_column(
        ForeignKey("practice_sessions.id"),
        nullable=True,
        index=True,
    )
    work_assignment_id: Mapped[int | None] = mapped_column(
        ForeignKey("work_assignments.id"),
        nullable=True,
        index=True,
    )
    practice_mode: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    practice_task: Mapped[PracticeTask] = relationship()
    session: Mapped["PracticeSession | None"] = relationship()
    work_assignment: Mapped["WorkAssignment | None"] = relationship(
        foreign_keys=[work_assignment_id],
    )

    def __repr__(self) -> str:
        return (
            f"<PracticeTaskAttempt id={self.id} task_id={self.practice_task_id} "
            f"work_assignment_id={self.work_assignment_id}>"
        )


class Topic(Base):
    __tablename__ = "topics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(512))
    subject: Mapped[TaskSubject] = mapped_column(
        _task_subject_enum("topic_subject"),
        default=TaskSubject.PHYSICS,
        server_default=TaskSubject.PHYSICS.value,
        index=True,
    )
    code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("topics.id"),
        nullable=True,
    )

    parent: Mapped[Topic | None] = relationship(
        remote_side="Topic.id",
        back_populates="children",
    )
    children: Mapped[list[Topic]] = relationship(
        back_populates="parent",
        cascade="all, delete-orphan",
    )
    tasks: Mapped[list[Task]] = relationship(
        back_populates="topic",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<Topic id={self.id} name={self.name}>"


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    topic_id: Mapped[int] = mapped_column(ForeignKey("topics.id"), index=True)
    subject: Mapped[TaskSubject] = mapped_column(
        _task_subject_enum("fipi_task_subject"),
        default=TaskSubject.PHYSICS,
        server_default=TaskSubject.PHYSICS.value,
        index=True,
    )
    content_html: Mapped[str] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(String(512), nullable=True)

    topic: Mapped[Topic] = relationship(back_populates="tasks")
    attempts: Mapped[list[TaskAttempt]] = relationship(back_populates="task")
    solution: Mapped[TaskSolution | None] = relationship(
        back_populates="task",
        uselist=False,
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<Task id={self.id} topic_id={self.topic_id}>"


class BookTask(Base):
    __tablename__ = "book_tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    subject: Mapped[TaskSubject] = mapped_column(
        _task_subject_enum("book_task_subject"),
        index=True,
    )
    source_type: Mapped[SourceType] = mapped_column(
        _source_type_enum("book_source_type"),
        default=SourceType.BOOK,
        server_default=SourceType.BOOK.value,
    )
    book_author: Mapped[BookAuthor] = mapped_column(
        _book_author_enum("book_author"),
        index=True,
    )
    book_year: Mapped[int] = mapped_column(Integer, index=True)
    variant_number: Mapped[int] = mapped_column(Integer, index=True)
    task_number: Mapped[int] = mapped_column(Integer, index=True)
    content_html: Mapped[str] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(String(512), nullable=True)

    attempts: Mapped[list[BookTaskAttempt]] = relationship(back_populates="task")
    solution: Mapped[BookTaskSolution | None] = relationship(
        back_populates="task",
        uselist=False,
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return (
            f"<BookTask id={self.id} {self.book_author.value} "
            f"{self.book_year} v{self.variant_number} t{self.task_number}>"
        )


class BookTaskAttempt(Base):
    __tablename__ = "book_task_attempts"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    book_task_id: Mapped[int] = mapped_column(ForeignKey("book_tasks.id"), index=True)
    telegram_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    session_id: Mapped[int | None] = mapped_column(
        ForeignKey("practice_sessions.id"),
        nullable=True,
        index=True,
    )
    practice_mode: Mapped[PracticeMode | None] = mapped_column(
        _practice_mode_enum("practice_mode"),
        nullable=True,
    )
    user_answer: Mapped[str] = mapped_column(String(512))
    is_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    auto_check: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    task: Mapped[BookTask] = relationship(back_populates="attempts")
    session: Mapped[PracticeSession | None] = relationship(back_populates="book_attempts")


class BookTaskSolution(Base):
    __tablename__ = "book_task_solutions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    book_task_id: Mapped[int] = mapped_column(
        ForeignKey("book_tasks.id"),
        unique=True,
        index=True,
    )
    solution_text: Mapped[str] = mapped_column(Text)
    solution_source: Mapped[str] = mapped_column(
        String(32),
        default=SolutionSource.AI.value,
        server_default=SolutionSource.AI.value,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    task: Mapped[BookTask] = relationship(back_populates="solution")


class TaskAttempt(Base):
    __tablename__ = "task_attempts"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id"), index=True)
    telegram_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    session_id: Mapped[int | None] = mapped_column(
        ForeignKey("practice_sessions.id"),
        nullable=True,
        index=True,
    )
    practice_mode: Mapped[PracticeMode | None] = mapped_column(
        _practice_mode_enum("practice_mode"),
        nullable=True,
    )
    user_answer: Mapped[str] = mapped_column(String(512))
    is_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    auto_check: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    task: Mapped[Task] = relationship(back_populates="attempts")
    session: Mapped[PracticeSession | None] = relationship(back_populates="task_attempts")

    def __repr__(self) -> str:
        return (
            f"<TaskAttempt id={self.id} task_id={self.task_id} "
            f"is_correct={self.is_correct}>"
        )


class TaskSolution(Base):
    __tablename__ = "task_solutions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(
        ForeignKey("tasks.id"),
        unique=True,
        index=True,
    )
    solution_text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    task: Mapped[Task] = relationship(back_populates="solution")

    def __repr__(self) -> str:
        return f"<TaskSolution id={self.id} task_id={self.task_id}>"


class Homework(Base):
    __tablename__ = "homeworks"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(255))
    subject: Mapped[TaskSubject] = mapped_column(
        _task_subject_enum("homework_subject"),
    )
    topic: Mapped[str] = mapped_column(String(255))
    tasks_ids: Mapped[list] = mapped_column(JSON, default=list)
    deadline: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    submissions: Mapped[list[HomeworkSubmission]] = relationship(
        back_populates="homework",
    )

    def __repr__(self) -> str:
        return f"<Homework id={self.id} title={self.title}>"


class HomeworkSubmission(Base):
    __tablename__ = "homework_submissions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    homework_id: Mapped[int] = mapped_column(ForeignKey("homeworks.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[HomeworkSubmissionStatus] = mapped_column(
        Enum(HomeworkSubmissionStatus, name="submission_status", native_enum=False),
        default=HomeworkSubmissionStatus.NOT_STARTED,
        server_default=HomeworkSubmissionStatus.NOT_STARTED.value,
    )
    score: Mapped[float | None] = mapped_column(Float, nullable=True)

    homework: Mapped[Homework] = relationship(back_populates="submissions")
    student: Mapped[User] = relationship(back_populates="submissions")

    def __repr__(self) -> str:
        return (
            f"<HomeworkSubmission id={self.id} "
            f"homework_id={self.homework_id} status={self.status.value}>"
        )


class PracticeSession(Base):
    __tablename__ = "practice_sessions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    mode: Mapped[PracticeMode] = mapped_column(
        _practice_mode_enum("practice_session_mode"),
        index=True,
    )
    subject: Mapped[TaskSubject] = mapped_column(
        _task_subject_enum("practice_session_subject"),
        index=True,
    )
    source_type: Mapped[SourceType] = mapped_column(
        _source_type_enum("practice_session_source"),
        default=SourceType.BOOK,
        server_default=SourceType.BOOK.value,
    )
    book_author: Mapped[BookAuthor | None] = mapped_column(
        _book_author_enum("practice_session_book_author"),
        nullable=True,
    )
    book_year: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    variant_number: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    topic_id: Mapped[int | None] = mapped_column(ForeignKey("topics.id"), nullable=True)
    task_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[PracticeSessionStatus] = mapped_column(
        Enum(PracticeSessionStatus, name="practice_session_status", native_enum=False),
        default=PracticeSessionStatus.IN_PROGRESS,
        server_default=PracticeSessionStatus.IN_PROGRESS.value,
        index=True,
    )
    part1_correct: Mapped[int | None] = mapped_column(Integer, nullable=True)
    part1_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    part1_primary_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    part1_primary_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    test_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    test_score_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    part2_review_status: Mapped[Part2ReviewStatus] = mapped_column(
        Enum(Part2ReviewStatus, name="part2_review_status", native_enum=False),
        default=Part2ReviewStatus.NOT_REQUIRED,
        server_default=Part2ReviewStatus.NOT_REQUIRED.value,
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    user: Mapped[User] = relationship(back_populates="practice_sessions")
    book_attempts: Mapped[list[BookTaskAttempt]] = relationship(back_populates="session")
    task_attempts: Mapped[list[TaskAttempt]] = relationship(back_populates="session")
    part2_submissions: Mapped[list[Part2Submission]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return (
            f"<PracticeSession id={self.id} mode={self.mode.value} "
            f"subject={self.subject.value} status={self.status.value}>"
        )


class Part2Submission(Base):
    __tablename__ = "part2_submissions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("practice_sessions.id"), index=True)
    book_task_id: Mapped[int | None] = mapped_column(
        ForeignKey("book_tasks.id"),
        nullable=True,
        index=True,
    )
    task_id: Mapped[int | None] = mapped_column(ForeignKey("tasks.id"), nullable=True, index=True)
    task_number: Mapped[int] = mapped_column(Integer, index=True)
    answer_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    attachment_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    status: Mapped[Part2SubmissionStatus] = mapped_column(
        Enum(Part2SubmissionStatus, name="part2_submission_status", native_enum=False),
        default=Part2SubmissionStatus.PENDING,
        server_default=Part2SubmissionStatus.PENDING.value,
        index=True,
    )
    primary_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    primary_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    teacher_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    session: Mapped[PracticeSession] = relationship(back_populates="part2_submissions")

    def __repr__(self) -> str:
        return (
            f"<Part2Submission id={self.id} session_id={self.session_id} "
            f"task_number={self.task_number} status={self.status.value}>"
        )


class MockExamAssignment(Base):
    __tablename__ = "mock_exam_assignments"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    assigned_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"),
        nullable=True,
        index=True,
    )
    subject: Mapped[TaskSubject] = mapped_column(
        _task_subject_enum("mock_exam_assignment_subject"),
        index=True,
    )
    book_author: Mapped[BookAuthor] = mapped_column(
        _book_author_enum("mock_exam_assignment_book_author"),
        index=True,
    )
    book_year: Mapped[int] = mapped_column(Integer, index=True)
    variant_number: Mapped[int] = mapped_column(Integer, index=True)
    status: Mapped[MockExamAssignmentStatus] = mapped_column(
        Enum(MockExamAssignmentStatus, name="mock_exam_assignment_status", native_enum=False),
        default=MockExamAssignmentStatus.ASSIGNED,
        server_default=MockExamAssignmentStatus.ASSIGNED.value,
        index=True,
    )
    session_id: Mapped[int | None] = mapped_column(
        ForeignKey("practice_sessions.id"),
        nullable=True,
        unique=True,
        index=True,
    )
    note: Mapped[str | None] = mapped_column(String(512), nullable=True)
    work_template_id: Mapped[int | None] = mapped_column(
        ForeignKey("work_templates.id"),
        nullable=True,
        index=True,
    )
    group_id: Mapped[int | None] = mapped_column(
        ForeignKey("student_groups.id"),
        nullable=True,
        index=True,
    )
    work_assignment_id: Mapped[int | None] = mapped_column(
        ForeignKey("work_assignments.id"),
        nullable=True,
        unique=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    student: Mapped[User] = relationship(
        back_populates="mock_exam_assignments",
        foreign_keys=[student_id],
    )
    assigned_by: Mapped[User | None] = relationship(foreign_keys=[assigned_by_id])
    session: Mapped[PracticeSession | None] = relationship(foreign_keys=[session_id])
    work_template: Mapped[WorkTemplate | None] = relationship(
        back_populates="mock_exam_assignments",
    )
    group: Mapped[StudentGroup | None] = relationship(back_populates="mock_exam_assignments")
    work_assignment: Mapped[WorkAssignment | None] = relationship(
        foreign_keys=[work_assignment_id],
    )

    def __repr__(self) -> str:
        return (
            f"<MockExamAssignment id={self.id} student_id={self.student_id} "
            f"{self.book_author.value} {self.book_year} v{self.variant_number} "
            f"status={self.status.value}>"
        )


class WorkTemplate(Base):
    __tablename__ = "work_templates"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(255))
    subject: Mapped[TaskSubject] = mapped_column(
        _task_subject_enum("work_template_subject"),
        index=True,
    )
    type: Mapped[WorkTemplateType] = mapped_column(
        Enum(WorkTemplateType, name="work_template_type", native_enum=False),
        index=True,
    )
    tasks_json: Mapped[dict] = mapped_column(JSON, default=dict)
    description: Mapped[str | None] = mapped_column(String(512), nullable=True)
    deadline: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"),
        nullable=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    created_by: Mapped[User | None] = relationship(foreign_keys=[created_by_id])
    work_assignments: Mapped[list[WorkAssignment]] = relationship(
        back_populates="work_template",
    )
    mock_exam_assignments: Mapped[list[MockExamAssignment]] = relationship(
        back_populates="work_template",
    )

    def __repr__(self) -> str:
        return (
            f"<WorkTemplate id={self.id} title={self.title!r} "
            f"type={self.type.value} subject={self.subject.value}>"
        )


class StudentGroup(Base):
    __tablename__ = "student_groups"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(String(512), nullable=True)
    # Направление обучения + слот А/Б (системные группы записи).
    direction: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    slot: Mapped[str | None] = mapped_column(String(8), nullable=True, index=True)
    # Ровно 3 вебинара в неделю: [{weekday, time, duration_min, title}, ...]
    weekly_schedule: Mapped[list | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    members: Mapped[list[GroupMember]] = relationship(
        back_populates="group",
        cascade="all, delete-orphan",
    )
    work_assignments: Mapped[list[WorkAssignment]] = relationship(
        back_populates="group",
    )
    mock_exam_assignments: Mapped[list[MockExamAssignment]] = relationship(
        back_populates="group",
    )
    schedule_events: Mapped[list["ScheduleEvent"]] = relationship(
        back_populates="group",
    )

    def __repr__(self) -> str:
        return f"<StudentGroup id={self.id} name={self.name!r}>"


class GroupMember(Base):
    __tablename__ = "group_members"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("student_groups.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    group: Mapped[StudentGroup] = relationship(back_populates="members")
    student: Mapped[User] = relationship(back_populates="group_memberships")


class EnrollmentRequestStatus(str, enum.Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"

    @classmethod
    def _missing_(cls, value: object):
        if not isinstance(value, str):
            return None
        normalized = value.strip().lower()
        for member in cls:
            if member.value == normalized or member.name.lower() == normalized:
                return member
        return None


def _enrollment_request_status_enum() -> Enum:
    return Enum(
        EnrollmentRequestStatus,
        name="enrollment_request_status",
        native_enum=False,
        values_callable=lambda enum_cls: [member.value for member in enum_cls],
    )


class EnrollmentRequest(Base):
    """Заявка на индивидуальное обучение или смену группы — ждёт одобрения админа."""

    __tablename__ = "enrollment_requests"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    action: Mapped[str] = mapped_column(String(32))  # enroll | transfer
    direction: Mapped[str] = mapped_column(String(32), index=True)
    target_slot: Mapped[str] = mapped_column(String(8))
    from_slot: Mapped[str | None] = mapped_column(String(8), nullable=True)
    status: Mapped[EnrollmentRequestStatus] = mapped_column(
        _enrollment_request_status_enum(),
        default=EnrollmentRequestStatus.PENDING,
        server_default=EnrollmentRequestStatus.PENDING.value,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    user: Mapped[User] = relationship()

    def __repr__(self) -> str:
        return f"<GroupMember group_id={self.group_id} student_id={self.student_id}>"


class WorkAssignment(Base):
    __tablename__ = "work_assignments"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    work_template_id: Mapped[int] = mapped_column(
        ForeignKey("work_templates.id"),
        index=True,
    )
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    assigned_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"),
        nullable=True,
        index=True,
    )
    group_id: Mapped[int | None] = mapped_column(
        ForeignKey("student_groups.id"),
        nullable=True,
        index=True,
    )
    status: Mapped[WorkAssignmentStatus] = mapped_column(
        Enum(WorkAssignmentStatus, name="work_assignment_status", native_enum=False),
        default=WorkAssignmentStatus.ASSIGNED,
        server_default=WorkAssignmentStatus.ASSIGNED.value,
        index=True,
    )
    session_id: Mapped[int | None] = mapped_column(
        ForeignKey("practice_sessions.id"),
        nullable=True,
        unique=True,
        index=True,
    )
    note: Mapped[str | None] = mapped_column(String(512), nullable=True)
    deadline: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    work_template: Mapped[WorkTemplate] = relationship(back_populates="work_assignments")
    student: Mapped[User] = relationship(
        back_populates="work_assignments",
        foreign_keys=[student_id],
    )
    assigned_by: Mapped[User | None] = relationship(foreign_keys=[assigned_by_id])
    group: Mapped[StudentGroup | None] = relationship(back_populates="work_assignments")
    session: Mapped[PracticeSession | None] = relationship(foreign_keys=[session_id])

    def __repr__(self) -> str:
        return (
            f"<WorkAssignment id={self.id} template_id={self.work_template_id} "
            f"student_id={self.student_id} status={self.status.value}>"
        )


class ScheduleEvent(Base):
    __tablename__ = "schedule_events"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    group_id: Mapped[int | None] = mapped_column(
        ForeignKey("student_groups.id"),
        nullable=True,
        index=True,
    )
    subject: Mapped[str] = mapped_column(
        String(32),
        index=True,
    )
    start_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    meeting_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"),
        nullable=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    group: Mapped[StudentGroup | None] = relationship(back_populates="schedule_events")
    created_by: Mapped[User | None] = relationship(foreign_keys=[created_by_id])

    def __repr__(self) -> str:
        return (
            f"<ScheduleEvent id={self.id} title={self.title!r} "
            f"start={self.start_time} group_id={self.group_id}>"
        )


def _sync_database_url() -> str:
    url = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./bot.db")
    if url.startswith("sqlite+aiosqlite"):
        return url.replace("sqlite+aiosqlite", "sqlite", 1)
    if url.startswith("postgresql+asyncpg"):
        return url.replace("postgresql+asyncpg", "postgresql+psycopg2", 1)
    return url


sync_engine = create_engine(
    _sync_database_url(),
    echo=False,
    connect_args={"check_same_thread": False}
    if _sync_database_url().startswith("sqlite")
    else {},
)
SessionLocal = sessionmaker(bind=sync_engine, autoflush=False, autocommit=False)


def clean_subject_data(subject: TaskSubject) -> dict[str, int]:
    db = SessionLocal()
    stats = {"attempts": 0, "solutions": 0, "tasks": 0, "topics": 0}
    try:
        task_ids = [
            task_id
            for (task_id,) in db.query(Task.id).filter(Task.subject == subject).all()
        ]

        if task_ids:
            stats["attempts"] = (
                db.query(TaskAttempt)
                .filter(TaskAttempt.task_id.in_(task_ids))
                .delete(synchronize_session=False)
            )
            stats["solutions"] = (
                db.query(TaskSolution)
                .filter(TaskSolution.task_id.in_(task_ids))
                .delete(synchronize_session=False)
            )
            stats["tasks"] = (
                db.query(Task)
                .filter(Task.id.in_(task_ids))
                .delete(synchronize_session=False)
            )

        stats["topics"] = (
            db.query(Topic)
            .filter(Topic.subject == subject)
            .delete(synchronize_session=False)
        )
        db.commit()
        return stats
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


class Database:
    def __init__(self, url: str) -> None:
        connect_args = {}
        if url.startswith("sqlite"):
            connect_args["check_same_thread"] = False

        self.engine = create_async_engine(url, echo=False, connect_args=connect_args)
        self.session_factory = async_sessionmaker(
            self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

    async def create_tables(self) -> None:
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.run_sync(_migrate_subject_columns)
            await conn.run_sync(_migrate_book_columns)
            await conn.run_sync(_migrate_stats_columns)
            await conn.run_sync(_migrate_practice_task_columns)
            await conn.run_sync(_migrate_assignment_template_columns)
            await conn.run_sync(_migrate_homework_columns)
            await conn.run_sync(_migrate_group_direction_columns)
            await conn.run_sync(_migrate_subscription_columns)
            await conn.run_sync(_normalize_practice_mode_values)
            await conn.run_sync(_normalize_enrollment_request_status_values)
            await conn.run_sync(_purge_extra_direction_groups)

    async def close(self) -> None:
        await self.engine.dispose()

    async def get_session(self) -> AsyncGenerator[AsyncSession, None]:
        async with self.session_factory() as session:
            yield session


async def get_or_create_user(
    session: AsyncSession,
    telegram_id: int,
    username: str | None = None,
    first_name: str | None = None,
    last_name: str | None = None,
) -> User:
    user = await get_user_by_telegram_id(session, telegram_id)

    if user is None:
        user = User(
            telegram_id=telegram_id,
            username=username,
            first_name=first_name,
            last_name=last_name,
            role=UserRole.USER,
        )
        session.add(user)
    else:
        # Не затираем профиль None при auth через tgId без initData.
        if username is not None:
            user.username = username
        if first_name is not None:
            user.first_name = first_name
        if last_name is not None:
            user.last_name = last_name

    await session.commit()
    await session.refresh(user)
    return user


async def get_user_by_telegram_id(
    session: AsyncSession,
    telegram_id: int,
) -> User | None:
    result = await session.execute(
        select(User).where(User.telegram_id == telegram_id)
    )
    return result.scalar_one_or_none()


async def set_user_role(
    session: AsyncSession,
    telegram_id: int,
    role: UserRole,
) -> User | None:
    user = await get_user_by_telegram_id(session, telegram_id)
    if user is None:
        return None

    user.role = role
    await session.commit()
    await session.refresh(user)
    return user


def _migrate_subject_columns(connection) -> None:
    if not str(connection.dialect.name).startswith("sqlite"):
        return

    topic_columns = {
        row[1] for row in connection.exec_driver_sql("PRAGMA table_info(topics)").fetchall()
    }
    if "subject" not in topic_columns:
        connection.exec_driver_sql(
            "ALTER TABLE topics ADD COLUMN subject VARCHAR(32) NOT NULL DEFAULT 'physics'"
        )
    if "code" not in topic_columns:
        connection.exec_driver_sql(
            "ALTER TABLE topics ADD COLUMN code VARCHAR(64)"
        )
    if "sort_order" not in topic_columns:
        connection.exec_driver_sql(
            "ALTER TABLE topics ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0"
        )

    task_columns = {
        row[1] for row in connection.exec_driver_sql("PRAGMA table_info(tasks)").fetchall()
    }
    if "subject" not in task_columns:
        connection.exec_driver_sql(
            "ALTER TABLE tasks ADD COLUMN subject VARCHAR(32) NOT NULL DEFAULT 'physics'"
        )

    connection.exec_driver_sql(
        "UPDATE topics SET subject = 'physics' WHERE subject IS NULL OR subject = ''"
    )
    connection.exec_driver_sql(
        "UPDATE tasks SET subject = 'physics' WHERE subject IS NULL OR subject = ''"
    )

    for topic_id, sort_order in PHYSICS_ROOT_SORT_ORDER.items():
        connection.exec_driver_sql(
            "UPDATE topics SET sort_order = ? WHERE id = ? AND parent_id IS NULL",
            (sort_order, topic_id),
        )

    connection.exec_driver_sql(
        "UPDATE topics SET sort_order = id "
        "WHERE sort_order = 0 AND parent_id IS NOT NULL AND subject = 'physics'"
    )


def _migrate_book_columns(connection) -> None:
    if not str(connection.dialect.name).startswith("sqlite"):
        return

    existing_tables = {
        row[0]
        for row in connection.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    if "book_tasks" not in existing_tables:
        return

    columns = {
        row[1]
        for row in connection.exec_driver_sql("PRAGMA table_info(book_tasks)").fetchall()
    }
    if "source_type" not in columns:
        connection.exec_driver_sql(
            "ALTER TABLE book_tasks ADD COLUMN source_type VARCHAR(32) "
            "NOT NULL DEFAULT 'book'"
        )

    if "book_task_solutions" in existing_tables:
        sol_columns = {
            row[1]
            for row in connection.exec_driver_sql(
                "PRAGMA table_info(book_task_solutions)"
            ).fetchall()
        }
        if "solution_source" not in sol_columns:
            connection.exec_driver_sql(
                "ALTER TABLE book_task_solutions ADD COLUMN solution_source "
                "VARCHAR(32) NOT NULL DEFAULT 'ai'"
            )


def _migrate_stats_columns(connection) -> None:
    if not str(connection.dialect.name).startswith("sqlite"):
        return

    for table in ("task_attempts", "book_task_attempts"):
        existing_tables = {
            row[0]
            for row in connection.exec_driver_sql(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        if table not in existing_tables:
            continue

        columns = {
            row[1]
            for row in connection.exec_driver_sql(f"PRAGMA table_info({table})").fetchall()
        }
        if "user_id" not in columns:
            connection.exec_driver_sql(
                f"ALTER TABLE {table} ADD COLUMN user_id INTEGER REFERENCES users(id)"
            )
        if "session_id" not in columns:
            connection.exec_driver_sql(
                f"ALTER TABLE {table} ADD COLUMN session_id INTEGER "
                f"REFERENCES practice_sessions(id)"
            )
        if "practice_mode" not in columns:
            connection.exec_driver_sql(
                f"ALTER TABLE {table} ADD COLUMN practice_mode VARCHAR(32)"
            )


def _migrate_practice_task_columns(connection) -> None:
    if not str(connection.dialect.name).startswith("sqlite"):
        return

    existing_tables = {
        row[0]
        for row in connection.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    if "practice_tasks" not in existing_tables:
        return

    columns = {
        row[1]
        for row in connection.exec_driver_sql("PRAGMA table_info(practice_tasks)").fetchall()
    }
    if "task_number" not in columns:
        connection.exec_driver_sql(
            "ALTER TABLE practice_tasks ADD COLUMN task_number INTEGER NOT NULL DEFAULT 1"
        )
    if "part" not in columns:
        connection.exec_driver_sql(
            "ALTER TABLE practice_tasks ADD COLUMN part INTEGER NOT NULL DEFAULT 1"
        )
    if "image_url" not in columns:
        connection.exec_driver_sql(
            "ALTER TABLE practice_tasks ADD COLUMN image_url VARCHAR(512)"
        )
    if "primary_max" not in columns:
        connection.exec_driver_sql(
            "ALTER TABLE practice_tasks ADD COLUMN primary_max INTEGER NOT NULL DEFAULT 1"
        )
    if "updated_at" not in columns:
        connection.exec_driver_sql(
            "ALTER TABLE practice_tasks ADD COLUMN updated_at DATETIME "
            "DEFAULT CURRENT_TIMESTAMP"
        )
    if "usage_mode" not in columns:
        connection.exec_driver_sql(
            "ALTER TABLE practice_tasks ADD COLUMN usage_mode VARCHAR(32) "
            "NOT NULL DEFAULT 'practice'"
        )


def _migrate_assignment_template_columns(connection) -> None:
    if not str(connection.dialect.name).startswith("sqlite"):
        return

    existing_tables = {
        row[0]
        for row in connection.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    if "mock_exam_assignments" not in existing_tables:
        return

    columns = {
        row[1]
        for row in connection.exec_driver_sql(
            "PRAGMA table_info(mock_exam_assignments)"
        ).fetchall()
    }
    if "work_template_id" not in columns:
        connection.exec_driver_sql(
            "ALTER TABLE mock_exam_assignments ADD COLUMN work_template_id INTEGER "
            "REFERENCES work_templates(id)"
        )
    if "group_id" not in columns:
        connection.exec_driver_sql(
            "ALTER TABLE mock_exam_assignments ADD COLUMN group_id INTEGER "
            "REFERENCES student_groups(id)"
        )
    if "work_assignment_id" not in columns:
        connection.exec_driver_sql(
            "ALTER TABLE mock_exam_assignments ADD COLUMN work_assignment_id INTEGER "
            "REFERENCES work_assignments(id)"
        )


def _migrate_homework_columns(connection) -> None:
    if not str(connection.dialect.name).startswith("sqlite"):
        return

    existing_tables = {
        row[0]
        for row in connection.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }

    if "work_templates" in existing_tables:
        columns = {
            row[1]
            for row in connection.exec_driver_sql(
                "PRAGMA table_info(work_templates)"
            ).fetchall()
        }
        if "deadline" not in columns:
            connection.exec_driver_sql(
                "ALTER TABLE work_templates ADD COLUMN deadline DATETIME"
            )

    if "work_assignments" in existing_tables:
        columns = {
            row[1]
            for row in connection.exec_driver_sql(
                "PRAGMA table_info(work_assignments)"
            ).fetchall()
        }
        if "deadline" not in columns:
            connection.exec_driver_sql(
                "ALTER TABLE work_assignments ADD COLUMN deadline DATETIME"
            )


def _migrate_group_direction_columns(connection) -> None:
    """direction / slot / weekly_schedule для групп записи на обучение."""
    if not str(connection.dialect.name).startswith("sqlite"):
        return

    existing_tables = {
        row[0]
        for row in connection.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    if "student_groups" not in existing_tables:
        return

    columns = {
        row[1]
        for row in connection.exec_driver_sql(
            "PRAGMA table_info(student_groups)"
        ).fetchall()
    }
    if "direction" not in columns:
        connection.exec_driver_sql(
            "ALTER TABLE student_groups ADD COLUMN direction VARCHAR(32)"
        )
    if "slot" not in columns:
        connection.exec_driver_sql(
            "ALTER TABLE student_groups ADD COLUMN slot VARCHAR(8)"
        )
    if "weekly_schedule" not in columns:
        connection.exec_driver_sql(
            "ALTER TABLE student_groups ADD COLUMN weekly_schedule JSON"
        )


def _migrate_subscription_columns(connection) -> None:
    """subscription_until / subscription_reminder_for на users."""
    if not str(connection.dialect.name).startswith("sqlite"):
        return

    existing_tables = {
        row[0]
        for row in connection.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    if "users" not in existing_tables:
        return

    columns = {
        row[1]
        for row in connection.exec_driver_sql("PRAGMA table_info(users)").fetchall()
    }
    if "subscription_until" not in columns:
        connection.exec_driver_sql(
            "ALTER TABLE users ADD COLUMN subscription_until DATETIME"
        )
    if "subscription_reminder_for" not in columns:
        connection.exec_driver_sql(
            "ALTER TABLE users ADD COLUMN subscription_reminder_for DATETIME"
        )


def _normalize_practice_mode_values(connection) -> None:
    """Приводит practice_mode / mode к value Enum: drill / mock_exam."""
    if not str(connection.dialect.name).startswith("sqlite"):
        return

    existing_tables = {
        row[0]
        for row in connection.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    # После lower(): DRILL→drill, MOCK_EXAM→mock_exam; отдельно — без подчёркивания
    mapping = {
        "mockexam": "mock_exam",
        "mock-exam": "mock_exam",
    }
    for table, column in (
        ("task_attempts", "practice_mode"),
        ("book_task_attempts", "practice_mode"),
        ("practice_task_attempts", "practice_mode"),
        ("practice_sessions", "mode"),
    ):
        if table not in existing_tables:
            continue
        cols = {
            row[1]
            for row in connection.exec_driver_sql(
                f"PRAGMA table_info({table})"
            ).fetchall()
        }
        if column not in cols:
            continue
        connection.exec_driver_sql(
            f"UPDATE {table} SET {column} = lower({column}) "
            f"WHERE {column} IS NOT NULL"
        )
        for old, new in mapping.items():
            connection.exec_driver_sql(
                f"UPDATE {table} SET {column} = '{new}' "
                f"WHERE lower({column}) = '{old}'"
            )


def _normalize_enrollment_request_status_values(connection) -> None:
    """Приводит enrollment_requests.status к value: pending / approved / rejected."""
    if not str(connection.dialect.name).startswith("sqlite"):
        return

    existing_tables = {
        row[0]
        for row in connection.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    if "enrollment_requests" not in existing_tables:
        return
    cols = {
        row[1]
        for row in connection.exec_driver_sql(
            "PRAGMA table_info(enrollment_requests)"
        ).fetchall()
    }
    if "status" not in cols:
        return
    connection.exec_driver_sql(
        "UPDATE enrollment_requests SET status = lower(status) "
        "WHERE status IS NOT NULL"
    )


def _purge_extra_direction_groups(connection) -> None:
    """Удаляет группы не по физике/математике и «осиротевшие» без direction."""
    if not str(connection.dialect.name).startswith("sqlite"):
        return

    existing_tables = {
        row[0]
        for row in connection.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    if "student_groups" not in existing_tables:
        return

    allowed = ("math", "physics")
    rows = connection.exec_driver_sql(
        "SELECT id, direction FROM student_groups"
    ).fetchall()
    to_delete = [
        int(row[0])
        for row in rows
        if (row[1] or "").strip().lower() not in allowed
    ]
    if not to_delete:
        return

    ids_csv = ", ".join(str(i) for i in to_delete)
    if "group_members" in existing_tables:
        connection.exec_driver_sql(
            f"DELETE FROM group_members WHERE group_id IN ({ids_csv})"
        )
    if "schedule_events" in existing_tables:
        connection.exec_driver_sql(
            f"DELETE FROM schedule_events WHERE group_id IN ({ids_csv})"
        )
    if "work_assignments" in existing_tables:
        connection.exec_driver_sql(
            f"UPDATE work_assignments SET group_id = NULL WHERE group_id IN ({ids_csv})"
        )
    if "mock_exam_assignments" in existing_tables:
        connection.exec_driver_sql(
            f"UPDATE mock_exam_assignments SET group_id = NULL "
            f"WHERE group_id IN ({ids_csv})"
        )
    connection.exec_driver_sql(
        f"DELETE FROM student_groups WHERE id IN ({ids_csv})"
    )


async def get_all_topics(
    session: AsyncSession,
    subject: TaskSubject | None = None,
) -> list[Topic]:
    query = select(Topic)
    if subject is not None:
        query = query.where(Topic.subject == subject)
    query = query.order_by(Topic.sort_order, Topic.id)
    result = await session.execute(query)
    return list(result.scalars().all())


async def get_topic_descendant_ids(session: AsyncSession, topic_id: int) -> list[int]:
    topics = await get_all_topics(session)
    topic_ids = {topic.id for topic in topics}
    if topic_id not in topic_ids:
        return []

    children_map = _build_children_map(topics)
    return _collect_descendant_ids(topic_id, children_map)


async def get_topics_with_task_counts(
    session: AsyncSession,
    subject: TaskSubject,
) -> list[dict]:
    topics = await get_all_topics(session, subject=subject)
    if not topics:
        return []

    counts_result = await session.execute(
        select(Task.topic_id, func.count(Task.id))
        .where(Task.subject == subject)
        .group_by(Task.topic_id)
    )
    direct_counts = {topic_id: count for topic_id, count in counts_result.all()}
    subtree_counts = _compute_subtree_task_counts(topics, direct_counts)

    return [
        {
            "id": topic.id,
            "name": topic.name,
            "parent_id": topic.parent_id,
            "subject": topic.subject.value,
            "sort_order": topic.sort_order,
            "task_count": subtree_counts.get(topic.id, 0),
        }
        for topic in topics
    ]


async def get_tasks_by_topic(
    session: AsyncSession,
    topic_id: int,
    subject: TaskSubject,
    limit: int = 10,
    offset: int = 0,
) -> tuple[list[Task], int]:
    topic = await session.get(Topic, topic_id)
    if topic is None or topic.subject != subject:
        return [], 0

    topic_ids = await get_topic_descendant_ids(session, topic_id)
    if not topic_ids:
        return [], 0

    total_result = await session.execute(
        select(func.count(Task.id))
        .where(Task.topic_id.in_(topic_ids))
        .where(Task.subject == subject)
    )
    total = total_result.scalar_one()

    tasks_result = await session.execute(
        select(Task)
        .where(Task.topic_id.in_(topic_ids))
        .where(Task.subject == subject)
        .order_by(Task.id)
        .limit(limit)
        .offset(offset)
    )
    tasks = list(tasks_result.scalars().all())
    return tasks, total


def _clean_answer_raw(value: str) -> str:
    text = str(value or "").lower().strip()
    text = re.sub(r"^[a-zа-яё]+\s*=\s*", "", text)
    text = re.sub(r"\s+", " ", text)

    units = (
        r"(?:"
        r"м/с²|м/с2|м/с|рад/с|мм²|мм2|см²|см2|см|мм|км|"
        r"кг/м³|кг/м3|кг|г|мг|моль|"
        r"дж/\(кг·°c\)|дж/\(кг·°с\)|дж|кдж|мдж|"
        r"н/м|н|кн|"
        r"па|кпа|мпа|"
        r"вт|квт|"
        r"а|ма|"
        r"кл|мккл|"
        r"мкф|нф|пф|"
        r"ом|ком|мом|"
        r"в|мв|"
        r"тл|"
        r"гн|мгн|"
        r"дптр|"
        r"с|мс|мин|ч|"
        r"л|мл|"
        r"м²|м2|м³|м3|м|"
        r"раз|"
        r"к|"
        r"°c|°с|°|град\.?"
        r")"
    )
    # (?!\w) вместо \b: иначе «м» съедает «м²», а «°»/«²» в конце не снимаются.
    text = re.sub(rf"\s*{units}(?!\w)", "", text, flags=re.IGNORECASE)
    text = re.sub(rf"^\s*{units}(?!\w)\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*%\s*", " ", text)
    return text.strip()


def _compact_answer(value: str) -> str:
    return _clean_answer_raw(value).replace(" ", "")


def _is_decimal_answer(value: str) -> bool:
    """Десятичная дробь с точкой/запятой, в т.ч. отрицательная: -2,5 / -2.5."""
    compact = str(value or "").replace(" ", "")
    match = re.fullmatch(r"[+-]?(\d+)[,.](\d+)", compact)
    if not match:
        return False

    body = compact.lstrip("+-")
    if body.count(",") + body.count(".") > 1:
        return False

    integer_part, fractional_part = match.group(1), match.group(2)
    # «12,34» скорее перечисление/код, чем дробь с двумя знаками в целой части.
    if len(integer_part) >= 2 and len(fractional_part) >= 2:
        return False

    return len(fractional_part) <= 3


def _is_signed_integer(value: str) -> bool:
    compact = str(value or "").replace(" ", "")
    return bool(re.fullmatch(r"[+-]?\d+", compact))


def _is_numeric_answer(value: str) -> bool:
    return _is_decimal_answer(value) or _is_signed_integer(value)


def _looks_like_numeric_range(value: str) -> bool:
    """Интервалы вида [-2;5], -2..5, от -2 до 5 — не десятичная дробь."""
    text = str(value or "").strip().lower()
    if not text:
        return False
    if re.search(r"\bот\b.+\bдо\b", text):
        return True
    if re.search(r"[\[(].+[;\u2026].+[\])]", text):
        return True
    if ".." in text or "…" in text or "÷" in text:
        return True
    if ";" in text and re.search(r"[+-]?\d", text):
        return True
    return False


def _is_digit_enumeration(value: str) -> bool:
    if _is_decimal_answer(value):
        return False

    text = _clean_answer_raw(value)
    comma_parts = [part.strip() for part in re.split(r"[,]", text) if part.strip()]
    if len(comma_parts) > 1 and all(re.fullmatch(r"\d", part) for part in comma_parts):
        return True

    space_parts = text.split()
    if len(space_parts) > 1 and all(re.fullmatch(r"\d", part) for part in space_parts):
        return True

    return False


def _format_digit_sequence(value: str) -> str:
    digits = re.findall(r"\d", _clean_answer_raw(value).replace(" ", ""))
    return "".join(sorted(digits))


def _normalize_signed_number(value: str) -> str:
    """Канонический вид числа для сравнения: минус сохраняем, запятая → точка."""
    compact = _compact_answer(value)
    if compact.startswith("+"):
        compact = compact[1:]
    return compact.replace(",", ".")


def _try_parse_float(normalized: str) -> float | None:
    if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", normalized or ""):
        return None
    try:
        return float(normalized)
    except ValueError:
        return None


def _split_answer_variants(correct_answer: str) -> list[str]:
    text = str(correct_answer or "").strip()
    if not text:
        return []

    if _looks_like_numeric_range(text):
        return [text]

    cleaned_num = _clean_answer_raw(text)
    if (
        _is_decimal_answer(text)
        or _is_decimal_answer(cleaned_num)
        or _is_signed_integer(text.replace(" ", ""))
        or _is_signed_integer(cleaned_num.replace(" ", ""))
    ):
        return [text]

    if _is_digit_enumeration(text) or _is_digit_enumeration(cleaned_num):
        return [text]

    lower = text.lower()
    if " или " in lower:
        parts = re.split(r"\s+или\s+", text, flags=re.IGNORECASE)
        parts = [part.strip() for part in parts if part.strip()]
        if len(parts) > 1:
            return parts

    if ";" in text:
        parts = [part.strip() for part in text.split(";") if part.strip()]
        if len(parts) > 1 and all(
            _is_numeric_answer(part) or _is_digit_enumeration(part) for part in parts
        ):
            return parts

    parts = [part.strip() for part in text.split(",") if part.strip()]
    if len(parts) > 1:
        # Не режем «-2,5» и «0,072 мм²»: это десятичная (+ единица), а не варианты.
        if _is_decimal_answer(text.replace(" ", "")) or _is_decimal_answer(cleaned_num):
            return [text]
        return parts

    return [text]


def _contains_latex(value: str) -> bool:
    return "$" in value or re.search(
        r"\\(?:frac|sqrt|log|arccos|dfrac|overrightarrow|vec|left)", value
    ) is not None


def format_fipi_answer(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""

    if _contains_latex(text):
        return text

    if _looks_like_numeric_range(text):
        return text

    if _is_digit_enumeration(text):
        return _format_digit_sequence(text)

    variants = _split_answer_variants(text)
    if len(variants) > 1:
        return " или ".join(format_fipi_answer(variant) for variant in variants)

    cleaned = _clean_answer_raw(text)
    compact = cleaned.replace(" ", "")

    if not compact:
        return text

    if _is_decimal_answer(text) or _is_decimal_answer(compact):
        sign = "-" if compact.startswith("-") else ""
        body = compact.lstrip("+-")
        integer_part, fractional_part = re.split(r"[,.]", body, maxsplit=1)
        return f"{sign}{integer_part},{fractional_part}"

    if _is_signed_integer(compact):
        return compact[1:] if compact.startswith("+") else compact

    if re.fullmatch(r"\d+", compact):
        return compact

    digits = re.findall(r"\d", compact)
    alpha = re.sub(r"[\d\s,./+-]", "", compact)
    if digits and alpha:
        if len(digits) > 1:
            return _format_digit_sequence(text)
        return digits[0]

    if digits and ("," in compact or " " in cleaned):
        return _format_digit_sequence(text)

    if digits:
        return digits[0]

    return compact.replace(".", ",")


def normalize_answer(value: str) -> str:
    return format_fipi_answer(value)


def normalize_answer_for_match(value: str) -> str:
    text = _clean_answer_raw(value)
    compact = text.replace(" ", "")

    if not compact:
        return ""

    if _looks_like_numeric_range(text):
        return compact.replace(",", ".")

    if _is_decimal_answer(text) or _is_decimal_answer(compact) or _is_signed_integer(compact):
        return _normalize_signed_number(compact)

    if _is_digit_enumeration(text) or ("," in compact and re.fullmatch(r"[\d\s,]+", compact)):
        return _format_digit_sequence(text)

    digits = re.findall(r"\d", compact)
    alpha = re.sub(r"[\d\s,./+-]", "", compact)

    if digits and alpha:
        if len(digits) > 1:
            return "".join(sorted(digits))
        return digits[0]

    if re.fullmatch(r"\d+", compact):
        return compact

    if len(digits) > 1:
        return "".join(sorted(digits))

    return compact.replace(",", ".")


def answers_match(user_answer: str, correct_answer: str | None) -> bool:
    if correct_answer is None or str(correct_answer).strip() == "":
        return False

    normalized_user = normalize_answer_for_match(user_answer)
    variants = [
        normalize_answer_for_match(variant)
        for variant in _split_answer_variants(str(correct_answer))
        if normalize_answer_for_match(variant)
    ]
    if not normalized_user or not variants:
        return False

    if normalized_user in variants:
        return True

    user_num = _try_parse_float(normalized_user)
    if user_num is None:
        return False

    for variant in variants:
        variant_num = _try_parse_float(variant)
        if variant_num is not None and abs(user_num - variant_num) <= 1e-9:
            return True

    return False


def kim_task_count(subject: TaskSubject) -> int:
    if subject == TaskSubject.MATH:
        return MATH_KIM_TASK_COUNT
    return PHYSICS_KIM_TASK_COUNT


def kim_part1_last_task(subject: TaskSubject) -> int:
    if subject == TaskSubject.MATH:
        return MATH_PART1_LAST_TASK
    return PHYSICS_PART1_LAST_TASK


def is_part1_task(subject: TaskSubject, task_number: int) -> bool:
    from services.scoring import is_part1_task as _is_part1_task

    return _is_part1_task(subject, task_number)


def part2_primary_points(subject: TaskSubject, task_number: int) -> int:
    from services.scoring import task_primary_points

    return task_primary_points(subject, task_number)


def part1_primary_max(subject: TaskSubject) -> int:
    from services.scoring import part1_primary_max as _part1_primary_max

    return _part1_primary_max(subject)


def part2_primary_max(subject: TaskSubject) -> int:
    from services.scoring import part2_primary_max as _part2_primary_max

    return _part2_primary_max(subject)


def format_book_answer_display(value: str | None) -> str | None:
    """Очистка ответа сборника для отображения: без HTML и лишних номеров вариантов."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"^\d+\)\s*(?=(?:[абв]\)|\$|\\))", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^\d+\.\s*(?=(?:[абв]\)|\$|\\))", "", text, flags=re.IGNORECASE)
    return text.strip() or None


def serialize_book_task(task: BookTask) -> dict:
    return {
        "id": book_task_public_id(task.id),
        "topic_id": None,
        "content_html": task.content_html,
        "answer": format_book_answer_display(task.answer),
        "source_type": task.source_type.value,
        "book_author": task.book_author.value,
        "book_year": task.book_year,
        "variant_number": task.variant_number,
        "task_number": task.task_number,
        "subject": task.subject.value,
    }


async def get_book_variants(
    session: AsyncSession,
    subject: TaskSubject,
    book_year: int | None = None,
    book_author: BookAuthor | None = None,
) -> list[dict]:
    author = book_author or SUBJECT_BOOK_AUTHOR[subject]
    query = (
        select(
            BookTask.variant_number,
            BookTask.book_year,
            func.count(BookTask.id),
        )
        .where(BookTask.subject == subject)
        .where(BookTask.book_author == author)
    )
    if book_year is not None:
        query = query.where(BookTask.book_year == book_year)

    query = query.group_by(BookTask.variant_number, BookTask.book_year).order_by(
        BookTask.book_year,
        BookTask.variant_number,
    )
    result = await session.execute(query)
    return [
        {
            "variant_number": variant_number,
            "book_year": year,
            "book_author": author.value,
            "task_count": count,
            "label": f"Вариант {variant_number}",
        }
        for variant_number, year, count in result.all()
    ]


async def get_book_task_numbers(
    session: AsyncSession,
    subject: TaskSubject,
    book_year: int | None = None,
    book_author: BookAuthor | None = None,
) -> list[dict]:
    author = book_author or SUBJECT_BOOK_AUTHOR[subject]
    query = (
        select(
            BookTask.task_number,
            BookTask.book_year,
            func.count(BookTask.id),
        )
        .where(BookTask.subject == subject)
        .where(BookTask.book_author == author)
    )
    if book_year is not None:
        query = query.where(BookTask.book_year == book_year)

    query = query.group_by(BookTask.task_number, BookTask.book_year).order_by(
        BookTask.book_year,
        BookTask.task_number,
    )
    result = await session.execute(query)
    return [
        {
            "task_number": task_number,
            "book_year": year,
            "book_author": author.value,
            "variant_count": count,
            "label": f"Задание №{task_number}",
        }
        for task_number, year, count in result.all()
    ]


async def get_book_tasks(
    session: AsyncSession,
    subject: TaskSubject,
    *,
    variant_number: int | None = None,
    task_number: int | None = None,
    book_year: int | None = None,
    book_author: BookAuthor | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[BookTask], int]:
    author = book_author or SUBJECT_BOOK_AUTHOR[subject]
    query = (
        select(BookTask)
        .where(BookTask.subject == subject)
        .where(BookTask.book_author == author)
    )
    if book_year is not None:
        query = query.where(BookTask.book_year == book_year)
    if variant_number is not None:
        query = query.where(BookTask.variant_number == variant_number)
    if task_number is not None:
        query = query.where(BookTask.task_number == task_number)

    total_result = await session.execute(select(func.count()).select_from(query.subquery()))
    total = total_result.scalar_one()

    tasks_result = await session.execute(
        query.order_by(
            BookTask.book_year,
            BookTask.variant_number,
            BookTask.task_number,
        )
        .limit(limit)
        .offset(offset)
    )
    return list(tasks_result.scalars().all()), total


async def get_book_task_by_public_id(
    session: AsyncSession,
    public_id: int,
) -> BookTask | None:
    if not is_book_task_id(public_id):
        return None
    return await session.get(BookTask, book_task_internal_id(public_id))


async def submit_task_answer(
    session: AsyncSession,
    task_id: int,
    user_answer: str,
    telegram_id: int | None = None,
    username: str | None = None,
    first_name: str | None = None,
    last_name: str | None = None,
    session_id: int | None = None,
    practice_mode: PracticeMode | None = None,
) -> dict:
    trimmed_answer = user_answer.strip()
    if not trimmed_answer:
        raise ValueError("Answer is empty")

    user_id: int | None = None
    if telegram_id is not None:
        user = await get_or_create_user(
            session,
            telegram_id=telegram_id,
            username=username,
            first_name=first_name,
            last_name=last_name,
        )
        user_id = user.id

    resolved_mode = practice_mode
    if session_id is not None:
        practice_session = await session.get(PracticeSession, session_id)
        if practice_session is None:
            raise ValueError("Session not found")
        if user_id is not None and practice_session.user_id != user_id:
            raise ValueError("Session does not belong to user")
        resolved_mode = practice_session.mode

    if is_book_task_id(task_id):
        book_task = await get_book_task_by_public_id(session, task_id)
        if book_task is None:
            raise ValueError("Task not found")

        has_reference_answer = (
            book_task.answer is not None and str(book_task.answer).strip() != ""
        )
        if has_reference_answer:
            is_correct = answers_match(trimmed_answer, book_task.answer)
            feedback = "correct" if is_correct else "incorrect"
            auto_check = True
        else:
            is_correct = None
            feedback = "no_reference"
            auto_check = False

        attempt = BookTaskAttempt(
            book_task_id=book_task.id,
            telegram_id=telegram_id,
            user_id=user_id,
            session_id=session_id,
            practice_mode=resolved_mode,
            user_answer=trimmed_answer,
            is_correct=is_correct,
            auto_check=auto_check,
        )
        session.add(attempt)
        await session.commit()
        await session.refresh(attempt)
        return {
            "feedback": feedback,
            "is_correct": is_correct,
            "auto_check": auto_check,
            "attempt_id": attempt.id,
            "session_id": session_id,
            "practice_mode": resolved_mode.value if resolved_mode else None,
        }

    task = await session.get(Task, task_id)
    if task is None:
        raise ValueError("Task not found")

    has_reference_answer = task.answer is not None and str(task.answer).strip() != ""

    if has_reference_answer:
        is_correct = answers_match(trimmed_answer, task.answer)
        feedback = "correct" if is_correct else "incorrect"
        auto_check = True
    else:
        is_correct = None
        feedback = "no_reference"
        auto_check = False

    attempt = TaskAttempt(
        task_id=task_id,
        telegram_id=telegram_id,
        user_id=user_id,
        session_id=session_id,
        practice_mode=resolved_mode,
        user_answer=trimmed_answer,
        is_correct=is_correct,
        auto_check=auto_check,
    )
    session.add(attempt)
    await session.commit()
    await session.refresh(attempt)

    return {
        "feedback": feedback,
        "is_correct": is_correct,
        "auto_check": auto_check,
        "attempt_id": attempt.id,
        "session_id": session_id,
        "practice_mode": resolved_mode.value if resolved_mode else None,
    }


async def get_latest_task_attempt(
    session: AsyncSession,
    task_id: int,
    telegram_id: int | None = None,
):
    if is_book_task_id(task_id):
        book_task = await get_book_task_by_public_id(session, task_id)
        if book_task is None:
            return None
        query = select(BookTaskAttempt).where(
            BookTaskAttempt.book_task_id == book_task.id
        )
        if telegram_id is not None:
            query = query.where(BookTaskAttempt.telegram_id == telegram_id)
        query = query.order_by(BookTaskAttempt.created_at.desc()).limit(1)
        result = await session.execute(query)
        return result.scalar_one_or_none()

    query = select(TaskAttempt).where(TaskAttempt.task_id == task_id)
    if telegram_id is not None:
        query = query.where(TaskAttempt.telegram_id == telegram_id)
    query = query.order_by(TaskAttempt.created_at.desc()).limit(1)
    result = await session.execute(query)
    return result.scalar_one_or_none()


async def get_solution_by_task_id(
    session: AsyncSession,
    task_id: int,
):
    if is_book_task_id(task_id):
        book_task = await get_book_task_by_public_id(session, task_id)
        if book_task is None:
            return None
        result = await session.execute(
            select(BookTaskSolution).where(
                BookTaskSolution.book_task_id == book_task.id
            )
        )
        return result.scalar_one_or_none()

    result = await session.execute(
        select(TaskSolution).where(TaskSolution.task_id == task_id)
    )
    return result.scalar_one_or_none()


async def save_solution(
    session: AsyncSession,
    task_id: int,
    solution_text: str,
    *,
    solution_source: str | SolutionSource | None = None,
):
    source_value = (
        solution_source.value
        if isinstance(solution_source, SolutionSource)
        else (solution_source or SolutionSource.AI.value)
    )
    if is_book_task_id(task_id):
        book_task = await get_book_task_by_public_id(session, task_id)
        if book_task is None:
            raise ValueError("Task not found")

        solution = await get_solution_by_task_id(session, task_id)
        if solution is None:
            solution = BookTaskSolution(
                book_task_id=book_task.id,
                solution_text=solution_text,
                solution_source=source_value,
            )
            session.add(solution)
        else:
            # Не затираем выверенные разборы (official/manual) ИИ без явного source.
            existing = getattr(solution, "solution_source", SolutionSource.AI.value)
            protected = {
                SolutionSource.OFFICIAL.value,
                SolutionSource.MANUAL.value,
            }
            if existing in protected and source_value not in protected:
                return solution
            solution.solution_text = solution_text
            solution.solution_source = source_value

        await session.commit()
        await session.refresh(solution)
        return solution

    solution = await get_solution_by_task_id(session, task_id)

    if solution is None:
        solution = TaskSolution(task_id=task_id, solution_text=solution_text)
        session.add(solution)
    else:
        solution.solution_text = solution_text

    await session.commit()
    await session.refresh(solution)
    return solution
