from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from database import Database, User, UserRole
from services.telegram_profile import sync_telegram_profile
from services.webapp_auth import build_webapp_auth_dependencies


class UserProfileOut(BaseModel):
    telegram_id: int
    role: str
    role_label: str | None = None
    username: str | None
    first_name: str | None
    last_name: str | None
    photo_url: str | None = None
    is_student: bool
    is_admin: bool
    can_mock_exam: bool
    can_access_admin: bool
    subscription_until: str | None = None
    subscription_until_display: str | None = None
    subscription_active: bool = False


def create_users_router(db: Database) -> APIRouter:
    router = APIRouter(prefix="/api/users", tags=["users"])

    async def get_session():
        async for session in db.get_session():
            yield session

    auth = build_webapp_auth_dependencies(get_session)

    @router.get("/me", response_model=UserProfileOut)
    async def get_current_user(
        user: User = Depends(auth.get_current_user),
        session: AsyncSession = Depends(get_session),
    ) -> UserProfileOut:
        from services.subscription import (
            effective_role,
            role_label,
            subscription_public_payload,
            sync_user_subscription_status,
        )

        user = await sync_user_subscription_status(session, user)
        photo_url = await sync_telegram_profile(session, user)
        await session.refresh(user)

        public = subscription_public_payload(user)
        role = effective_role(user)
        is_student = role == UserRole.STUDENT
        is_admin = user.role == UserRole.ADMIN
        return UserProfileOut(
            telegram_id=user.telegram_id,
            role=public["role"] if not is_admin else UserRole.ADMIN.value,
            role_label=role_label(UserRole.ADMIN if is_admin else role),
            username=user.username,
            first_name=user.first_name,
            last_name=user.last_name,
            photo_url=photo_url,
            is_student=is_student,
            is_admin=is_admin,
            can_mock_exam=is_student,
            can_access_admin=is_admin,
            subscription_until=public["subscription_until"],
            subscription_until_display=public["subscription_until_display"],
            subscription_active=public["subscription_active"] if not is_admin else True,
        )

    return router
