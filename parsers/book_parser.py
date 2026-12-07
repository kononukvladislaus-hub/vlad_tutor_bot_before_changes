from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

from database import (
    BOOK_VARIANTS,
    BOOK_YEARS,
    BookAuthor,
    BookTask,
    SourceType,
    TaskSubject,
    format_book_answer_display,
    kim_task_count,
)
from parsers.vector_latex import normalize_vectors_in_text
from services.answer_unit_fix import apply_answer_unit_fix

BOOKS_DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "books"
BOOK_MEDIA_DIR = Path(__file__).resolve().parent.parent / "static" / "media" / "books"
BOOK_MEDIA_URL_PREFIX = "/media/books"

SUBJECT_ALIASES = {
    "math": TaskSubject.MATH,
    "maths": TaskSubject.MATH,
    "математика": TaskSubject.MATH,
    "матем": TaskSubject.MATH,
    "physics": TaskSubject.PHYSICS,
    "phys": TaskSubject.PHYSICS,
    "phy": TaskSubject.PHYSICS,
    "физика": TaskSubject.PHYSICS,
    "физ": TaskSubject.PHYSICS,
}

AUTHOR_ALIASES = {
    "yashchenko": BookAuthor.YASHCHENKO,
    "ященко": BookAuthor.YASHCHENKO,
    "demidova": BookAuthor.DEMIDOVA,
    "демидова": BookAuthor.DEMIDOVA,
}


@dataclass
class BookImportMeta:
    subject: TaskSubject
    book_author: BookAuthor
    book_year: int


@dataclass
class ParsedBookTask:
    variant_number: int
    task_number: int
    content_html: str
    answer: str | None


class BookImportError(ValueError):
    pass


def normalize_subject(
    value: object,
    *,
    book_author: object | None = None,
) -> TaskSubject:
    """Приводит subject к TaskSubject.

    Пустое/отсутствующее значение и русские формы («физика») нормализуются.
    Если subject не задан — берём по автору (демидова→physics, ященко→math),
    иначе по умолчанию physics.
    """
    key = str(value or "").strip().lower().replace("ё", "е")
    # Убираем лишнюю пунктуацию/хвосты вроде «физика.» / «Physics ».
    key_compact = re.sub(r"[\s._\-]+", "", key)

    if key in SUBJECT_ALIASES:
        return SUBJECT_ALIASES[key]
    if key_compact in SUBJECT_ALIASES:
        return SUBJECT_ALIASES[key_compact]

    if key:
        if "физик" in key or key.startswith("phys"):
            return TaskSubject.PHYSICS
        if "матем" in key or key.startswith("math"):
            return TaskSubject.MATH
        raise BookImportError(f"Неизвестный subject: {value}")

    # subject отсутствует / пустой — выводим из автора или default=physics.
    author_key = str(book_author or "").strip().lower().replace("ё", "е")
    if author_key in AUTHOR_ALIASES:
        if AUTHOR_ALIASES[author_key] == BookAuthor.YASHCHENKO:
            return TaskSubject.MATH
        return TaskSubject.PHYSICS
    if "ященк" in author_key or "yashchenko" in author_key:
        return TaskSubject.MATH
    return TaskSubject.PHYSICS


def normalize_author(value: object) -> BookAuthor:
    key = str(value or "").strip().lower().replace("ё", "е")
    if key in AUTHOR_ALIASES:
        return AUTHOR_ALIASES[key]
    if "ященк" in key or "yashchenko" in key:
        return BookAuthor.YASHCHENKO
    if "демидов" in key or "demidova" in key:
        return BookAuthor.DEMIDOVA
    if not key:
        # Пустой автор при physics-контексте часто demidova.
        return BookAuthor.DEMIDOVA
    raise BookImportError(f"Неизвестный book_author: {value}")


def validate_book_meta(meta: dict) -> BookImportMeta:
    if not isinstance(meta, dict):
        raise BookImportError("meta должно быть объектом")

    raw_subject = meta.get("subject", "")
    raw_author = meta.get("book_author", "")
    subject = normalize_subject(raw_subject, book_author=raw_author)
    # Если автора нет — подставляем ожидаемого для subject.
    if not str(raw_author or "").strip():
        book_author = (
            BookAuthor.YASHCHENKO
            if subject == TaskSubject.MATH
            else BookAuthor.DEMIDOVA
        )
    else:
        book_author = normalize_author(raw_author)
    book_year = int(meta.get("book_year", 0) or 0)

    if book_year not in BOOK_YEARS:
        raise BookImportError(f"book_year должен быть одним из {BOOK_YEARS}")

    expected_author = BookAuthor.YASHCHENKO if subject == TaskSubject.MATH else BookAuthor.DEMIDOVA
    if book_author != expected_author:
        raise BookImportError(
            f"Для subject={subject.value} ожидается book_author={expected_author.value}"
        )

    return BookImportMeta(
        subject=subject,
        book_author=book_author,
        book_year=book_year,
    )


