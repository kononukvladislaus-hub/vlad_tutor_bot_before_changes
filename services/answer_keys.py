"""Справочные ключи ответов сборников для проверки пробников."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from database import BookAuthor, TaskSubject, format_book_answer_display
from services.scoring import is_part1_task

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "books"


@lru_cache(maxsize=8)
def _load_yashchenko_keys(book_year: int) -> dict[int, dict[int, str]]:
    path = DATA_DIR / f"answer_keys_yashchenko_{book_year}.json"
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    variants = payload.get("variants", {})
    parsed: dict[int, dict[int, str]] = {}
    for variant_str, tasks in variants.items():
        parsed[int(variant_str)] = {
            int(task_str): str(answer)
            for task_str, answer in tasks.items()
        }
    return parsed


@lru_cache(maxsize=1)
def _load_demidova_part1_keys() -> dict[int, dict[int, str]]:
    path = DATA_DIR / "answer_keys_part1_v21_v28.json"
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    parsed: dict[int, dict[int, str]] = {}
    for variant_str, answers in raw.items():
        variant_number = int(variant_str)
        if isinstance(answers, list):
            parsed[variant_number] = {
                task_number: str(answer)
                for task_number, answer in enumerate(answers, start=1)
            }
        elif isinstance(answers, dict):
            parsed[variant_number] = {
                int(task_str): str(answer) for task_str, answer in answers.items()
            }
    return parsed


@lru_cache(maxsize=1)
def _load_demidova_part2_keys() -> dict[int, dict[int, str]]:
    parsed: dict[int, dict[int, str]] = {}
    for filename in (
        "answer_keys_part2_demidova_2025.json",
        "answer_keys_part2_demidova_2025_v16_v30.json",
    ):
        path = DATA_DIR / filename
        if not path.exists():
            continue
        raw = json.loads(path.read_text(encoding="utf-8"))
        for variant_str, tasks in raw.items():
            variant_number = int(variant_str)
            bucket = parsed.setdefault(variant_number, {})
            for task_str, answer in tasks.items():
                bucket[int(task_str)] = str(answer)
    return parsed


def get_reference_answer(
    *,
    subject: TaskSubject,
    book_author: BookAuthor | None,
    book_year: int | None,
    variant_number: int | None,
    task_number: int,
    fallback: str | None = None,
) -> str | None:
    answer: str | None = None

    if (
        book_author == BookAuthor.YASHCHENKO
        and book_year is not None
        and variant_number is not None
    ):
        keys = _load_yashchenko_keys(book_year).get(variant_number, {})
        answer = keys.get(task_number)

    if (
        answer is None
        and subject == TaskSubject.PHYSICS
        and is_part1_task(subject, task_number)
        and variant_number is not None
    ):
        keys = _load_demidova_part1_keys().get(variant_number, {})
        answer = keys.get(task_number)

    if (
        answer is None
        and subject == TaskSubject.PHYSICS
        and not is_part1_task(subject, task_number)
        and variant_number is not None
    ):
        keys = _load_demidova_part2_keys().get(variant_number, {})
        answer = keys.get(task_number)

    if answer is None and fallback:
        answer = fallback

    return format_book_answer_display(answer)
