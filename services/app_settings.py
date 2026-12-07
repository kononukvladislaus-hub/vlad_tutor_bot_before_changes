"""Ключ-значение настройки приложения (тексты для бота и т.п.)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import AppSetting

SETTING_SUBSCRIPTION_PRICES = "subscription_prices"

DEFAULT_SUBSCRIPTION_PRICES = (
    "<b>Стоимость абонементов</b>\n"
    "\n"
    "(Текст с ценами появится здесь. Админ может изменить его через /set_prices.)"
)


async def get_setting(session: AsyncSession, key: str, default: str = "") -> str:
    row = await session.get(AppSetting, key)
    if row is None or row.value is None:
        return default
    return row.value


async def set_setting(session: AsyncSession, key: str, value: str) -> AppSetting:
    row = await session.get(AppSetting, key)
    if row is None:
        row = AppSetting(key=key, value=value)
        session.add(row)
    else:
        row.value = value
    await session.commit()
    await session.refresh(row)
    return row


async def get_subscription_prices_text(session: AsyncSession) -> str:
    text = (await get_setting(session, SETTING_SUBSCRIPTION_PRICES, "")).strip()
    if text:
        return text
    return DEFAULT_SUBSCRIPTION_PRICES


async def set_subscription_prices_text(session: AsyncSession, text: str) -> str:
    cleaned = (text or "").strip()
    if not cleaned:
        cleaned = DEFAULT_SUBSCRIPTION_PRICES
    # Заголовок — всегда в начале, если его нет (HTML).
    if "стоимость абонементов" not in cleaned.lower():
        cleaned = f"<b>Стоимость абонементов</b>\n\n{cleaned}"
    await set_setting(session, SETTING_SUBSCRIPTION_PRICES, cleaned)
    return cleaned
