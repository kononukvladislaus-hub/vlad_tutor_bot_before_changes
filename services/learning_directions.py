"""Направления обучения: математика и физика × группы А/Б + индивидуальный формат."""

from __future__ import annotations

from enum import Enum
from typing import Any


class LearningDirection(str, Enum):
    MATH = "math"
    PHYSICS = "physics"


class GroupSlot(str, Enum):
    A = "A"
    B = "B"
    INDIVIDUAL = "I"


DIRECTION_META: dict[str, dict[str, str]] = {
    LearningDirection.MATH.value: {
        "label": "Профильная математика",
        "short_label": "Математика",
        "icon": "sigma",
        "accent": "from-blue-600 to-indigo-600",
    },
    LearningDirection.PHYSICS.value: {
        "label": "Физика",
        "short_label": "Физика",
        "icon": "atom",
        "accent": "from-violet-600 to-fuchsia-600",
    },
}

# Ровно 3 вебинара в неделю для группового формата. weekday: пн=0 … вс=6
DEFAULT_WEEKLY_BY_SLOT: dict[str, list[dict[str, Any]]] = {
    GroupSlot.A.value: [
        {"weekday": 0, "time": "18:00", "duration_min": 90, "title": "Вебинар 1"},
        {"weekday": 2, "time": "18:00", "duration_min": 90, "title": "Вебинар 2"},
        {"weekday": 4, "time": "18:00", "duration_min": 90, "title": "Вебинар 3"},
    ],
    GroupSlot.B.value: [
        {"weekday": 1, "time": "18:00", "duration_min": 90, "title": "Вебинар 1"},
        {"weekday": 3, "time": "18:00", "duration_min": 90, "title": "Вебинар 2"},
        {"weekday": 5, "time": "12:00", "duration_min": 90, "title": "Вебинар 3"},
    ],
}

WEEKDAY_LABELS_RU = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")

GROUP_SLOTS = (GroupSlot.A, GroupSlot.B)
ALL_ENROLL_SLOTS = (GroupSlot.A, GroupSlot.B, GroupSlot.INDIVIDUAL)


def is_group_slot(slot: str | GroupSlot | None) -> bool:
    value = slot.value if isinstance(slot, GroupSlot) else str(slot or "")
    return value in {GroupSlot.A.value, GroupSlot.B.value}


def is_individual_slot(slot: str | GroupSlot | None) -> bool:
    value = slot.value if isinstance(slot, GroupSlot) else str(slot or "")
    return value == GroupSlot.INDIVIDUAL.value


def slot_label(slot: str | GroupSlot | None) -> str:
    value = slot.value if isinstance(slot, GroupSlot) else str(slot or "")
    if value == GroupSlot.A.value:
        return "Группа А"
    if value == GroupSlot.B.value:
        return "Группа Б"
    if value == GroupSlot.INDIVIDUAL.value:
        return "Индивидуальное обучение"
    return value or "—"


def direction_label(direction: str | LearningDirection) -> str:
    key = direction.value if isinstance(direction, LearningDirection) else str(direction)
    return DIRECTION_META.get(key, {}).get("label", key)


def short_direction_label(direction: str | LearningDirection) -> str:
    key = direction.value if isinstance(direction, LearningDirection) else str(direction)
    return DIRECTION_META.get(key, {}).get("short_label", key)


def group_display_name(direction: str | LearningDirection, slot: str | GroupSlot) -> str:
    d = direction.value if isinstance(direction, LearningDirection) else str(direction)
    s = slot.value if isinstance(slot, GroupSlot) else str(slot)
    if s == GroupSlot.INDIVIDUAL.value:
        return f"{short_direction_label(d)} · Индивидуально"
    if s == GroupSlot.A.value:
        return f"{short_direction_label(d)} · Группа А"
    if s == GroupSlot.B.value:
        return f"{short_direction_label(d)} · Группа Б"
    return f"{short_direction_label(d)} · Группа {s}"


def transfer_target_slots(current_slot: str | None) -> list[str]:
    """Доступные форматы при смене группы / формата."""
    if current_slot == GroupSlot.A.value:
        return [GroupSlot.B.value, GroupSlot.INDIVIDUAL.value]
    if current_slot == GroupSlot.B.value:
        return [GroupSlot.A.value, GroupSlot.INDIVIDUAL.value]
    if current_slot == GroupSlot.INDIVIDUAL.value:
        return [GroupSlot.A.value, GroupSlot.B.value]
    return [GroupSlot.A.value, GroupSlot.B.value, GroupSlot.INDIVIDUAL.value]


def normalize_weekly_schedule(slots: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if not slots or len(slots) != 3:
        raise ValueError("У группы должно быть ровно 3 вебинара в неделю")

    normalized: list[dict[str, Any]] = []
    for index, raw in enumerate(slots):
        weekday = int(raw.get("weekday", -1))
        if weekday < 0 or weekday > 6:
            raise ValueError(f"Некорректный день недели в слоте {index + 1}")
        time_raw = str(raw.get("time") or "").strip()
        if len(time_raw) != 5 or time_raw[2] != ":":
            raise ValueError(f"Время должно быть в формате HH:MM (слот {index + 1})")
        hour, minute = time_raw.split(":")
        if not (0 <= int(hour) <= 23 and 0 <= int(minute) <= 59):
            raise ValueError(f"Некорректное время в слоте {index + 1}")
        duration = int(raw.get("duration_min") or 90)
        if duration < 30 or duration > 240:
            raise ValueError(f"Длительность вебинара 30–240 минут (слот {index + 1})")
        title = str(raw.get("title") or f"Вебинар {index + 1}").strip()[:120]
        normalized.append(
            {
                "weekday": weekday,
                "time": f"{int(hour):02d}:{int(minute):02d}",
                "duration_min": duration,
                "title": title or f"Вебинар {index + 1}",
            }
        )
    return normalized


def format_weekly_schedule(slots: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    result = []
    for item in slots or []:
        weekday = int(item.get("weekday", 0))
        result.append(
            {
                **item,
                "weekday_label": WEEKDAY_LABELS_RU[weekday] if 0 <= weekday <= 6 else "?",
            }
        )
    return result


def all_directions_payload() -> list[dict[str, Any]]:
    return [
        {
            "id": direction.value,
            "label": meta["label"],
            "short_label": meta["short_label"],
            "icon": meta["icon"],
            "accent": meta["accent"],
        }
        for direction, meta in (
            (LearningDirection(key), value) for key, value in DIRECTION_META.items()
        )
    ]
