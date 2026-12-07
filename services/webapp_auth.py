"""Авторизация Telegram WebApp через initData."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import AsyncGenerator, Callable

from aiogram.utils.web_app import safe_parse_webapp_init_data
from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from database import User, UserRole, get_or_create_user, get_user_by_telegram_id
from services.auth import AccessDenied

INIT_DATA_HEADER = "X-Telegram-Init-Data"
DEV_TELEGRAM_ID_HEADER = "X-Dev-Telegram-Id"
TELEGRAM_USER_ID_HEADER = "X-Telegram-User-Id"
DEFAULT_INIT_DATA_MAX_AGE_SECONDS = 86_400


@dataclass(frozen=True, slots=True)
class AuthenticatedTelegramUser:
    id: int
    username: str | None
    first_name: str | None
    last_name: str | None


def _env_flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _dev_auth_enabled() -> bool:
    """Локальный fallback только когда initData отсутствует целиком."""
    return _env_flag("ALLOW_DEV_AUTH")


def _tg_id_fallback_enabled() -> bool:
    """
    Разрешить авторизацию по tgId из URL/заголовка, если initData нет
    (туннель / мобильный WebView без initData). По умолчанию включено.
    """
    raw = os.getenv("ALLOW_TG_ID_FALLBACK", "").strip()
    if not raw:
        return True
    return raw.lower() in {"1", "true", "yes", "on"}


def _use_dev_user_enabled() -> bool:
    """Явный локальный режим тестового пользователя (только без initData)."""
    return _env_flag("USE_DEV_USER")


def _init_data_max_age_seconds() -> int:
    raw = os.getenv("TELEGRAM_INIT_DATA_MAX_AGE_SECONDS", "").strip()
    if not raw:
        return DEFAULT_INIT_DATA_MAX_AGE_SECONDS
    try:
        return max(60, int(raw))
    except ValueError:
        return DEFAULT_INIT_DATA_MAX_AGE_SECONDS


def _parse_int_env(*names: str) -> int | None:
    for name in names:
        raw = os.getenv(name, "").strip()
        if not raw:
            continue
        try:
            return int(raw)
        except ValueError:
            continue
    return None


def _dev_telegram_id_from_env() -> int | None:
    """ID только из явных переменных окружения — без захардкоженных telegram_id."""
    if _use_dev_user_enabled():
        # Требуется явный DEV_TELEGRAM_ID / DEV_STUDENT_TELEGRAM_ID
        return _parse_int_env("DEV_TELEGRAM_ID", "DEV_STUDENT_TELEGRAM_ID")
    # USE_DEV_USER выключен: только DEV_TELEGRAM_ID или ADMIN_TELEGRAM_ID (для локалки)
    return _parse_int_env("DEV_TELEGRAM_ID", "ADMIN_TELEGRAM_ID")


def _resolve_dev_telegram_user(request: Request) -> AuthenticatedTelegramUser | None:
    """Fallback только для локальной разработки при полном отсутствии initData."""
    if not _dev_auth_enabled():
        return None

    # USE_DEV_USER=true требует явный DEV_TELEGRAM_ID / DEV_STUDENT_TELEGRAM_ID.
    # При USE_DEV_USER=false — DEV_TELEGRAM_ID или ADMIN_TELEGRAM_ID из env / заголовок.
    dev_id_raw = (
        request.headers.get(DEV_TELEGRAM_ID_HEADER, "").strip()
        or request.headers.get(TELEGRAM_USER_ID_HEADER, "").strip()
    )
    if not dev_id_raw:
        if _use_dev_user_enabled() and not _parse_int_env(
            "DEV_TELEGRAM_ID", "DEV_STUDENT_TELEGRAM_ID"
        ):
            return None
        dev_id = _dev_telegram_id_from_env()
        if dev_id is None:
            return None
    else:
        try:
            dev_id = int(dev_id_raw)
        except ValueError as exc:
            raise HTTPException(
                status_code=401,
                detail="Invalid dev telegram id",
            ) from exc

    username = os.getenv("DEV_TELEGRAM_USERNAME", "").strip() or None
    first_name = os.getenv("DEV_TELEGRAM_FIRST_NAME", "").strip() or None
    last_name = os.getenv("DEV_TELEGRAM_LAST_NAME", "").strip() or None

    return AuthenticatedTelegramUser(
        id=dev_id,
        username=username,
        first_name=first_name,
        last_name=last_name,
    )


def _extract_telegram_user_id_header(request: Request) -> int | None:
    """Telegram ID из заголовка (фронт берёт из ?tgId= в URL бота)."""
    candidates = (
        TELEGRAM_USER_ID_HEADER,
        "X-Telegram-Id",
        "x-telegram-user-id",
        "x-telegram-id",
        DEV_TELEGRAM_ID_HEADER,
    )
    for name in candidates:
        raw = request.headers.get(name, "").strip()
        if not raw:
            continue
        try:
            value = int(raw)
        except ValueError as exc:
            raise HTTPException(
                status_code=401,
                detail="Invalid telegram user id",
            ) from exc
        if value <= 0:
            raise HTTPException(
                status_code=401,
                detail="Invalid telegram user id",
            )
        return value
    return None


def _resolve_url_telegram_user(request: Request) -> AuthenticatedTelegramUser | None:
    """
    Идентификация по tgId из URL/заголовка, когда initData отсутствует
    (открытие через туннель и т.п.). Бот сам вшивает ?tgId= в WebApp URL.
    """
    if not _tg_id_fallback_enabled():
        return None

    tg_id = _extract_telegram_user_id_header(request)
    if tg_id is None:
        return None

    return AuthenticatedTelegramUser(
        id=tg_id,
        username=None,
        first_name=None,
        last_name=None,
    )


def _bot_token() -> str:
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise HTTPException(status_code=500, detail="BOT_TOKEN is not configured")
    return token


def extract_init_data(request: Request) -> str | None:
    """Достаём initData из заголовков (несколько имён — устойчивость к прокси)."""
    candidates = (
        INIT_DATA_HEADER,  # X-Telegram-Init-Data
        "X-Telegram-InitData",
        "x-telegram-init-data",
        "x-telegram-initdata",
    )
    for name in candidates:
        value = request.headers.get(name)
        if value and value.strip():
            return value.strip()

    # Обход всех заголовков на случай иной нормализации имени.
    for key, value in request.headers.items():
        normalized = key.lower().replace("_", "-")
        if normalized in {"x-telegram-init-data", "x-telegram-initdata"} and value.strip():
            return value.strip()

    authorization = request.headers.get("Authorization") or request.headers.get("authorization") or ""
    authorization = authorization.strip()
    if authorization.lower().startswith("tma "):
        value = authorization[4:].strip()
        return value or None
    return None


def validate_init_data(init_data: str) -> AuthenticatedTelegramUser:
    try:
        parsed = safe_parse_webapp_init_data(_bot_token(), init_data)
    except ValueError as exc:
        raise HTTPException(
            status_code=401,
            detail="Invalid Telegram init data",
        ) from exc

    if parsed.user is None:
        raise HTTPException(
            status_code=401,
            detail="Telegram init data has no user",
        )

    auth_timestamp = int(parsed.auth_date.timestamp())
    if time.time() - auth_timestamp > _init_data_max_age_seconds():
        raise HTTPException(
            status_code=401,
            detail="Telegram init data expired",
        )

    return AuthenticatedTelegramUser(
        id=parsed.user.id,
        username=parsed.user.username,
        first_name=parsed.user.first_name,
        last_name=parsed.user.last_name,
    )


async def get_authenticated_telegram_user(request: Request) -> AuthenticatedTelegramUser:
    init_data = extract_init_data(request)
    if init_data:
        # Реальный Telegram WebApp: строго парсим initData, без подмены на dev-user.
        user = validate_init_data(init_data)
        print(
            f"[webapp_auth] initData OK → telegram_id={user.id} "
            f"username={user.username!r} len={len(init_data)}",
            flush=True,
        )
        return user

    # 1) tgId из URL бота (?tgId=) → заголовок X-Telegram-User-Id
    url_user = _resolve_url_telegram_user(request)
    if url_user is not None:
        print(
            f"[webapp_auth] tgId fallback → telegram_id={url_user.id}",
            flush=True,
        )
        return url_user

    # 2) Локальный браузер: ALLOW_DEV_AUTH / USE_DEV_USER
    print(
        "[webapp_auth] no initData in request; "
        f"allow_dev={_dev_auth_enabled()} "
        f"allow_tg_id={_tg_id_fallback_enabled()} "
        f"user_header={request.headers.get(TELEGRAM_USER_ID_HEADER)!r} "
        f"dev_header={request.headers.get(DEV_TELEGRAM_ID_HEADER)!r}",
        flush=True,
    )
    dev_user = _resolve_dev_telegram_user(request)
    if dev_user is not None:
        print(
            f"[webapp_auth] soft fallback → telegram_id={dev_user.id}",
            flush=True,
        )
        return dev_user

    raise HTTPException(
        status_code=401,
        detail="Telegram init data is required",
    )


async def resolve_or_create_user(
    session: AsyncSession,
    tg_user: AuthenticatedTelegramUser,
) -> User:
    user = await get_user_by_telegram_id(session, tg_user.id)
    if user is None:
        user = await get_or_create_user(
            session,
            telegram_id=tg_user.id,
            username=tg_user.username,
            first_name=tg_user.first_name,
            last_name=tg_user.last_name,
        )
    elif tg_user.username or tg_user.first_name or tg_user.last_name:
        # Подмешиваем поля из initData, не затирая существующие None-ами.
        user = await get_or_create_user(
            session,
            telegram_id=tg_user.id,
            username=tg_user.username,
            first_name=tg_user.first_name,
            last_name=tg_user.last_name,
        )
    return user


@dataclass(frozen=True, slots=True)
class WebAppAuthDependencies:
    get_current_user: Callable[..., AsyncGenerator[User, None] | User]
    require_admin: Callable[..., AsyncGenerator[User, None] | User]
    require_student: Callable[..., AsyncGenerator[User, None] | User]
    get_optional_telegram_user: Callable[..., AsyncGenerator[AuthenticatedTelegramUser | None, None] | AuthenticatedTelegramUser | None]


def build_webapp_auth_dependencies(
    get_session: Callable[..., AsyncGenerator[AsyncSession, None]],
) -> WebAppAuthDependencies:
    async def get_current_user(
        tg_user: AuthenticatedTelegramUser = Depends(get_authenticated_telegram_user),
        session: AsyncSession = Depends(get_session),
    ) -> User:
        return await resolve_or_create_user(session, tg_user)

    async def require_admin(
        user: User = Depends(get_current_user),
    ) -> User:
        if user.role != UserRole.ADMIN:
            raise AccessDenied("Доступно только администраторам.")
        return user

    async def require_student(
        user: User = Depends(get_current_user),
    ) -> User:
        if user.role != UserRole.STUDENT:
            raise AccessDenied(
                "Режим «Пробник» с проверкой 2-й части доступен только ученикам.",
            )
        return user

    async def get_optional_telegram_user(
        request: Request,
    ) -> AuthenticatedTelegramUser | None:
        init_data = extract_init_data(request)
        if init_data:
            return validate_init_data(init_data)
        url_user = _resolve_url_telegram_user(request)
        if url_user is not None:
            return url_user
        return _resolve_dev_telegram_user(request)

    return WebAppAuthDependencies(
        get_current_user=get_current_user,
        require_admin=require_admin,
        require_student=require_student,
        get_optional_telegram_user=get_optional_telegram_user,
    )
