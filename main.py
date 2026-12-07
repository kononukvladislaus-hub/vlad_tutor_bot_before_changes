import asyncio
import logging
import os
import sys

from aiogram import BaseMiddleware, Bot, Dispatcher
from aiogram.types import TelegramObject
from dotenv import load_dotenv

from database import Database
from handlers import setup_routers
from services.subscription_jobs import subscription_scheduler_loop

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)


class DbMiddleware(BaseMiddleware):
    def __init__(self, db: Database) -> None:
        self.db = db

    async def __call__(
        self,
        handler,
        event: TelegramObject,
        data: dict,
    ):
        data["db"] = self.db
        return await handler(event, data)


async def main() -> None:
    bot_token = os.getenv("BOT_TOKEN")
    database_url = os.getenv("DATABASE_URL")

    if not bot_token:
        raise ValueError("BOT_TOKEN is not set in environment")
    if not database_url:
        raise ValueError("DATABASE_URL is not set in environment")

    db = Database(database_url)
    await db.create_tables()

    bot = Bot(token=bot_token)
    dp = Dispatcher()
    dp.include_router(setup_routers())
    dp.update.middleware(DbMiddleware(db))

    scheduler_task = asyncio.create_task(
        subscription_scheduler_loop(db, bot),
        name="subscription-scheduler",
    )

    logger.info("Bot started")
    try:
        await dp.start_polling(bot)
    finally:
        scheduler_task.cancel()
        try:
            await scheduler_task
        except asyncio.CancelledError:
            pass
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
