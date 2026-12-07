"""Официальная разбаловка и перевод первичных баллов в тестовые."""

from __future__ import annotations

from database import TaskSubject

# ЕГЭ профильная математика: первичный максимум 32 (шкала Рособрнадзора 2025–2026).
MATH_PRIMARY_TO_TEST: dict[int, int] = {
    1: 6,
    2: 11,
    3: 17,
    4: 22,
    5: 27,
    6: 34,
    7: 40,
    8: 46,
    9: 52,
    10: 58,
    11: 64,
    12: 70,
    13: 72,
    14: 74,
    15: 76,
    16: 78,
    17: 80,
    18: 82,
    19: 84,
    20: 86,
    21: 88,
    22: 90,
    23: 92,
    24: 94,
    25: 95,
    26: 96,
    27: 97,
    28: 98,
    29: 99,
    30: 100,
    31: 100,
    32: 100,
}

# ЕГЭ физика: первичный максимум 45 (шкала Рособрнадзора 2025–2026).
PHYSICS_PRIMARY_TO_TEST: dict[int, int] = {
    1: 5,
    2: 9,
    3: 14,
    4: 18,
    5: 23,
    6: 27,
    7: 32,
    8: 36,
    9: 39,
    10: 41,
    11: 43,
    12: 44,
    13: 46,
    14: 48,
    15: 49,
    16: 51,
    17: 53,
    18: 54,
    19: 56,
    20: 58,
    21: 59,
    22: 61,
    23: 62,
    24: 64,
    25: 65,
    26: 67,
    27: 68,
    28: 70,
    29: 71,
    30: 73,
    31: 74,
    32: 76,
    33: 77,
    34: 79,
    35: 80,
    36: 82,
    37: 84,
    38: 86,
    39: 88,
    40: 90,
    41: 92,
    42: 94,
    43: 96,
    44: 98,
    45: 100,
}

MATH_TASK_PRIMARY_POINTS: dict[int, int] = {
    **{task_number: 1 for task_number in range(1, 13)},
    13: 2,
    14: 3,
    15: 2,
    16: 2,
    17: 3,
    18: 4,
    19: 4,
}

PHYSICS_TASK_PRIMARY_POINTS: dict[int, int] = {
    **{task_number: 1 for task_number in (1, 2, 3, 4, 7, 8, 11, 12, 13, 16, 19, 20)},
    **{task_number: 2 for task_number in (5, 6, 9, 10, 14, 15, 17, 18)},
    21: 3,
    22: 2,
    23: 2,
    24: 3,
    25: 3,
    26: 4,
}

MATH_PART1_LAST_TASK = 12
PHYSICS_PART1_LAST_TASK = 20


def task_primary_points(subject: TaskSubject, task_number: int) -> int:
    points_map = (
        MATH_TASK_PRIMARY_POINTS
        if subject == TaskSubject.MATH
        else PHYSICS_TASK_PRIMARY_POINTS
    )
    return points_map.get(task_number, 0)


def is_part1_task(subject: TaskSubject, task_number: int) -> bool:
    last_task = (
        MATH_PART1_LAST_TASK
        if subject == TaskSubject.MATH
        else PHYSICS_PART1_LAST_TASK
    )
    return 1 <= task_number <= last_task


def part1_primary_max(subject: TaskSubject) -> int:
    last_task = (
        MATH_PART1_LAST_TASK
        if subject == TaskSubject.MATH
        else PHYSICS_PART1_LAST_TASK
    )
    return sum(task_primary_points(subject, task_number) for task_number in range(1, last_task + 1))


def part2_primary_max(subject: TaskSubject) -> int:
    if subject == TaskSubject.MATH:
        return sum(
            task_primary_points(subject, task_number)
            for task_number in range(13, 20)
        )
    return sum(
        task_primary_points(subject, task_number)
        for task_number in range(21, 27)
    )


def exam_primary_max(subject: TaskSubject) -> int:
    return part1_primary_max(subject) + part2_primary_max(subject)


def clamp_primary_score(subject: TaskSubject, primary_score: int) -> int:
    primary_max = exam_primary_max(subject)
    return max(0, min(primary_score, primary_max))


def primary_to_test_score(subject: TaskSubject, primary_score: int) -> int | None:
    if primary_score <= 0:
        return 0

    scale = (
        MATH_PRIMARY_TO_TEST
        if subject == TaskSubject.MATH
        else PHYSICS_PRIMARY_TO_TEST
    )
    clamped = clamp_primary_score(subject, primary_score)
    return scale.get(clamped)


def compute_test_score(
    subject: TaskSubject,
    *,
    part1_primary_score: int,
    part2_primary_score: int,
) -> int | None:
    total_primary = part1_primary_score + part2_primary_score
    if total_primary <= 0:
        return 0
    return primary_to_test_score(subject, total_primary)
