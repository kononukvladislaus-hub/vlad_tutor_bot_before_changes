from datetime import datetime

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select

from database import Database, User, UserRole, get_user_by_telegram_id
from keyboards.menu import (
    BTN_ADMIN_PANEL,
    get_admin_panel_keyboard,
    get_role_keyboard,
)
from services.app_settings import (
    get_subscription_prices_text,
    set_subscription_prices_text,
)
from services.stats import get_drill_stats
from services.student_groups import resolve_enrollment_request
from services.subscription import (
    default_subscription_days,
    extend_subscription,
    format_subscription_until,
    revoke_student_status,
)

try:
    from services.stats import get_lifetime_solved_count as _get_lifetime_solved_count
except ImportError:  # старый services/stats.py на сервере без этой функции
    _get_lifetime_solved_count = None  # type: ignore[assignment]

router = Router()


class AdminPricesStates(StatesGroup):
    waiting_text = State()


async def _require_admin(message: Message, db: Database):
    async for session in db.get_session():
        user = await get_user_by_telegram_id(session, message.from_user.id)
        if user is None or user.role != UserRole.ADMIN:
            return None
        return user
    return None


def _format_user_line(user: User, solved: int) -> str:
    username = f"@{user.username}" if user.username else "—"
    name = " ".join(part for part in [user.first_name, user.last_name] if part).strip() or "—"
    return (
        f"<code>{user.telegram_id}</code> · {username} · {name} · "
        f"решено: <b>{solved}</b>"
    )


async def _solved_count_for_user(session, telegram_id: int) -> int:
    """Задания за всё время; fallback на drill, если stats.py на сервере устарел."""
    if _get_lifetime_solved_count is not None:
        return int(await _get_lifetime_solved_count(session, telegram_id))
    drill = await get_drill_stats(session, telegram_id)
    return int(drill.get("total_solved", 0))


async def _list_users_by_roles(
    db: Database,
    *,
    roles: set[UserRole],
    title: str,
) -> str:
    lines: list[str] = [f"<b>{title}</b>\n"]
    async for session in db.get_session():
        result = await session.execute(
            select(User).where(User.role.in_(list(roles))).order_by(User.telegram_id)
        )
        users = list(result.scalars().all())
        if not users:
            lines.append("Пока никого нет.")
            return "\n".join(lines)
        for user in users:
            solved = await _solved_count_for_user(session, user.telegram_id)
            lines.append(_format_user_line(user, solved))
    lines.append(f"\nВсего: <b>{len(users)}</b>")
    return "\n".join(lines)


@router.message(F.text == BTN_ADMIN_PANEL)
async def admin_panel(message: Message, db: Database, state: FSMContext) -> None:
    await state.clear()
    async for session in db.get_session():
        user = await get_user_by_telegram_id(session, message.from_user.id)

    if user is None or user.role != UserRole.ADMIN:
        await message.answer("Эта функция доступна только администраторам.")
        return

    await message.answer(
        "Панель администратора.\n\n"
        "<b>Команды:</b>\n\n"
        "• <code>/make_student &lt;telegram_id&gt; [дней]</code>\n"
        "  Назначить пользователя учеником и выдать/продлить подписку "
        f"(по умолчанию {default_subscription_days()} дн.).\n\n"
        "• <code>/make_user &lt;telegram_id&gt;</code>\n"
        "  Снять статус ученика → обычный пользователь "
        "(сбрасывает срок подписки).\n\n"
        "• <code>/extend_subscription &lt;telegram_id&gt; [дней]</code>\n"
        "  Продлить подписку ученику на N дней "
        f"(по умолчанию +{default_subscription_days()}).\n\n"
        "• <code>/set_subscription &lt;telegram_id&gt; YYYY-MM-DD</code>\n"
        "  Установить точную дату окончания подписки.\n\n"
        "• <code>/list_students</code>\n"
        "  Список учеников: telegram id, username, сколько заданий сделали за всё время.\n\n"
        "• <code>/list_users</code>\n"
        "  Список обычных пользователей в том же формате.\n\n"
        "• <code>/prices</code>\n"
        "  Показать текущий текст блока «Тарифы и абонементы».\n\n"
        "• <code>/set_prices</code>\n"
        "  Задать новый текст тарифов (следующим сообщением или в одной команде).\n\n"
        "• <code>/cancel</code>\n"
        "  Отменить ввод текста тарифов.\n\n"
        "Telegram ID ученика можно взять из его «👤 Мой профиль и статус».",
        parse_mode="HTML",
        reply_markup=get_admin_panel_keyboard(),
    )


