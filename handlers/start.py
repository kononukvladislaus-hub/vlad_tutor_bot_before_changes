from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    WebAppInfo,
)

from database import Database, get_or_create_user
from keyboards.menu import build_web_app_url, get_role_keyboard
from services.subscription import sync_user_subscription_status

router = Router()


@router.message(CommandStart())
async def cmd_start(message: Message, db: Database) -> None:
    async for session in db.get_session():
        user = await get_or_create_user(
            session,
            telegram_id=message.from_user.id,
            username=message.from_user.username,
            first_name=message.from_user.first_name,
            last_name=message.from_user.last_name,
        )
        user = await sync_user_subscription_status(session, user)
        role = user.role

    telegram_id = message.from_user.id
    greeting = _build_greeting(message.from_user.first_name)
    web_app_markup = _web_app_cta_keyboard(telegram_id)

    await message.answer(
        greeting,
        reply_markup=web_app_markup or get_role_keyboard(role, telegram_id),
    )

    # Меню reply-клавиатуры — отдельным сообщением, если CTA уже на inline-кнопке.
    if web_app_markup is not None:
        await message.answer(
            "Меню бота всегда под рукой ниже",
            reply_markup=get_role_keyboard(role, telegram_id),
        )


def _build_greeting(first_name: str | None) -> str:
    name = (first_name or "").strip()
    hello = f"Привет, {name}👋" if name else "Привет👋"

    return (
        f"{hello}\n\n"
        "Я Владислав (@Vlad_tutor) — студент НИУ ВШЭ и ИТ-кампуса «НЕЙМАРК», "
        "репетитор по физике и математике (сдал физику на 100 баллов, а профильную математику "
        "на 98, русский на 94 и информатику на 93 в самый сложный год по ЕГЭ — 2025), а также создатель этого проекта 📐⚡\n\n"
        "Этот бот создан для того, чтобы сделать подготовку к экзаменам максимально эффективной "
        "и удобной. Здесь ты можешь собирать актуальные варианты из задач ФИПИ ,сборников "
        "Ященко и Демидовой и решать их прямо во встроенном WebApp 📚🚀\n\n"
        "Жми на кнопку ниже или выбирай «Нарешка» в меню, чтобы открыть платформу и начать разбор 💻"
    )


def _web_app_cta_keyboard(telegram_id: int) -> InlineKeyboardMarkup | None:
    from services.author_contact import author_telegram_url

    web_app_url = build_web_app_url(telegram_id=telegram_id)
    author_url = author_telegram_url()
    rows: list[list[InlineKeyboardButton]] = []
    if web_app_url:
        rows.append(
            [
                InlineKeyboardButton(
                    text="Открыть платформу с вариантами",
                    web_app=WebAppInfo(url=web_app_url),
                )
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text="Связаться с автором",
                url=author_url,
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)
