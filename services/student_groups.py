"""Группы учеников и запись на направления (А/Б / индивидуальное)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from database import (
    EnrollmentRequest,
    EnrollmentRequestStatus,
    GroupMember,
    StudentGroup,
    User,
    UserRole,
    get_or_create_user,
    get_user_by_telegram_id,
)
from services.learning_directions import (
    ALL_ENROLL_SLOTS,
    DEFAULT_WEEKLY_BY_SLOT,
    DIRECTION_META,
    GroupSlot,
    LearningDirection,
    direction_label,
    format_weekly_schedule,
    group_display_name,
    is_group_slot,
    is_individual_slot,
    normalize_weekly_schedule,
    short_direction_label,
    slot_label,
    transfer_target_slots,
)
from services.subscription import (
    format_subscription_until,
    is_subscription_active,
)
from services.telegram_notify import notify_admin_enrollment, notify_user_text


def _student_label(user: User | None) -> str:
    if user is None:
        return "Неизвестный ученик"
    name = " ".join(part for part in [user.first_name, user.last_name] if part).strip()
    if name:
        return name
    if user.username:
        return f"@{user.username}"
    return str(user.telegram_id)


def _member_subscription_fields(student: User | None) -> dict[str, Any]:
    if student is None:
        return {
            "role": None,
            "subscription_until": None,
            "subscription_until_display": None,
            "subscription_active": None,
        }
    until = student.subscription_until
    return {
        "role": student.role.value,
        "subscription_until": until.isoformat() if until else None,
        "subscription_until_display": format_subscription_until(until) if until else None,
        "subscription_active": is_subscription_active(student)
        or (student.role == UserRole.STUDENT and until is None),
    }


def serialize_group(group: StudentGroup) -> dict[str, Any]:
    members = group.members or []
    weekly = format_weekly_schedule(group.weekly_schedule)
    return {
        "group_id": group.id,
        "name": group.name,
        "description": group.description,
        "direction": group.direction,
        "direction_label": direction_label(group.direction) if group.direction else None,
        "slot": group.slot,
        "slot_label": slot_label(group.slot) if group.slot else None,
        "is_individual": is_individual_slot(group.slot),
        "weekly_schedule": weekly,
        "member_count": len(members),
        "members": [
            {
                "member_id": member.id,
                "student_id": member.student_id,
                "student_telegram_id": member.student.telegram_id if member.student else None,
                "student_display_name": _student_label(member.student),
                "joined_at": member.joined_at.isoformat() if member.joined_at else None,
                **_member_subscription_fields(member.student),
            }
            for member in members
        ],
        "created_at": group.created_at.isoformat() if group.created_at else None,
    }


def _membership_payload(member: GroupMember) -> dict[str, Any]:
    group = member.group
    targets = transfer_target_slots(group.slot) if group and group.direction and group.slot else []
    return {
        "membership_id": member.id,
        "group_id": group.id if group else None,
        "name": group.name if group else None,
        "direction": group.direction if group else None,
        "direction_label": direction_label(group.direction) if group and group.direction else None,
        "slot": group.slot if group else None,
        "slot_label": slot_label(group.slot) if group and group.slot else None,
        "is_individual": is_individual_slot(group.slot) if group else False,
        "weekly_schedule": format_weekly_schedule(group.weekly_schedule) if group else [],
        "joined_at": member.joined_at.isoformat() if member.joined_at else None,
        "can_transfer": bool(group and group.direction and group.slot and targets),
        "transfer_targets": [
            {"slot": item, "slot_label": slot_label(item)} for item in targets
        ],
        "transfer_target_slot": next(
            (item for item in targets if is_group_slot(item)),
            targets[0] if targets else None,
        ),
    }


async def create_student_group(
    session: AsyncSession,
    *,
    name: str,
    description: str | None = None,
    direction: str | None = None,
    slot: str | None = None,
    weekly_schedule: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    name_clean = name.strip()
    if not name_clean:
        raise ValueError("Group name is required")

    weekly = None
    if weekly_schedule is not None:
        weekly = normalize_weekly_schedule(weekly_schedule)
    elif is_individual_slot(slot):
        weekly = []
    elif slot in {GroupSlot.A.value, GroupSlot.B.value}:
        weekly = list(DEFAULT_WEEKLY_BY_SLOT[slot])

    group = StudentGroup(
        name=name_clean,
        description=(description or "").strip() or None,
        direction=direction,
        slot=slot,
        weekly_schedule=weekly,
    )
    session.add(group)
    await session.commit()
    loaded = await get_student_group(session, group.id)
    if loaded is None:
        raise ValueError("Group not found")
    return serialize_group(loaded)


async def list_student_groups(session: AsyncSession) -> list[dict[str, Any]]:
    result = await session.execute(
        select(StudentGroup)
        .options(
            selectinload(StudentGroup.members).selectinload(GroupMember.student),
        )
        .order_by(
            StudentGroup.direction.is_(None),
            StudentGroup.direction,
            StudentGroup.slot,
            StudentGroup.name,
            StudentGroup.id,
        )
    )
    return [serialize_group(item) for item in result.scalars().unique().all()]


async def get_student_group(session: AsyncSession, group_id: int) -> StudentGroup | None:
    result = await session.execute(
        select(StudentGroup)
        .options(
            selectinload(StudentGroup.members).selectinload(GroupMember.student),
        )
        .where(StudentGroup.id == group_id)
    )
    return result.scalar_one_or_none()


async def get_direction_group(
    session: AsyncSession,
    *,
    direction: str,
    slot: str,
) -> StudentGroup | None:
    result = await session.execute(
        select(StudentGroup)
        .options(
            selectinload(StudentGroup.members).selectinload(GroupMember.student),
        )
        .where(
            StudentGroup.direction == direction,
            StudentGroup.slot == slot,
        )
    )
    return result.scalar_one_or_none()


async def ensure_direction_groups(session: AsyncSession) -> list[dict[str, Any]]:
    """Создаёт 2 направления × (Группа А/Б + индивидуальный формат)."""
    created_or_updated: list[dict[str, Any]] = []
    for direction in LearningDirection:
        for slot in ALL_ENROLL_SLOTS:
            existing = await get_direction_group(
                session,
                direction=direction.value,
                slot=slot.value,
            )
            if is_individual_slot(slot):
                weekly: list[dict[str, Any]] = []
                description = (
                    f"Индивидуальное обучение по направлению «{direction_label(direction)}»."
                )
            else:
                weekly = list(DEFAULT_WEEKLY_BY_SLOT[slot.value])
                description = (
                    f"Запись на направление «{direction_label(direction)}», {slot_label(slot)}. "
                    f"3 вебинара в неделю."
                )
            name = group_display_name(direction, slot)
            if existing is None:
                group = StudentGroup(
                    name=name,
                    description=description,
                    direction=direction.value,
                    slot=slot.value,
                    weekly_schedule=weekly,
                )
                session.add(group)
                await session.flush()
                loaded = await get_student_group(session, group.id)
                if loaded:
                    created_or_updated.append(serialize_group(loaded))
            else:
                changed = False
                if existing.name != name:
                    existing.name = name
                    changed = True
                if existing.description != description:
                    existing.description = description
                    changed = True
                if is_individual_slot(slot):
                    if existing.weekly_schedule:
                        existing.weekly_schedule = []
                        changed = True
                elif not existing.weekly_schedule or len(existing.weekly_schedule) != 3:
                    existing.weekly_schedule = weekly
                    changed = True
                if changed:
                    await session.flush()
                created_or_updated.append(serialize_group(existing))

    await session.commit()
    return created_or_updated


async def update_group_weekly_schedule(
    session: AsyncSession,
    group_id: int,
    weekly_schedule: list[dict[str, Any]],
) -> dict[str, Any]:
    group = await get_student_group(session, group_id)
    if group is None:
        raise ValueError("Group not found")
    if is_individual_slot(group.slot):
        raise ValueError("У индивидуального формата нет недельного расписания вебинаров")
    group.weekly_schedule = normalize_weekly_schedule(weekly_schedule)
    await session.commit()
    loaded = await get_student_group(session, group_id)
    if loaded is None:
        raise ValueError("Group not found")
    return serialize_group(loaded)


async def delete_student_group(session: AsyncSession, group_id: int) -> dict[str, Any] | None:
    group = await get_student_group(session, group_id)
    if group is None:
        return None
    if group.direction and group.slot:
        raise ValueError("Системную группу направления нельзя удалить")
    payload = serialize_group(group)
    await session.delete(group)
    await session.commit()
    return payload


async def _ensure_student_user(session: AsyncSession, telegram_id: int) -> User:
    from services.subscription import default_subscription_days, extend_subscription

    user = await get_user_by_telegram_id(session, telegram_id)
    if user is None:
        user = await get_or_create_user(session, telegram_id=telegram_id)
    if user.role == UserRole.ADMIN:
        return user
    # Новым ученикам без срока — сразу выдаём подписку по умолчанию.
    if user.role != UserRole.STUDENT or user.subscription_until is None:
        user = await extend_subscription(
            session,
            telegram_id=telegram_id,
            days=default_subscription_days(),
        )
        assert user is not None
    return user


async def add_group_member(
    session: AsyncSession,
    *,
    group_id: int,
    student_telegram_id: int,
) -> dict[str, Any]:
    group = await get_student_group(session, group_id)
    if group is None:
        raise ValueError("Group not found")

    student = await _ensure_student_user(session, student_telegram_id)

    # В одном направлении — только один формат (А / Б / индивидуальное).
    if group.direction:
        sibling_ids = (
            await session.execute(
                select(StudentGroup.id).where(StudentGroup.direction == group.direction)
            )
        ).scalars().all()
        if sibling_ids:
            conflict = await session.execute(
                select(GroupMember).where(
                    GroupMember.student_id == student.id,
                    GroupMember.group_id.in_(list(sibling_ids)),
                )
            )
            if conflict.scalar_one_or_none() is not None:
                raise ValueError(
                    "Ученик уже записан на это направление. Сначала смените группу или формат."
                )

    existing = await session.execute(
        select(GroupMember).where(
            GroupMember.group_id == group_id,
            GroupMember.student_id == student.id,
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise ValueError("Student is already in this group")

    member = GroupMember(group_id=group_id, student_id=student.id)
    session.add(member)
    await session.commit()

    group = await get_student_group(session, group_id)
    if group is None:
        raise ValueError("Group not found")
    return serialize_group(group)


async def remove_group_member(
    session: AsyncSession,
    *,
    group_id: int,
    student_telegram_id: int,
) -> dict[str, Any]:
    group = await get_student_group(session, group_id)
    if group is None:
        raise ValueError("Group not found")

    student = await get_user_by_telegram_id(session, student_telegram_id)
    if student is None:
        raise ValueError("Student not found")

    await session.execute(
        delete(GroupMember).where(
            GroupMember.group_id == group_id,
            GroupMember.student_id == student.id,
        )
    )
    await session.commit()

    group = await get_student_group(session, group_id)
    if group is None:
        raise ValueError("Group not found")
    return serialize_group(group)


async def clear_user_learning_memberships(
    session: AsyncSession,
    *,
    user_id: int,
    commit: bool = False,
) -> dict[str, int]:
    """Убирает ученика из всех групп/индивидуальных форматов и отклоняет pending-заявки."""
    members_result = await session.execute(
        delete(GroupMember).where(GroupMember.student_id == user_id)
    )
    pending = (
        await session.execute(
            select(EnrollmentRequest).where(
                EnrollmentRequest.user_id == user_id,
                EnrollmentRequest.status == EnrollmentRequestStatus.PENDING,
            )
        )
    ).scalars().all()
    now = datetime.now(timezone.utc)
    for request in pending:
        request.status = EnrollmentRequestStatus.REJECTED
        request.resolved_at = now

    if commit:
        await session.commit()
    else:
        await session.flush()

    return {
        "removed_memberships": int(members_result.rowcount or 0),
        "rejected_requests": len(pending),
    }


async def get_group_member_telegram_ids(
    session: AsyncSession,
    group_id: int,
) -> list[int]:
    group = await get_student_group(session, group_id)
    if group is None:
        raise ValueError("Group not found")
    if not group.members:
        raise ValueError("Group has no members")

    telegram_ids: list[int] = []
    for member in group.members:
        if member.student and member.student.telegram_id:
            telegram_ids.append(member.student.telegram_id)
    if not telegram_ids:
        raise ValueError("Group has no members with Telegram ID")
    return telegram_ids


async def list_student_memberships(
    session: AsyncSession,
    telegram_id: int,
) -> list[dict[str, Any]]:
    user = await get_user_by_telegram_id(session, telegram_id)
    if user is None:
        return []

    result = await session.execute(
        select(GroupMember)
        .options(selectinload(GroupMember.group))
        .where(GroupMember.student_id == user.id)
    )
    memberships = []
    for member in result.scalars().all():
        if member.group is None:
            continue
        memberships.append(_membership_payload(member))
    return memberships


async def list_directions_for_student(
    session: AsyncSession,
    telegram_id: int,
) -> list[dict[str, Any]]:
    await ensure_direction_groups(session)
    memberships = await list_student_memberships(session, telegram_id)
    by_direction = {
        item["direction"]: item
        for item in memberships
        if item.get("direction")
    }

    payload = []
    for direction in LearningDirection:
        meta = DIRECTION_META[direction.value]
        group_a = await get_direction_group(session, direction=direction.value, slot=GroupSlot.A.value)
        group_b = await get_direction_group(session, direction=direction.value, slot=GroupSlot.B.value)
        group_individual = await get_direction_group(
            session,
            direction=direction.value,
            slot=GroupSlot.INDIVIDUAL.value,
        )
        current = by_direction.get(direction.value)
        payload.append(
            {
                "id": direction.value,
                "label": meta["label"],
                "short_label": meta["short_label"],
                "icon": meta["icon"],
                "accent": meta["accent"],
                "group_a": serialize_group(group_a) if group_a else None,
                "group_b": serialize_group(group_b) if group_b else None,
                "group_individual": serialize_group(group_individual) if group_individual else None,
                "my_membership": current,
                "is_enrolled": current is not None,
            }
        )
    return payload


async def enroll_student(
    session: AsyncSession,
    *,
    telegram_id: int,
    direction: str,
    slot: str = GroupSlot.A.value,
) -> dict[str, Any]:
    await ensure_direction_groups(session)
    try:
        LearningDirection(direction)
    except ValueError as exc:
        raise ValueError("Unknown direction") from exc
    slot = str(slot).upper()
    if slot not in {item.value for item in ALL_ENROLL_SLOTS}:
        raise ValueError("slot must be A, B or I (individual)")

    group = await get_direction_group(session, direction=direction, slot=slot)
    if group is None:
        raise ValueError("Group not found")

    memberships = await list_student_memberships(session, telegram_id)
    if any(item.get("direction") == direction for item in memberships):
        raise ValueError("Вы уже записаны на это направление")

    user = await get_user_by_telegram_id(session, telegram_id)
    if user is None:
        user = await get_or_create_user(session, telegram_id=telegram_id)

    # Индивидуальный формат — только после одобрения админом.
    if is_individual_slot(slot):
        existing_pending = await session.execute(
            select(EnrollmentRequest).where(
                EnrollmentRequest.user_id == user.id,
                EnrollmentRequest.direction == direction,
                EnrollmentRequest.status == EnrollmentRequestStatus.PENDING,
            )
        )
        pending_request = existing_pending.scalar_one_or_none()
        if pending_request is not None:
            await notify_admin_enrollment(
                user=user,
                action=pending_request.action or "enroll",
                direction=direction,
                slot=pending_request.target_slot or slot,
                from_slot=pending_request.from_slot,
                request_id=pending_request.id,
                needs_approval=True,
            )
            return {
                "ok": True,
                "pending": True,
                "request_id": pending_request.id,
                "direction": direction,
                "direction_label": direction_label(direction),
                "slot": pending_request.target_slot or slot,
                "slot_label": slot_label(pending_request.target_slot or slot),
                "is_individual": True,
                "message": (
                    f"Заявка на индивидуальное обучение («{short_direction_label(direction)}») "
                    "уже ожидает решения. Мы повторно уведомили администратора."
                ),
            }

        request = EnrollmentRequest(
            user_id=user.id,
            action="enroll",
            direction=direction,
            target_slot=slot,
            from_slot=None,
            status=EnrollmentRequestStatus.PENDING,
        )
        session.add(request)
        await session.commit()
        await session.refresh(request)

        notified = await notify_admin_enrollment(
            user=user,
            action="enroll",
            direction=direction,
            slot=slot,
            from_slot=None,
            request_id=request.id,
            needs_approval=True,
        )
        if not notified:
            raise RuntimeError(
                "Заявка сохранена, но не удалось уведомить администратора. "
                "Попробуйте ещё раз или напишите админу напрямую."
            )
        return {
            "ok": True,
            "pending": True,
            "request_id": request.id,
            "direction": direction,
            "direction_label": direction_label(direction),
            "slot": slot,
            "slot_label": slot_label(slot),
            "is_individual": True,
            "message": (
                f"Заявка на индивидуальное обучение («{short_direction_label(direction)}») "
                "отправлена администратору. После одобрения вы будете записаны."
            ),
        }

    await add_group_member(
        session,
        group_id=group.id,
        student_telegram_id=telegram_id,
    )
    refreshed = await list_student_memberships(session, telegram_id)
    current = next((item for item in refreshed if item.get("direction") == direction), None)

    user = await get_user_by_telegram_id(session, telegram_id)
    await notify_admin_enrollment(
        user=user,
        action="enroll",
        direction=direction,
        slot=slot,
        from_slot=None,
        needs_approval=False,
    )

    return {
        "ok": True,
        "pending": False,
        "direction": direction,
        "direction_label": direction_label(direction),
        "slot": slot,
        "slot_label": slot_label(slot),
        "is_individual": is_individual_slot(slot),
        "group_id": group.id,
        "group_name": group.name,
        "membership": current,
        "message": (
            f"Вы записаны: {short_direction_label(direction)}, {slot_label(slot)}. "
            "Открылись разделы «Мои ДЗ» и «Расписание и Вебинары»."
        ),
    }


async def transfer_student_group(
    session: AsyncSession,
    *,
    telegram_id: int,
    direction: str,
    target_slot: str,
) -> dict[str, Any]:
    await ensure_direction_groups(session)
    target_slot = str(target_slot).upper()
    if target_slot not in {item.value for item in ALL_ENROLL_SLOTS}:
        raise ValueError("target_slot must be A, B or I (individual)")

    memberships = await list_student_memberships(session, telegram_id)
    current = next((item for item in memberships if item.get("direction") == direction), None)
    if current is None:
        raise ValueError("Вы не записаны на это направление")
    if current.get("slot") == target_slot:
        raise ValueError(f"Вы уже в формате «{slot_label(target_slot)}»")

    target = await get_direction_group(session, direction=direction, slot=target_slot)
    if target is None:
        raise ValueError("Целевая группа не найдена")

    user = await get_user_by_telegram_id(session, telegram_id)
    if user is None:
        raise ValueError("Пользователь не найден")

    existing_pending = await session.execute(
        select(EnrollmentRequest).where(
            EnrollmentRequest.user_id == user.id,
            EnrollmentRequest.direction == direction,
            EnrollmentRequest.status == EnrollmentRequestStatus.PENDING,
        )
    )
    pending_request = existing_pending.scalar_one_or_none()
    if pending_request is not None:
        await notify_admin_enrollment(
            user=user,
            action=pending_request.action or "transfer",
            direction=direction,
            slot=pending_request.target_slot or target_slot,
            from_slot=pending_request.from_slot or current.get("slot"),
            request_id=pending_request.id,
            needs_approval=True,
        )
        from_slot = pending_request.from_slot or current.get("slot")
        to_slot = pending_request.target_slot or target_slot
        return {
            "ok": True,
            "pending": True,
            "request_id": pending_request.id,
            "direction": direction,
            "direction_label": direction_label(direction),
            "from_slot": from_slot,
            "from_slot_label": slot_label(from_slot),
            "to_slot": to_slot,
            "slot_label": slot_label(to_slot),
            "is_individual": is_individual_slot(to_slot),
            "message": (
                f"Заявка на смену формата ({slot_label(from_slot)} → {slot_label(to_slot)}) "
                "уже ожидает решения. Мы повторно уведомили администратора."
            ),
        }

    from_slot = current.get("slot")
    request = EnrollmentRequest(
        user_id=user.id,
        action="transfer",
        direction=direction,
        target_slot=target_slot,
        from_slot=from_slot,
        status=EnrollmentRequestStatus.PENDING,
    )
    session.add(request)
    await session.commit()
    await session.refresh(request)

    notified = await notify_admin_enrollment(
        user=user,
        action="transfer",
        direction=direction,
        slot=target_slot,
        from_slot=from_slot,
        request_id=request.id,
        needs_approval=True,
    )
    if not notified:
        raise RuntimeError(
            "Заявка сохранена, но не удалось уведомить администратора. "
            "Попробуйте ещё раз или напишите админу напрямую."
        )

    return {
        "ok": True,
        "pending": True,
        "request_id": request.id,
        "direction": direction,
        "direction_label": direction_label(direction),
        "from_slot": from_slot,
        "from_slot_label": slot_label(from_slot),
        "to_slot": target_slot,
        "slot_label": slot_label(target_slot),
        "is_individual": is_individual_slot(target_slot),
        "message": (
            f"Заявка на смену формата ({slot_label(from_slot)} → {slot_label(target_slot)}) "
            "отправлена администратору. Переход выполнится после одобрения."
        ),
    }


async def resolve_enrollment_request(
    session: AsyncSession,
    *,
    request_id: int,
    approve: bool,
) -> dict[str, Any]:
    request = await session.get(EnrollmentRequest, request_id)
    if request is None:
        raise ValueError("Заявка не найдена")
    if request.status != EnrollmentRequestStatus.PENDING:
        raise ValueError("Заявка уже обработана")

    user = await session.get(User, request.user_id)
    if user is None:
        raise ValueError("Пользователь заявки не найден")

    action = request.action
    direction = request.direction
    target_slot = request.target_slot
    from_slot = request.from_slot
    telegram_id = user.telegram_id

    if not approve:
        request.status = EnrollmentRequestStatus.REJECTED
        request.resolved_at = datetime.now(timezone.utc)
        await session.commit()
        await notify_user_text(
            telegram_id,
            (
                f"❌ Заявка на обучение («{short_direction_label(direction)}») "
                "отклонена администратором."
            ),
        )
        return {
            "ok": True,
            "approved": False,
            "request_id": request_id,
            "message": "Заявка отклонена",
        }

    target = await get_direction_group(session, direction=direction, slot=target_slot)
    if target is None:
        raise ValueError("Целевая группа не найдена")

    if action == "transfer" and from_slot:
        current_group = await get_direction_group(
            session,
            direction=direction,
            slot=from_slot,
        )
        if current_group is not None:
            try:
                await remove_group_member(
                    session,
                    group_id=current_group.id,
                    student_telegram_id=telegram_id,
                )
            except ValueError:
                # уже не в группе — продолжаем
                pass

    try:
        await add_group_member(
            session,
            group_id=target.id,
            student_telegram_id=telegram_id,
        )
    except ValueError as exc:
        # если уже в целевой группе — считаем успехом
        if "already in this group" not in str(exc).lower():
            raise

    request = await session.get(EnrollmentRequest, request_id)
    if request is None:
        raise ValueError("Заявка не найдена")
    request.status = EnrollmentRequestStatus.APPROVED
    request.resolved_at = datetime.now(timezone.utc)
    await session.commit()

    await notify_user_text(
        telegram_id,
        (
            f"✅ Заявка одобрена: {short_direction_label(direction)}, "
            f"{slot_label(target_slot)}.\n"
            "Открылись разделы «Мои ДЗ» и «Расписание и Вебинары»."
        ),
    )
    return {
        "ok": True,
        "approved": True,
        "request_id": request_id,
        "direction": direction,
        "slot": target_slot,
        "message": "Заявка одобрена",
    }
