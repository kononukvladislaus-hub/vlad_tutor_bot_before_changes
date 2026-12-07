import json
import logging

from aiogram import F, Router
from aiogram.types import Message, WebAppInfo
from aiogram.utils.keyboard import ReplyKeyboardBuilder

from keyboards.menu import (
    BTN_MY_HW,
    BTN_MY_HW_LEGACY,
    BTN_OPEN_PRACTICE,
    BTN_PRACTICE_STUDENT,
    BTN_PRACTICE_STUDENT_LEGACY,
    BTN_PRACTICE_USER,
    BTN_PRACTICE_USER_LEGACY,
    BTN_SCHEDULE,
    BTN_SCHEDULE_LEGACY,
    build_web_app_url,
)

router = Router()
logger = logging.getLogger(__name__)


@router.message(F.text == BTN_OPEN_PRACTICE)
async def open_practice_web_app(message: Message) -> None:
    """Fallback, когда WEB_APP_URL не задан — показываем кнопку с Web App."""
    web_app_url = build_web_app_url(telegram_id=message.from_user.id)
    if not web_app_url:
        await message.answer(
            "Web App «Нарешка» пока не настроен.\n"
            "Администратор должен указать WEB_APP_URL в .env."
        )
        return

    builder = ReplyKeyboardBuilder()
    builder.button(
        text="Открыть Нарешку",
        web_app=WebAppInfo(url=web_app_url),
    )
    builder.adjust(1)

    await message.answer(
        "Нажмите кнопку ниже, чтобы открыть интерактивную «Нарешку»:",
        reply_markup=builder.as_markup(resize_keyboard=True),
    )


@router.message(
    F.text.in_(
        {
            BTN_PRACTICE_USER,
            BTN_PRACTICE_STUDENT,
            BTN_PRACTICE_USER_LEGACY,
            BTN_PRACTICE_STUDENT_LEGACY,
        }
    )
)
async def practice_button_without_web_app(message: Message) -> None:
    """Обработка текстового нажатия, если кнопка не привязана к Web App."""
    web_app_url = build_web_app_url(telegram_id=message.from_user.id)
    if web_app_url:
        return

    await open_practice_web_app(message)


@router.message(F.text.in_({BTN_MY_HW, BTN_MY_HW_LEGACY}))
async def open_homework_web_app(message: Message) -> None:
    web_app_url = build_web_app_url(
        telegram_id=message.from_user.id,
        open="homework",
    )
    if not web_app_url:
        await message.answer(
            "Web App «Мои ДЗ» пока не настроен.\n"
            "Администратор должен указать WEB_APP_URL в .env."
        )
        return

    builder = ReplyKeyboardBuilder()
    builder.button(
        text="Открыть «Мои ДЗ»",
        web_app=WebAppInfo(url=web_app_url),
    )
    builder.adjust(1)

    await message.answer(
        "Нажмите кнопку ниже, чтобы открыть раздел «Мои ДЗ»:",
        reply_markup=builder.as_markup(resize_keyboard=True),
    )


@router.message(F.text.in_({BTN_SCHEDULE, BTN_SCHEDULE_LEGACY}))
async def open_schedule_web_app(message: Message) -> None:
    web_app_url = build_web_app_url(
        telegram_id=message.from_user.id,
        open="schedule",
    )
    if not web_app_url:
        await message.answer(
            "Web App «Расписание» пока не настроен.\n"
            "Администратор должен указать WEB_APP_URL в .env."
        )
        return

    builder = ReplyKeyboardBuilder()
    builder.button(
        text="Открыть расписание",
        web_app=WebAppInfo(url=web_app_url),
    )
    builder.adjust(1)

    await message.answer(
        "Нажмите кнопку ниже, чтобы открыть «Расписание и вебинары»:",
        reply_markup=builder.as_markup(resize_keyboard=True),
    )


@router.message(F.web_app_data)
async def practice_web_app_data(message: Message) -> None:
    """Заготовка: приём данных из Telegram Web App после решения заданий."""
    raw_data = message.web_app_data.data
    logger.debug("Web App data from user %s: %s", message.from_user.id, raw_data)

    try:
        payload = json.loads(raw_data)
    except json.JSONDecodeError:
        payload = {"raw": raw_data}

    # TODO: сохранить результат в БД (HomeworkSubmission / статистика нарешки)
    await message.answer(
        "Данные из «Нарешки» получены.\n"
        f"Ответ сервера: <code>{json.dumps(payload, ensure_ascii=False)}</code>",
        parse_mode="HTML",
    )
