from aiogram import F, Router
from aiogram.types import Message, WebAppInfo
from aiogram.utils.keyboard import ReplyKeyboardBuilder

from keyboards.menu import BTN_ENROLL, BTN_ENROLL_LEGACY, build_web_app_url

router = Router()

ENROLL_INTRO_TEXT = (
    "📚 <b>Запись на обучение</b>\n\n"
    "Выберите направление и группу <b>А</b> или <b>Б</b> "
    "(у каждой своё расписание — 3 вебинара в неделю) "
    "или индивидуальный формат.\n\n"
    "После записи у вас откроются разделы "
    "<b>«📝 Мои ДЗ»</b> и <b>«🗓️ Расписание и Вебинары»</b>."
)


@router.message(F.text.in_({BTN_ENROLL, BTN_ENROLL_LEGACY}))
async def enrollment(message: Message) -> None:
    web_app_url = build_web_app_url(
        telegram_id=message.from_user.id,
        open="enroll",
    )

    if web_app_url:
        builder = ReplyKeyboardBuilder()
        builder.button(
            text="Открыть запись на обучение",
            web_app=WebAppInfo(url=web_app_url),
        )
        builder.adjust(1)
        await message.answer(
            ENROLL_INTRO_TEXT,
            parse_mode="HTML",
            reply_markup=builder.as_markup(resize_keyboard=True),
        )
        return

    await message.answer(ENROLL_INTRO_TEXT, parse_mode="HTML")
