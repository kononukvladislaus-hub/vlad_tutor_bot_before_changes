"""CRUD для авторских учебных задач (practice_tasks)."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from database import PracticeTask, TaskSource, TaskSubject, TaskUsageMode
from services.scoring import is_part1_task, task_primary_points

TASKS_MEDIA_DIR = (
    Path(__file__).resolve().parents[1] / "static" / "media" / "tasks"
)
MAX_TASK_IMAGE_BYTES = 10 * 1024 * 1024


def _expected_part(subject: TaskSubject, task_number: int) -> int:
    return 1 if is_part1_task(subject, task_number) else 2


def _resolve_primary_max(
    subject: TaskSubject,
    task_number: int,
    primary_max: int | None,
    usage_mode: TaskUsageMode,
) -> int:
    if usage_mode == TaskUsageMode.PRACTICE:
        return 1
    if primary_max is not None:
        return primary_max
    points = task_primary_points(subject, task_number)
    return points if points > 0 else 1


def validate_task_payload(
    *,
    subject: TaskSubject,
    task_number: int,
    part: int,
    primary_max: int | None,
    answer: str | None,
    usage_mode: TaskUsageMode,
) -> None:
    if part not in (1, 2):
        raise ValueError("part must be 1 or 2")

    if usage_mode == TaskUsageMode.MOCK_EXAM:
        expected_part = _expected_part(subject, task_number)
        if part != expected_part:
            raise ValueError(
                f"Task {task_number} for {subject.value} belongs to part "
                f"{expected_part}, not {part}",
            )

    resolved_max = _resolve_primary_max(
        subject,
        task_number,
        primary_max,
        usage_mode,
    )
    if usage_mode == TaskUsageMode.MOCK_EXAM and (resolved_max < 1 or resolved_max > 4):
        raise ValueError("primary_max must be between 1 and 4 for mock exam tasks")

    if part == 1 and not (answer or "").strip():
        raise ValueError("answer is required for part 1 tasks (auto-check)")


def serialize_practice_task(task: PracticeTask) -> dict[str, Any]:
    return {
        "id": task.id,
        "subject": task.subject.value,
        "topic": task.topic,
        "number": task.task_number,
        "text": task.text,
        "image_url": task.image_url,
        "answer": task.answer,
        "primary_max": task.primary_max,
        "part": task.part,
        "usage_mode": task.usage_mode.value,
        "source": task.source.value,
        "solution_text": task.solution_text,
        "created_at": task.created_at.isoformat() if task.created_at else None,
        "updated_at": task.updated_at.isoformat() if task.updated_at else None,
    }


async def list_practice_tasks(
    session: AsyncSession,
    *,
    subject: TaskSubject | None = None,
    topic: str | None = None,
    part: int | None = None,
    usage_mode: TaskUsageMode | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[dict[str, Any]]:
    query = select(PracticeTask).order_by(
        PracticeTask.subject,
        PracticeTask.topic,
        PracticeTask.task_number,
        PracticeTask.id,
    )
    if subject is not None:
        query = query.where(PracticeTask.subject == subject)
    if topic:
        query = query.where(PracticeTask.topic.ilike(f"%{topic.strip()}%"))
    if part is not None:
        query = query.where(PracticeTask.part == part)
    if usage_mode is not None:
        query = query.where(PracticeTask.usage_mode == usage_mode)

    query = query.offset(offset).limit(limit)
    result = await session.execute(query)
    return [serialize_practice_task(item) for item in result.scalars().all()]


async def create_practice_task(
    session: AsyncSession,
    *,
    subject: TaskSubject,
    topic: str,
    task_number: int,
    text: str,
    part: int,
    usage_mode: TaskUsageMode = TaskUsageMode.PRACTICE,
    answer: str | None = None,
    primary_max: int | None = None,
    solution_text: str | None = None,
    image_bytes: bytes | None = None,
    image_content_type: str | None = None,
    image_filename: str | None = None,
) -> dict[str, Any]:
    topic_clean = topic.strip()
    text_clean = text.strip()
    if not topic_clean:
        raise ValueError("topic is required")
    if not text_clean:
        raise ValueError("text is required")
    if task_number < 1 or task_number > 30:
        raise ValueError("task_number must be between 1 and 30")

    validate_task_payload(
        subject=subject,
        task_number=task_number,
        part=part,
        primary_max=primary_max,
        answer=answer,
        usage_mode=usage_mode,
    )

    if image_bytes is not None:
        if not image_content_type or not image_content_type.startswith("image/"):
            raise ValueError("Only image uploads are supported")
        if len(image_bytes) > MAX_TASK_IMAGE_BYTES:
            raise ValueError("File is too large (max 10 MB)")

    resolved_max = _resolve_primary_max(
        subject,
        task_number,
        primary_max,
        usage_mode,
    )
    answer_clean = (answer or "").strip() or None

    task = PracticeTask(
        subject=subject,
        source=TaskSource.AUTHOR,
        topic=topic_clean,
        task_number=task_number,
        part=part,
        text=text_clean,
        answer=answer_clean,
        primary_max=resolved_max,
        usage_mode=usage_mode,
        solution_text=(solution_text or "").strip() or None,
    )
    session.add(task)
    await session.flush()

    if image_bytes:
        task.image_url = save_task_image(
            task.id,
            image_bytes,
            content_type=image_content_type,
            filename=image_filename,
        )

    await session.commit()
    await session.refresh(task)
    return serialize_practice_task(task)


def save_task_image(
    task_id: int,
    content: bytes,
    *,
    content_type: str | None,
    filename: str | None,
) -> str:
    suffix = Path(filename or "image.jpg").suffix
    if not suffix or len(suffix) > 8:
        if content_type == "image/png":
            suffix = ".png"
        elif content_type == "image/webp":
            suffix = ".webp"
        else:
            suffix = ".jpg"

    safe_name = f"task_{task_id}_{uuid.uuid4().hex}{suffix}"
    target_dir = TASKS_MEDIA_DIR / str(task_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / safe_name
    target_path.write_bytes(content)
    return f"/media/tasks/{task_id}/{safe_name}"


def delete_task_image(image_url: str | None) -> None:
    if not image_url or not image_url.startswith("/media/tasks/"):
        return

    relative = image_url.removeprefix("/media/")
    file_path = Path(__file__).resolve().parents[1] / "static" / "media" / relative
    if file_path.is_file():
        file_path.unlink()


async def delete_practice_task(session: AsyncSession, task_id: int) -> dict[str, Any] | None:
    result = await session.execute(
        select(PracticeTask).where(PracticeTask.id == task_id)
    )
    task = result.scalar_one_or_none()
    if task is None:
        return None

    payload = serialize_practice_task(task)
    delete_task_image(task.image_url)

    task_dir = TASKS_MEDIA_DIR / str(task_id)
    if task_dir.is_dir():
        for path in task_dir.iterdir():
            if path.is_file():
                path.unlink()
        task_dir.rmdir()

    await session.execute(delete(PracticeTask).where(PracticeTask.id == task_id))
    await session.commit()
    return payload