@router.message(Command("list_students"))
async def list_students_cmd(message: Message, db: Database) -> None:
    if await _require_admin(message, db) is None:
        await message.answer("У вас нет прав для выполнения этой команды.")
        return
    text = await _list_users_by_roles(
        db,
        roles={UserRole.STUDENT},
        title="Ученики",
    )
    await _answer_long(message, text)


@router.message(Command("list_users"))
async def list_users_cmd(message: Message, db: Database) -> None:
    if await _require_admin(message, db) is None:
        await message.answer("У вас нет прав для выполнения этой команды.")
        return
    text = await _list_users_by_roles(
        db,
        roles={UserRole.USER},
        title="Пользователи",
    )
    await _answer_long(message, text)


async def _answer_long(message: Message, text: str) -> None:
    chunk_size = 3500
    if len(text) <= chunk_size:
        await message.answer(text, parse_mode="HTML")
        return
    lines = text.split("\n")
    buf: list[str] = []
    size = 0
    for line in lines:
        add = len(line) + 1
        if buf and size + add > chunk_size:
            await message.answer("\n".join(buf), parse_mode="HTML")
            buf = [line]
            size = add
        else:
            buf.append(line)
            size += add
    if buf:
        await message.answer("\n".join(buf), parse_mode="HTML")


@router.callback_query(F.data.startswith("enrollreq:"))
async def enrollment_request_callback(callback: CallbackQuery, db: Database) -> None:
    async for session in db.get_session():
        admin = await get_user_by_telegram_id(session, callback.from_user.id)
        if admin is None or admin.role != UserRole.ADMIN:
            await callback.answer("Нет прав", show_alert=True)
            return

        parts = (callback.data or "").split(":")
        if len(parts) != 3 or parts[0] != "enrollreq":
            await callback.answer("Некорректные данные", show_alert=True)
            return
        action, raw_id = parts[1], parts[2]
        try:
            request_id = int(raw_id)
        except ValueError:
            await callback.answer("Некорректный id", show_alert=True)
            return
        if action not in {"ok", "no"}:
            await callback.answer("Неизвестное действие", show_alert=True)
            return

        try:
            result = await resolve_enrollment_request(
                session,
                request_id=request_id,
                approve=(action == "ok"),
            )
        except ValueError as exc:
            await callback.answer(str(exc), show_alert=True)
            return

    status_text = "✅ Одобрено" if result.get("approved") else "❌ Отклонено"
    await callback.answer(status_text)
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await callback.message.answer(
        f"{status_text} · заявка <code>{request_id}</code>",
        parse_mode="HTML",
    )


@router.callback_query(F.data == "admin:make_student")
async def admin_make_student_hint(callback: CallbackQuery) -> None:
    await callback.answer()
    await callback.message.answer(
        "Назначить учеником:\n"
        "<code>/make_student &lt;telegram_id&gt; [дней]</code>\n\n"
        "Снять статус ученика:\n"
        "<code>/make_user &lt;telegram_id&gt;</code>\n\n"
        "Продлить подписку:\n"
        "<code>/extend_subscription &lt;telegram_id&gt; [дней]</code>\n\n"
        "Telegram ID — из «👤 Мой профиль и статус».",
        parse_mode="HTML",
    )


@router.callback_query(F.data == "admin:make_user")
async def admin_make_user_hint(callback: CallbackQuery) -> None:
    await callback.answer()
    await callback.message.answer(
        "Снять статус ученика (вернуть к обычному пользователю):\n"
        "<code>/make_user &lt;telegram_id&gt;</code>\n\n"
        "Telegram ID — из «👤 Мой профиль и статус» или /list_students.",
        parse_mode="HTML",
    )


@router.callback_query(F.data == "admin:set_prices")
async def admin_set_prices_callback(
    callback: CallbackQuery,
    db: Database,
    state: FSMContext,
) -> None:
    await callback.answer()
    async for session in db.get_session():
        admin = await get_user_by_telegram_id(session, callback.from_user.id)
        if admin is None or admin.role != UserRole.ADMIN:
            await callback.message.answer("Нет прав.")
            return

    await state.set_state(AdminPricesStates.waiting_text)
    await callback.message.answer(
        "Пришлите текст блока <b>Тарифы и абонементы</b> одним сообщением.\n"
        "Используйте HTML: <code>&lt;b&gt;</code>, <code>&lt;i&gt;</code>, <code>&lt;u&gt;</code>.\n"
        "Заголовок добавится сам, если его нет.\n"
        "Отмена: /cancel",
        parse_mode="HTML",
    )


