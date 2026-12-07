"""Проверка решений 2-й части администратором через Telegram."""

from aiogram import F, Router
from aiogram.types import CallbackQuery

from database import Database, UserRole, get_user_by_telegram_id
from services.sessions import score_part2_submission
from services.telegram_notify import admin_telegram_id

router = Router()


@router.callback_query(F.data.startswith("review:score:"))
async def review_score_callback(callback: CallbackQuery, db: Database) -> None:
    if callback.from_user.id != admin_telegram_id():
        await callback.answer("Нет доступа", show_alert=True)
        return

    parts = (callback.data or "").split(":")
    if len(parts) != 4:
        await callback.answer("Некорректные данные", show_alert=True)
        return

    try:
        submission_id = int(parts[2])
        primary_score = int(parts[3])
    except ValueError:
        await callback.answer("Некорректный балл", show_alert=True)
        return

    async for session in db.get_session():
        admin = await get_user_by_telegram_id(session, callback.from_user.id)
        if admin is None or admin.role != UserRole.ADMIN:
            await callback.answer("Нет доступа", show_alert=True)
            return

        try:
            result = await score_part2_submission(
                session,
                submission_id=submission_id,
                primary_score=primary_score,
            )
        except ValueError as exc:
            await callback.answer(str(exc), show_alert=True)
            return

    await callback.answer(f"Задание №{result['task_number']}: {primary_score} балл(ов)")

    status_note = ""
    if result["pending_count"] == 0 and result["test_score"] is not None:
        status_note = f"\n\n✅ Пробник полностью проверен.\nТестовый балл: {result['test_score']}/100"

    if callback.message:
        await callback.message.answer(
            f"✅ Задание №{result['task_number']}: выставлено <b>{primary_score}</b> перв. балл(ов)."
            f"{status_note}",
            parse_mode="HTML",
        )
