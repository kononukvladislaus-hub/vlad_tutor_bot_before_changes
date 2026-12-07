"""Отправка уведомлений в Telegram (админу и ученикам)."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from urllib.parse import urlencode

import httpx
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from database import Part2Submission, PracticeSession, User

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parents[1]
MEDIA_ROOT = BASE_DIR / "static" / "media"

SUBJECT_LABELS = {
    "math": "Математика",
    "physics": "Физика",
}

BOOK_AUTHOR_LABELS = {
    "yashchenko": "Ященко",
    "demidova": "Демидова",
}


def admin_telegram_id() -> int:
    return int(os.getenv("ADMIN_TELEGRAM_ID", "6103323186"))


def _bot_token() -> str:
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("BOT_TOKEN is not configured")
    return token


def _api_url(method: str) -> str:
    return f"https://api.telegram.org/bot{_bot_token()}/{method}"


def _inline_markup_payload(markup: InlineKeyboardMarkup) -> dict:
    """Telegram HTTP API отклоняет null-поля кнопок из полного model_dump()."""
    return markup.model_dump(mode="json", exclude_none=True)


def _score_keyboard(submission_id: int, primary_max: int) -> dict:
    row = [
        InlineKeyboardButton(
            text=str(score),
            callback_data=f"review:score:{submission_id}:{score}",
        )
        for score in range(primary_max + 1)
    ]
    markup = InlineKeyboardMarkup(inline_keyboard=[row])
    return _inline_markup_payload(markup)


async def _send_message(chat_id: int, text: str, reply_markup: dict | None = None) -> None:
    sent = await _send_message_safe(chat_id, text, reply_markup=reply_markup)
    if not sent:
        raise RuntimeError(f"Failed to send Telegram message to chat_id={chat_id}")


async def _send_message_safe(
    chat_id: int,
    text: str,
    *,
    reply_markup: dict | None = None,
) -> bool:
    payload: dict = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
    if reply_markup:
        payload["reply_markup"] = reply_markup

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(_api_url("sendMessage"), json=payload)
            if response.status_code >= 400:
                try:
                    detail = response.json()
                except ValueError:
                    detail = response.text
                logger.warning(
                    "Telegram sendMessage failed chat_id=%s status=%s detail=%s",
                    chat_id,
                    response.status_code,
                    detail,
                )
                # Частый кейс: битая inline-клавиатура — шлём текст без кнопок.
                if reply_markup is not None:
                    fallback = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
                    retry = await client.post(_api_url("sendMessage"), json=fallback)
                    if retry.status_code < 400:
                        logger.warning(
                            "Telegram sendMessage recovered without reply_markup chat_id=%s",
                            chat_id,
                        )
                        return True
                    logger.warning(
                        "Telegram sendMessage fallback failed chat_id=%s status=%s detail=%s",
                        chat_id,
                        retry.status_code,
                        retry.text[:500],
                    )
                return False
            return True
    except Exception:
        logger.exception("Telegram sendMessage failed chat_id=%s", chat_id)
        return False


async def _send_photo(
    chat_id: int,
    photo_path: Path,
    caption: str,
    reply_markup: dict | None = None,
) -> None:
    form: dict[str, str] = {
        "chat_id": str(chat_id),
        "caption": caption,
        "parse_mode": "HTML",
    }
    if reply_markup:
        form["reply_markup"] = json.dumps(reply_markup)

    async with httpx.AsyncClient(timeout=60.0) as client:
        with photo_path.open("rb") as photo_file:
            files = {"photo": (photo_path.name, photo_file, "image/jpeg")}
            response = await client.post(_api_url("sendPhoto"), data=form, files=files)
            response.raise_for_status()


def _resolve_attachment_path(attachment_url: str | None) -> Path | None:
    if not attachment_url:
        return None

    relative = attachment_url.removeprefix("/media/").removeprefix("media/")
    path = MEDIA_ROOT / relative
    if path.exists() and path.is_file():
        return path
    return None


def _student_label(user: User | None) -> str:
    if user is None:
        return "Неизвестный ученик"
    name = " ".join(part for part in [user.first_name, user.last_name] if part).strip()
    username = f"@{user.username}" if user.username else "без username"
    return f"{name or 'Ученик'} ({username}, id {user.telegram_id})"


def _student_profile_link(user: User | None) -> str:
    if user is None:
        return "—"
    if user.username:
        return f"https://t.me/{user.username}"
    return f"tg://user?id={user.telegram_id}"


async def notify_admin_enrollment(
    *,
    user: User | None,
    action: str,
    direction: str,
    slot: str,
    from_slot: str | None = None,
    request_id: int | None = None,
    needs_approval: bool = False,
) -> bool:
    """Мгновенное уведомление админу о записи / смене группы или формата."""
    from services.learning_directions import direction_label, slot_label

    admin_id = admin_telegram_id()
    name = " ".join(
        part for part in [(user.first_name if user else None), (user.last_name if user else None)] if part
    ).strip() or "—"
    username = f"@{user.username}" if user and user.username else "—"
    profile = _student_profile_link(user)
    user_id = user.id if user else "—"
    telegram_id = user.telegram_id if user else "—"

    if action == "transfer":
        title = "Заявка на смену группы / формата" if needs_approval else "Смена группы / формата обучения"
        change_line = (
            f"Смена: <b>{slot_label(from_slot)}</b> → <b>{slot_label(slot)}</b>\n"
        )
    else:
        title = "Заявка на индивидуальное обучение" if needs_approval else "Новая запись на обучение"
        change_line = f"Формат: <b>{slot_label(slot)}</b>\n"

    pending_line = ""
    if needs_approval:
        pending_line = "\n⏳ Требуется ваше одобрение.\n"

    text = (
        f"🎓 <b>{title}</b>\n"
        f"Направление: <b>{direction_label(direction)}</b>\n"
        f"{change_line}"
        f"{pending_line}"
        f"\n"
        f"Имя: {name}\n"
        f"Username: {username}\n"
        f"Профиль: {profile}\n"
        f"user_id: <code>{user_id}</code>\n"
        f"telegram_id: <code>{telegram_id}</code>"
    )
    if request_id is not None:
        text += f"\nrequest_id: <code>{request_id}</code>"

    reply_markup = None
    if needs_approval and request_id is not None:
        markup = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="✅ Одобрить",
                        callback_data=f"enrollreq:ok:{request_id}",
                    ),
                    InlineKeyboardButton(
                        text="❌ Отклонить",
                        callback_data=f"enrollreq:no:{request_id}",
                    ),
                ]
            ]
        )
        reply_markup = _inline_markup_payload(markup)

    sent = await _send_message_safe(admin_id, text, reply_markup=reply_markup)
    if not sent:
        logger.error(
            "Failed to notify admin about enrollment action=%s request_id=%s "
            "direction=%s slot=%s user_telegram_id=%s",
            action,
            request_id,
            direction,
            slot,
            telegram_id,
        )
    return sent


async def notify_user_text(telegram_id: int, text: str) -> bool:
    """Простое текстовое уведомление пользователю."""
    return await _send_message_safe(int(telegram_id), text)


async def notify_admin_task_error_report(
    *,
    user: User | None,
    comment: str,
    task_public_id: int,
    book_task_id: int | None,
    variant_number: int | None,
    task_number: int | None,
    book_author: str | None = None,
    book_year: int | None = None,
    source_type: str | None = None,
) -> bool:
    """Тикет «Сообщить об ошибке» → админу в Telegram."""
    import html

    admin_id = admin_telegram_id()
    name = " ".join(
        part
        for part in [
            (user.first_name if user else None),
            (user.last_name if user else None),
        ]
        if part
    ).strip() or "—"
    username = f"@{user.username}" if user and user.username else "—"
    profile = _student_profile_link(user)
    safe_comment = html.escape((comment or "").strip()[:2000]) or "—"

    context_lines = [
        f"task_id (API/public): <code>{task_public_id}</code>",
    ]
    if book_task_id is not None:
        context_lines.append(f"BookTask.id: <code>{book_task_id}</code>")
    if variant_number is not None:
        context_lines.append(f"Вариант: <b>{variant_number}</b>")
    if task_number is not None:
        context_lines.append(f"Задание №: <b>{task_number}</b>")
    if book_author:
        context_lines.append(
            f"Сборник: {_book_author_label(book_author)}"
            + (f" {book_year}" if book_year else "")
        )
    if source_type:
        context_lines.append(f"Источник: <code>{html.escape(source_type)}</code>")

    text = (
        "🐞 <b>Сообщение об ошибке в задаче</b>\n"
        f"От: {html.escape(name)} ({username})\n"
        f"Профиль: {profile}\n"
        f"user_id: <code>{user.id if user else '—'}</code>\n"
        f"telegram_id: <code>{user.telegram_id if user else '—'}</code>\n"
        "\n"
        + "\n".join(context_lines)
        + "\n\n"
        f"<b>Комментарий:</b>\n{safe_comment}"
    )
    return await _send_message_safe(admin_id, text)


async def notify_admin_part2_review(
    session: AsyncSession,
    practice_session: PracticeSession,
) -> int:
    """Отправляет администратору все решения 2-й части. Возвращает число сообщений."""
    admin_id = admin_telegram_id()

    result = await session.execute(
        select(PracticeSession)
        .options(
            selectinload(PracticeSession.part2_submissions),
            selectinload(PracticeSession.user),
        )
        .where(PracticeSession.id == practice_session.id)
    )
    loaded = result.scalar_one()

    student = loaded.user
    submissions = sorted(loaded.part2_submissions, key=lambda item: item.task_number)
    if not submissions:
        await _send_message(
            admin_id,
            (
                f"📋 <b>Пробник без решений 2-й части</b>\n"
                f"Ученик: {_student_label(student)}\n"
                f"Предмет: {loaded.subject.value}\n"
                f"Сборник: {loaded.book_author.value if loaded.book_author else '—'} "
                f"{loaded.book_year or ''}, вариант {loaded.variant_number or '—'}\n"
                f"1-я часть: {loaded.part1_primary_score or 0}/"
                f"{loaded.part1_primary_max or '—'} перв.\n"
                f"Session #{loaded.id}"
            ),
        )
        return 1

    header = (
        f"📝 <b>Новый пробник на проверку</b>\n"
        f"Ученик: {_student_label(student)}\n"
        f"Предмет: {loaded.subject.value}\n"
        f"Сборник: {loaded.book_author.value if loaded.book_author else '—'} "
        f"{loaded.book_year or ''}, вариант {loaded.variant_number or '—'}\n"
        f"1-я часть: {loaded.part1_primary_score or 0}/"
        f"{loaded.part1_primary_max or '—'} перв.\n"
        f"Session #{loaded.id}\n\n"
        f"Нажмите кнопку с баллом под каждым заданием:"
    )
    await _send_message(admin_id, header)

    sent = 1
    for submission in submissions:
        primary_max = submission.primary_max or 0
        caption = (
            f"<b>Задание №{submission.task_number}</b>\n"
            f"Макс. {primary_max} перв. балл(ов)\n"
            f"Submission #{submission.id}"
        )
        if submission.answer_text:
            caption += f"\n\nТекст решения:\n{submission.answer_text[:3500]}"

        keyboard = _score_keyboard(submission.id, primary_max)
        photo_path = _resolve_attachment_path(submission.attachment_url)

        try:
            if photo_path is not None:
                await _send_photo(admin_id, photo_path, caption, keyboard)
            else:
                await _send_message(
                    admin_id,
                    caption + "\n\n(Фото не прикреплено)",
                    keyboard,
                )
            sent += 1
        except Exception:
            logger.exception(
                "Failed to notify admin about submission_id=%s",
                submission.id,
            )

    return sent


async def notify_student_session_reviewed(
    student_telegram_id: int,
    session_detail: dict,
) -> None:
    test_score = session_detail.get("test_score")
    test_score_max = session_detail.get("test_score_max") or 100
    part1 = session_detail.get("part1_primary_score") or 0
    part1_max = session_detail.get("part1_primary_max") or "—"
    label = session_detail.get("label") or "Пробник"

    text = (
        f"✅ <b>Пробник проверен</b>\n\n"
        f"{label}\n"
        f"1-я часть: {part1}/{part1_max} перв.\n"
    )
    if test_score is not None:
        text += f"Тестовый балл: <b>{test_score}</b>/{test_score_max}\n"
    text += "\nРезультат доступен во вкладке «Статистика → Пробники»."

    await _send_message(student_telegram_id, text)


def web_app_base_url() -> str:
    return os.getenv("WEB_APP_URL", "").strip().rstrip("/")


def build_assignment_webapp_url(
    *,
    work_type: str,
    telegram_id: int | None = None,
    assignment_id: int | None = None,
    work_assignment_id: int | None = None,
    subject: str | None = None,
    book_year: int | None = None,
    variant_number: int | None = None,
) -> str:
    from keyboards.menu import build_web_app_url

    url = build_web_app_url(
        telegram_id=telegram_id,
        open=work_type,
        assignment_id=assignment_id,
        work_assignment_id=work_assignment_id,
        subject=subject,
        book_year=book_year,
        variant_number=variant_number,
    )
    return url or ""


def _assignment_open_keyboard(webapp_url: str, *, work_type: str = "homework") -> dict | None:
    if not webapp_url:
        return None
    button_text = "Открыть ДЗ" if work_type == "homework" else "Открыть пробник"
    markup = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=button_text,
                    web_app=WebAppInfo(url=webapp_url),
                )
            ]
        ]
    )
    return _inline_markup_payload(markup)


def _subject_label(subject: str | None) -> str:
    if not subject:
        return "—"
    return SUBJECT_LABELS.get(subject, subject)


def _book_author_label(author: str | None) -> str:
    if not author:
        return "—"
    return BOOK_AUTHOR_LABELS.get(author, author)


def _normalize_assignment_notification(
    item: dict,
    *,
    template_type: str | None = None,
) -> dict | None:
    student_telegram_id = item.get("student_telegram_id")
    if student_telegram_id is None:
        return None

    mock_payload = item.get("mock_exam_assignment")
    work_type = template_type or item.get("template_type") or "mock_exam"

    if mock_payload:
        source = mock_payload
        work_type = "mock_exam"
    elif work_type == "mock_exam" and item.get("subject"):
        source = item
    else:
        source = item
        work_type = "homework"

    if work_type == "mock_exam":
        subject = source.get("subject")
        book_author = source.get("book_author")
        book_year = source.get("book_year")
        variant_number = source.get("variant_number")
        title = (
            item.get("template_title")
            or source.get("label")
            or source.get("work_template_title")
            or "Пробник"
        )
        details = (
            f"Предмет: {_subject_label(subject)}\n"
            f"Сборник: {_book_author_label(book_author)} "
            f"{book_year or '—'}, вариант {variant_number or '—'}"
        )
        assignment_id = source.get("assignment_id") or item.get("assignment_id")
        webapp_url = build_assignment_webapp_url(
            work_type="mock_exam",
            telegram_id=int(student_telegram_id),
            assignment_id=assignment_id,
            subject=subject,
            book_year=book_year,
            variant_number=variant_number,
        )
    else:
        title = item.get("template_title") or "Домашнее задание"
        subject = item.get("subject")
        details = f"Предмет: {_subject_label(subject)}" if subject else ""
        work_assignment_id = item.get("work_assignment_id") or item.get("assignment_id")
        webapp_url = build_assignment_webapp_url(
            work_type="homework",
            telegram_id=int(student_telegram_id),
            work_assignment_id=work_assignment_id,
            subject=subject,
        )

    return {
        "student_telegram_id": int(student_telegram_id),
        "work_type": work_type,
        "title": title,
        "details": details.strip(),
        "note": item.get("note"),
        "webapp_url": webapp_url,
    }


def _assignment_notification_text(payload: dict) -> str:
    work_type = payload["work_type"]
    header = "📝 <b>Новое домашнее задание</b>" if work_type == "homework" else "📋 <b>Новый пробник</b>"
    lines = [header, "", payload["title"]]
    if payload.get("details"):
        lines.extend(["", payload["details"]])
    if payload.get("note"):
        lines.extend(["", f"Комментарий: {payload['note']}"])
    if payload.get("webapp_url"):
        lines.extend(["", "Нажмите кнопку ниже, чтобы открыть задание в «Нарешке»."])
    else:
        lines.extend(
            [
                "",
                "Откройте «Нарешку» через меню бота — задание уже доступно во вкладке «Статистика».",
            ]
        )
    return "\n".join(lines)


async def notify_student_new_assignment(
    item: dict,
    *,
    template_type: str | None = None,
) -> bool:
    payload = _normalize_assignment_notification(item, template_type=template_type)
    if payload is None:
        return False

    text = _assignment_notification_text(payload)
    keyboard = _assignment_open_keyboard(payload["webapp_url"], work_type=payload["work_type"])
    return await _send_message_safe(
        payload["student_telegram_id"],
        text,
        reply_markup=keyboard,
    )


async def notify_students_about_new_assignments(
    assignments: list[dict],
    *,
    template_type: str | None = None,
) -> dict[str, int | list[str]]:
    sent = 0
    failed = 0
    warnings: list[str] = []

    for item in assignments:
        student_label = item.get("student_display_name") or item.get("student_telegram_id")
        try:
            ok = await notify_student_new_assignment(item, template_type=template_type)
            if ok:
                sent += 1
            else:
                failed += 1
                warnings.append(
                    f"Не удалось отправить уведомление ученику {student_label}. "
                    "Возможно, бот заблокирован или ученик ещё не запускал его.",
                )
        except Exception:
            failed += 1
            warnings.append(
                f"Не удалось отправить уведомление ученику {student_label}.",
            )
            logger.exception(
                "Unexpected error while notifying student telegram_id=%s",
                item.get("student_telegram_id"),
            )

    if assignments:
        logger.info(
            "Assignment notifications sent=%s failed=%s total=%s",
            sent,
            failed,
            len(assignments),
        )

    return {"sent": sent, "failed": failed, "warnings": warnings}


async def notify_subscription_expiring_soon(user: User, *, days_left: int = 3) -> bool:
    """Ученику: подписка заканчивается через N дней."""
    from services.author_contact import author_telegram_url, author_telegram_username
    from services.subscription import format_subscription_until

    until_text = format_subscription_until(user.subscription_until)
    text = (
        f"⏳ <b>Подписка скоро закончится</b>\n\n"
        f"До конца статуса «Ученик» осталось <b>{days_left}</b> дн. "
        f"(до {until_text}).\n\n"
        f"Чтобы продлить, напишите автору "
        f"<a href=\"{author_telegram_url()}\">@{author_telegram_username()}</a> "
        f"и укажите свой Telegram ID: <code>{user.telegram_id}</code>."
    )
    return await _send_message_safe(user.telegram_id, text)


async def notify_admin_subscription_expiring_soon(user: User, *, days_left: int = 3) -> bool:
    """Админу: у ученика через N дней сгорает подписка."""
    from services.subscription import format_subscription_until

    name = " ".join(
        part for part in [user.first_name, user.last_name] if part
    ).strip() or "—"
    username = f"@{user.username}" if user.username else "—"
    until_text = format_subscription_until(user.subscription_until)
    text = (
        f"🔔 <b>Подписка ученика истекает через {days_left} дн.</b>\n"
        f"Имя: {name}\n"
        f"Username: {username}\n"
        f"Telegram ID: <code>{user.telegram_id}</code>\n"
        f"До: <b>{until_text}</b>\n\n"
        f"Продлить: /extend_subscription {user.telegram_id} 30"
    )
    return await _send_message_safe(admin_telegram_id(), text)