@router.message(Command("prices"))
async def show_prices(message: Message, db: Database) -> None:
    if await _require_admin(message, db) is None:
        await message.answer("У вас нет прав для выполнения этой команды.")
        return

    async for session in db.get_session():
        text = await get_subscription_prices_text(session)

    await message.answer(
        "<b>Текущий текст «Тарифы и абонементы»:</b>",
        parse_mode="HTML",
    )
    await message.answer(
        text,
        parse_mode="HTML",
        disable_web_page_preview=True,
    )


@router.message(Command("set_prices"))
async def set_prices_cmd(
    message: Message,
    command: CommandObject,
    db: Database,
    state: FSMContext,
) -> None:
    if await _require_admin(message, db) is None:
        await message.answer("У вас нет прав для выполнения этой команды.")
        return

    inline = (command.args or "").strip()
    if inline:
        async for session in db.get_session():
            saved = await set_subscription_prices_text(session, inline)
        await state.clear()
        await message.answer(
            "Текст тарифов обновлён. Так его увидят пользователи:",
            parse_mode="HTML",
        )
        await message.answer(
            saved,
            parse_mode="HTML",
            disable_web_page_preview=True,
        )
        return

    await state.set_state(AdminPricesStates.waiting_text)
    await message.answer(
        "Пришлите текст блока <b>Тарифы и абонементы</b> одним сообщением.\n"
        "Используйте HTML: <code>&lt;b&gt;</code>, <code>&lt;i&gt;</code>, <code>&lt;u&gt;</code>.\n"
        "Можно несколько строк.\n"
        "Отмена: /cancel",
        parse_mode="HTML",
    )


@router.message(Command("cancel"))
async def cancel_admin_input(message: Message, state: FSMContext) -> None:
    current = await state.get_state()
    if current is None:
        await message.answer("Нечего отменять.")
        return
    await state.clear()
    await message.answer("Ввод отменён.")


@router.message(StateFilter(AdminPricesStates.waiting_text), F.text)
async def save_prices_text(message: Message, db: Database, state: FSMContext) -> None:
    if await _require_admin(message, db) is None:
        await state.clear()
        await message.answer("У вас нет прав для выполнения этой команды.")
        return

    raw = (message.text or "").strip()
    if not raw or raw.startswith("/"):
        await message.answer(
            "Нужен обычный текст (не команда). Отмена: /cancel"
        )
        return

    async for session in db.get_session():
        saved = await set_subscription_prices_text(session, raw)

    await state.clear()
    await message.answer(
        "Готово. Так текст появится по кнопке «💳 Тарифы и абонементы»:",
        parse_mode="HTML",
    )
    await message.answer(
        saved,
        parse_mode="HTML",
        disable_web_page_preview=True,
    )


def _parse_id_and_optional_days(args: str | None) -> tuple[int, int | None]:
    if not args:
        raise ValueError("empty")
    parts = args.strip().split()
    telegram_id = int(parts[0])
    days = int(parts[1]) if len(parts) > 1 else None
    return telegram_id, days


@router.message(Command("make_student"))
async def make_student(
    message: Message,
    command: CommandObject,
    db: Database,
) -> None:
    async for session in db.get_session():
        admin = await get_user_by_telegram_id(session, message.from_user.id)

        if admin is None or admin.role != UserRole.ADMIN:
            await message.answer("У вас нет прав для выполнения этой команды.")
            return

        try:
            target_telegram_id, days = _parse_id_and_optional_days(command.args)
        except (ValueError, TypeError, IndexError):
            await message.answer(
                "Укажите Telegram ID пользователя:\n"
                "/make_student &lt;telegram_id&gt; [дней]",
                parse_mode="HTML",
            )
            return

        target_user = await get_user_by_telegram_id(session, target_telegram_id)
        if target_user is None:
            await message.answer(
                f"Пользователь с telegram_id={target_telegram_id} не найден.\n"
                "Пользователь должен хотя бы раз написать боту /start."
            )
            return

        target_user = await extend_subscription(
            session,
            telegram_id=target_telegram_id,
            days=days if days is not None else default_subscription_days(),
        )

    await message.answer(
        f"Готово! Пользователь {target_telegram_id} — ученик.\n"
        f"Имя: {target_user.first_name or '—'} "
        f"(@{target_user.username or 'без username'})\n"
        f"Подписка до: {format_subscription_until(target_user.subscription_until)}"
    )


