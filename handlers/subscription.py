"""Профиль / тарифы и абонементы."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.enums import ParseMode
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from database import Database, get_or_create_user
from keyboards.menu import (
    BTN_PAYMENT_LEGACY,
    BTN_PROFILE,
    BTN_STATUS_ABONEMENT_LEGACY,
    BTN_STATUS_LEGACY,
    BTN_TARIFFS,
)
from services.app_settings import get_subscription_prices_text
from services.author_contact import author_telegram_url
from services.stats import get_drill_stats
from services.subscription import (
    build_profile_text,
    build_tariffs_text,
    sync_user_subscription_status,
)

router = Router()

PROFILE_BUTTON_TEXTS = {
    BTN_PROFILE,
    BTN_STATUS_ABONEMENT_LEGACY,
    BTN_PAYMENT_LEGACY,
    BTN_STATUS_LEGACY,
}

TARIFFS_BUTTON_TEXTS = {
    BTN_TARIFFS,
}


def contact_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Связаться с автором",
                    url=author_telegram_url(),
                )
            ]
        ]
    )


@router.message(F.text.in_(PROFILE_BUTTON_TEXTS))
async def show_profile(message: Message, db: Database) -> None:
    async for session in db.get_session():
        user = await get_or_create_user(
            session,
            telegram_id=message.from_user.id,
            username=message.from_user.username,
            first_name=message.from_user.first_name,
            last_name=message.from_user.last_name,
        )
        user = await sync_user_subscription_status(session, user)
        drill = await get_drill_stats(session, user.telegram_id)
        text = build_profile_text(user, solved_count=drill.get("total_solved", 0))

    await message.answer(
        text,
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
        reply_markup=contact_keyboard(),
    )


@router.message(F.text.in_(TARIFFS_BUTTON_TEXTS))
async def show_tariffs(message: Message, db: Database) -> None:
    async for session in db.get_session():
        prices = await get_subscription_prices_text(session)
        text = build_tariffs_text(prices)

    await message.answer(
        text,
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
        reply_markup=contact_keyboard(),
    )
