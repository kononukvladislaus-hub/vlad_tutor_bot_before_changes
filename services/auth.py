"""Проверка ролей пользователей."""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from database import User, UserRole, get_user_by_telegram_id


class AccessDenied(HTTPException):
    def __init__(self, detail: str = "Access denied") -> None:
        super().__init__(status_code=403, detail=detail)


async def get_user_or_none(
    session: AsyncSession,
    telegram_id: int,
) -> User | None:
    return await get_user_by_telegram_id(session, telegram_id)


async def require_student(
    session: AsyncSession,
    telegram_id: int,
) -> User:
    user = await get_user_by_telegram_id(session, telegram_id)
    if user is None or user.role != UserRole.STUDENT:
        raise AccessDenied(
            "Режим «Пробник» с проверкой 2-й части доступен только ученикам.",
        )
    return user


async def require_admin(
    session: AsyncSession,
    telegram_id: int,
) -> User:
    user = await get_user_by_telegram_id(session, telegram_id)
    if user is None or user.role != UserRole.ADMIN:
        raise AccessDenied("Доступно только администраторам.")
    return user