@router.message(Command("make_user"))
async def make_user_cmd(
    message: Message,
    command: CommandObject,
    db: Database,
) -> None:
    if await _require_admin(message, db) is None:
        await message.answer("У вас нет прав для выполнения этой команды.")
        return

    raw = (command.args or "").strip()
    try:
        target_telegram_id = int(raw.split()[0])
    except (ValueError, IndexError):
        await message.answer(
            "Укажите Telegram ID ученика:\n"
            "<code>/make_user &lt;telegram_id&gt;</code>",
            parse_mode="HTML",
        )
        return

    async for session in db.get_session():
        try:
            target_user = await revoke_student_status(
                session,
                telegram_id=target_telegram_id,
            )
        except ValueError as exc:
            await message.answer(str(exc))
            return

    if target_user is None:
        await message.answer(
            f"Пользователь с telegram_id={target_telegram_id} не найден."
        )
        return

    await message.answer(
        "Статус снят.\n"
        f"Имя: {target_user.first_name or '—'} "
        f"(@{target_user.username or 'без username'})\n"
        f"ID: <code>{target_user.telegram_id}</code>\n"
        "Роль: <b>Пользователь</b>\n"
        "Подписка сброшена.\n"
        "Удалён из всех групп и индивидуальных форматов.",
        parse_mode="HTML",
    )
    try:
        await message.bot.send_message(
            chat_id=target_user.telegram_id,
            text=(
                "Ваш статус обучения изменён на обычного пользователя.\n"
                "Разделы «Мои ДЗ» и «Расписание» скрыты до новой записи."
            ),
            reply_markup=get_role_keyboard(UserRole.USER, target_user.telegram_id),
        )
    except Exception:
        pass


@router.message(Command("extend_subscription"))
async def extend_subscription_cmd(
    message: Message,
    command: CommandObject,
    db: Database,
) -> None:
    async for session in db.get_session():
        admin = await get_user_by_telegram_id(session, message.from_user.id)
        if admin is None or admin.role != UserRole.ADMIN:
            await message.answer("У вас нет прав для выполнения этой команды.")
            return

        try:
            target_telegram_id, days = _parse_id_and_optional_days(command.args)
        except (ValueError, TypeError, IndexError):
            await message.answer(
                "Формат:\n"
                "<code>/extend_subscription &lt;telegram_id&gt; [дней]</code>\n"
                f"Без дней — +{default_subscription_days()}.",
                parse_mode="HTML",
            )
            return

        try:
            target_user = await extend_subscription(
                session,
                telegram_id=target_telegram_id,
                days=days if days is not None else default_subscription_days(),
            )
        except ValueError as exc:
            await message.answer(str(exc))
            return

    if target_user is None:
        await message.answer(
            f"Пользователь с telegram_id={target_telegram_id} не найден."
        )
        return

    await message.answer(
        f"Подписка продлена.\n"
        f"Ученик: {target_user.first_name or '—'} "
        f"(id <code>{target_user.telegram_id}</code>)\n"
        f"Статус: Ученик\n"
        f"Действует до: <b>{format_subscription_until(target_user.subscription_until)}</b>",
        parse_mode="HTML",
    )


@router.message(Command("set_subscription"))
async def set_subscription_cmd(
    message: Message,
    command: CommandObject,
    db: Database,
) -> None:
    async for session in db.get_session():
        admin = await get_user_by_telegram_id(session, message.from_user.id)
        if admin is None or admin.role != UserRole.ADMIN:
            await message.answer("У вас нет прав для выполнения этой команды.")
            return

        parts = (command.args or "").strip().split()
        if len(parts) != 2:
            await message.answer(
                "Формат:\n"
                "<code>/set_subscription &lt;telegram_id&gt; YYYY-MM-DD</code>",
                parse_mode="HTML",
            )
            return

        try:
            target_telegram_id = int(parts[0])
            until_date = datetime.strptime(parts[1], "%Y-%m-%d").date()
        except ValueError:
            await message.answer("Проверьте telegram_id и дату YYYY-MM-DD.")
            return

        try:
            target_user = await extend_subscription(
                session,
                telegram_id=target_telegram_id,
                until=until_date,
            )
        except ValueError as exc:
            await message.answer(str(exc))
            return

    if target_user is None:
        await message.answer(
            f"Пользователь с telegram_id={target_telegram_id} не найден."
        )
        return

    await message.answer(
        f"Подписка установлена до "
        f"<b>{format_subscription_until(target_user.subscription_until)}</b>.\n"
        f"Ученик id <code>{target_user.telegram_id}</code>, статус: Ученик.",
        parse_mode="HTML",
    )
