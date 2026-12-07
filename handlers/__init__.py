from aiogram import Router

from handlers.admin import router as admin_router
from handlers.enrollment import router as enrollment_router
from handlers.practice import router as practice_router
from handlers.review import router as review_router
from handlers.start import router as start_router
from handlers.subscription import router as subscription_router


def setup_routers() -> Router:
    root = Router()
    root.include_router(start_router)
    root.include_router(admin_router)
    root.include_router(subscription_router)
    root.include_router(enrollment_router)
    root.include_router(practice_router)
    root.include_router(review_router)
    return root