def embed_images(text: str, image_paths: list[str], media_dest: Path, media_url: str) -> str:
    content = text
    media_dest.mkdir(parents=True, exist_ok=True)
    media_dest_resolved = media_dest.resolve()

    for index, image_path in enumerate(image_paths, start=1):
        source = Path(image_path)
        if not source.is_absolute():
            source = BOOKS_DATA_DIR / source
        source = source.resolve()

        if not source.exists():
            print(f"[WARN] Изображение не найдено: {source}")
            continue

        if source.parent == media_dest_resolved:
            filename = source.name
        else:
            filename = f"{media_dest.name}_{index}{source.suffix or '.png'}"
            destination = media_dest / filename
            if not destination.exists():
                shutil.copy2(source, destination)

        public_url = f"{media_url}/{filename}"
        content = f"{content}\n\n![график]({public_url})"

    return content.strip()


def task_text_to_content(text: str) -> str:
    return str(text or "").strip()


def parse_book_json_payload(
    payload: dict,
    *,
    source_dir: Path | None = None,
) -> tuple[BookImportMeta, list[ParsedBookTask]]:
    meta = validate_book_meta(payload.get("meta", {}))
    max_task_number = kim_task_count(meta.subject)
    parsed_tasks: list[ParsedBookTask] = []

    variants = payload.get("variants")
    if not isinstance(variants, list) or not variants:
        raise BookImportError("variants должно быть непустым массивом")

    for variant in variants:
        variant_number = int(variant.get("variant_number", 0))
        if variant_number < 1 or variant_number > BOOK_VARIANTS:
            raise BookImportError(
                f"variant_number вне диапазона 1..{BOOK_VARIANTS}: {variant_number}"
            )

        tasks = variant.get("tasks")
        if not isinstance(tasks, list) or not tasks:
            raise BookImportError(f"У варианта {variant_number} нет tasks")

        for item in tasks:
            task_number = int(item.get("task_number", 0))
            if task_number < 1 or task_number > max_task_number:
                raise BookImportError(
                    f"task_number {task_number} вне диапазона 1..{max_task_number} "
                    f"для {meta.subject.value}"
                )

            text = item.get("text") or item.get("content") or ""
            images = item.get("images") or []
            media_dest = BOOK_MEDIA_DIR / meta.book_author.value / str(meta.book_year)
            media_url = (
                f"{BOOK_MEDIA_URL_PREFIX}/{meta.book_author.value}/{meta.book_year}"
            )
            if source_dir is not None:
                resolved_images = []
                for image in images:
                    candidate = Path(image)
                    if not candidate.is_absolute():
                        candidate = source_dir / candidate
                    resolved_images.append(str(candidate.resolve()))
                images = resolved_images

            content = normalize_vectors_in_text(task_text_to_content(embed_images(text, images, media_dest, media_url)))
            if not content:
                raise BookImportError(
                    f"Пустой текст: v{variant_number} t{task_number}"
                )

            raw_answer = (
                str(item.get("answer")).strip()
                if item.get("answer") is not None
                else None
            )
            raw_answer = apply_answer_unit_fix(raw_answer, task_text=text)

            parsed_tasks.append(
                ParsedBookTask(
                    variant_number=variant_number,
                    task_number=task_number,
                    content_html=content,
                    answer=format_book_answer_display(raw_answer),
                )
            )

    return meta, parsed_tasks


def load_book_json(path: Path) -> tuple[BookImportMeta, list[ParsedBookTask]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return parse_book_json_payload(payload, source_dir=path.parent)


def upsert_book_tasks(
    db: Session,
    meta: BookImportMeta,
    tasks: list[ParsedBookTask],
) -> dict[str, int]:
    created = 0
    updated = 0

    for task in tasks:
        existing = (
            db.query(BookTask)
            .filter(
                BookTask.subject == meta.subject,
                BookTask.book_author == meta.book_author,
                BookTask.book_year == meta.book_year,
                BookTask.variant_number == task.variant_number,
                BookTask.task_number == task.task_number,
            )
            .first()
        )

        if existing is None:
            db.add(
                BookTask(
                    subject=meta.subject,
                    source_type=SourceType.BOOK,
                    book_author=meta.book_author,
                    book_year=meta.book_year,
                    variant_number=task.variant_number,
                    task_number=task.task_number,
                    content_html=task.content_html,
                    answer=task.answer,
                )
            )
            created += 1
        else:
            existing.content_html = task.content_html
            existing.answer = task.answer
            updated += 1

    db.commit()
    return {"created": created, "updated": updated, "total": len(tasks)}


def import_book_file(db: Session, path: Path) -> dict[str, int]:
    meta, tasks = load_book_json(path)
    stats = upsert_book_tasks(db, meta, tasks)
    print(
        f"[BOOK] {meta.book_author.value} {meta.book_year} ({meta.subject.value}): "
        f"создано {stats['created']}, обновлено {stats['updated']}"
    )
    return stats
