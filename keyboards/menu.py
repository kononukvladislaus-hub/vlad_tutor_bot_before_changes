import os
from urllib.parse import urlencode

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

from database import UserRole

BTN_PRACTICE_USER = "📚 Нарешка заданий"
BTN_PRACTICE_STUDENT = "📚 Нарешка"
BTN_ENROLL = "🏆 Записаться на обучение"
BTN_MY_HW = "📝 Мои ДЗ"
BTN_SCHEDULE = "🗓️ Расписание и Вебинары"
BTN_PROFILE = "👤 Мой профиль и статус"
BTN_TARIFFS = "💳 Тарифы и абонементы"
# Старые подписи — если у пользователя осталась прежняя клавиатура.
BTN_PRACTICE_USER_LEGACY = "Нарешка заданий"
BTN_PRACTICE_STUDENT_LEGACY = "Нарешка"
BTN_ENROLL_LEGACY = "Записаться на обучение"
BTN_MY_HW_LEGACY = "Мои ДЗ"
BTN_SCHEDULE_LEGACY = "Расписание и Вебинары"
BTN_STATUS_ABONEMENT_LEGACY = "Мой статус/ Абонемент"
BTN_PAYMENT_LEGACY = "Оплата/Подписка"
BTN_STATUS_LEGACY = "Мой статус"
BTN_ADMIN_PANEL = "Панель администратора"
BTN_OPEN_PRACTICE = "Открыть Нарешку"

ADMIN_MAKE_STUDENT = "admin:make_student"
ADMIN_MAKE_USER = "admin:make_user"


def build_web_app_url(
    *,
    telegram_id: int | None = None,
    open: str | None = None,
    **extra: str | int | None,
) -> str | None:
    """WEB_APP_URL с tgId, версией бандла (?v=) и опциональными query-параметрами."""
    from services.webapp_static import webapp_build_version

    base = os.getenv("WEB_APP_URL", "").strip().rstrip("/")
    if not base:
        return None

    params: dict[str, str] = {
        # Новый ?v= после каждой сборки — Telegram WebView не отдаёт старый кэш.
        "v": webapp_build_version(),
    }
    if telegram_id is not None:
        params["tgId"] = str(int(telegram_id))
    if open:
        params["open"] = str(open)
    for key, value in extra.items():
        if value is None or value == "":
            continue
        params[key] = str(value)

    return f"{base}?{urlencode(params)}"


def _practice_button(label: str, telegram_id: int) -> KeyboardButton:
    web_app_url = build_web_app_url(telegram_id=telegram_id)
    if web_app_url:
        return KeyboardButton(
            text=label,
            web_app=WebAppInfo(url=web_app_url),
        )
    return KeyboardButton(text=BTN_OPEN_PRACTICE)


def _homework_button(telegram_id: int) -> KeyboardButton:
    web_app_url = build_web_app_url(telegram_id=telegram_id, open="homework")
    if web_app_url:
        return KeyboardButton(
            text=BTN_MY_HW,
            web_app=WebAppInfo(url=web_app_url),
        )
    return KeyboardButton(text=BTN_MY_HW)


def _schedule_button(telegram_id: int) -> KeyboardButton:
    web_app_url = build_web_app_url(telegram_id=telegram_id, open="schedule")
    if web_app_url:
        return KeyboardButton(
            text=BTN_SCHEDULE,
            web_app=WebAppInfo(url=web_app_url),
        )
    return KeyboardButton(text=BTN_SCHEDULE)


def get_role_keyboard(role: UserRole, telegram_id: int) -> ReplyKeyboardMarkup:
    profile_btn = KeyboardButton(text=BTN_PROFILE)
    tariffs_btn = KeyboardButton(text=BTN_TARIFFS)
    if role == UserRole.USER:
        rows = [
            [_practice_button(BTN_PRACTICE_USER, telegram_id)],
            [KeyboardButton(text=BTN_ENROLL)],  # 🏆 Записаться на обучение
            [profile_btn],
            [tariffs_btn],
        ]
    elif role == UserRole.STUDENT:
        rows = [
            [_practice_button(BTN_PRACTICE_STUDENT, telegram_id)],
            [_homework_button(telegram_id), _schedule_button(telegram_id)],
            [profile_btn],
            [tariffs_btn],
        ]
    else:
        rows = [
            [_practice_button(BTN_PRACTICE_STUDENT, telegram_id)],
            [_homework_button(telegram_id), _schedule_button(telegram_id)],
            [profile_btn],
            [tariffs_btn],
            [KeyboardButton(text=BTN_ADMIN_PANEL)],
        ]

    return ReplyKeyboardMarkup(
        keyboard=rows,
        resize_keyboard=True,
        input_field_placeholder="Выберите раздел меню",
    )


def get_admin_panel_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Сделать учеником",
                    callback_data=ADMIN_MAKE_STUDENT,
                )
            ],
            [
                InlineKeyboardButton(
                    text="Снять статус ученика",
                    callback_data=ADMIN_MAKE_USER,
                )
            ],
            [
                InlineKeyboardButton(
                    text="Тарифы и абонементы",
                    callback_data="admin:set_prices",
                )
            ],
        ]
    )
