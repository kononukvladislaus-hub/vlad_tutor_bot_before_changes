"""Подтягивание профиля и аватарки пользователя через Telegram Bot API."""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from database import User

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
AVATAR_DIR = BASE_DIR / "static" / "media" / "avatars"
AVATAR_CACHE_SECONDS = 24 * 60 * 60


def _bot_token() -> str:
    return os.getenv("BOT_TOKEN", "").strip()


def avatar_public_url(telegram_id: int) -> str | None:
    path = AVATAR_DIR / f"{telegram_id}.jpg"
    if path.is_file() and path.stat().st_size > 0:
        return f"/media/avatars/{telegram_id}.jpg"
    return None


def _avatar_is_fresh(telegram_id: int) -> bool:
    path = AVATAR_DIR / f"{telegram_id}.jpg"
    if not path.is_file() or path.stat().st_size <= 0:
        return False
    age = time.time() - path.stat().st_mtime
    return age < AVATAR_CACHE_SECONDS


async def sync_telegram_profile(
    session: AsyncSession,
    user: User,
    *,
    force_photo: bool = False,
) -> str | None:
    """
    Обновляет username/имя из Telegram и кэширует аватар в static/media/avatars.
    Работает и при auth через tgId (без initData).
    """
    token = _bot_token()
    if not token:
        return avatar_public_url(user.telegram_id)

    needs_profile = not (user.first_name or user.username)
    needs_photo = force_photo or not _avatar_is_fresh(user.telegram_id)
    if not needs_profile and not needs_photo:
        return avatar_public_url(user.telegram_id)

    bot = Bot(token=token)
    changed = False
    try:
        if needs_profile:
            try:
                chat = await bot.get_chat(user.telegram_id)
                if getattr(chat, "username", None):
                    user.username = chat.username
                    changed = True
                if getattr(chat, "first_name", None):
                    user.first_name = chat.first_name
                    changed = True
                if getattr(chat, "last_name", None):
                    user.last_name = chat.last_name
                    changed = True
            except TelegramAPIError as exc:
                logger.warning(
                    "get_chat failed for telegram_id=%s: %s",
                    user.telegram_id,
                    exc,
                )

        if needs_photo:
            try:
                photos = await bot.get_user_profile_photos(user.telegram_id, limit=1)
                if photos.total_count > 0 and photos.photos:
                    # Берём самое крупное фото из первой пачки.
                    sizes = photos.photos[0]
                    best = sizes[-1]
                    file = await bot.get_file(best.file_id)
                    if not file.file_path:
                        raise TelegramAPIError("Empty file_path for profile photo")
                    AVATAR_DIR.mkdir(parents=True, exist_ok=True)
                    dest = AVATAR_DIR / f"{user.telegram_id}.jpg"
                    await bot.download_file(file.file_path, destination=dest)
            except TelegramAPIError as exc:
                logger.warning(
                    "get_user_profile_photos failed for telegram_id=%s: %s",
                    user.telegram_id,
                    exc,
                )

        if changed:
            await session.commit()
            await session.refresh(user)
    finally:
        await bot.session.close()

    return avatar_public_url(user.telegram_id)
