"""Правка опечаток единиц в эталонных ответах BookTask.answer.

Решения (BookTaskSolution / LLM polish) не трогает. Сверяет единицу в ключе
с искомой величиной по тексту условия и при явной несовместимости (Н↔кг, Ом↔В)
заменяет только ярлык размерности.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from bs4 import BeautifulSoup

# Единица в конце ответа: «2,9 Ом», «0,05 Н», «10;20 Ом», «7,5 кДж».
_ANSWER_UNIT_RE = re.compile(
    r"^(?P<head>.*?)\s*(?P<unit>"
    r"кг/м³|кг/м\^?\{?3\}?|рад/с|м/с²|м/с\^?\{?2\}?|м/с|"
    r"кДж|МДж|мкДж|нДж|мкФ|кОм|МОм|Ом|кН|мН|кг|мг|г|"
    r"Н|В|А|с|Кл|Дж|Вт|Па|Тл|К|°C|см|мм|м|%"
    r")\s*$"
)

# Порядок важен: более специфичные формулировки вопроса — выше.
_ASK_UNIT_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"показани\w*\s+вольтметр", re.I), "В"),
    (re.compile(r"чему\s+равна\s+эдс|эдс\s+источник|\\mathcal\s*\{\s*E\s*\}", re.I), "В"),
    (re.compile(r"показани\w*\s+амперметр", re.I), "А"),
    (
        re.compile(
            r"внутренн\w*\s+сопротивлени|"
            r"определите\s+сопротивлени|"
            r"каково\s+.*сопротивлени|"
            r"чему\s+равно\s+сопротивлени|"
            r"сопротивлени\w*\s+резистор",
            re.I,
        ),
        "Ом",
    ),
    (
        re.compile(
            r"плотност|"
            r"найдите\s+плотност|определите\s+плотност|"
            r"чему\s+равна\s+плотност",
            re.I,
        ),
        "кг/м³",
    ),
    (
        re.compile(
            r"найдите\s+масс|определите\s+масс|"
            r"масс[ауиеы]?\s*\$?\s*m\b|"
            r"чему\s+равна\s+масс",
            re.I,
        ),
        "кг",
    ),
    (
        re.compile(
            r"тепловая\s+мощност|потребляемая\s+мощност|"
            r"какая\s+[^.?]*мощност|мощност[ьи]\s*,?\s*выделяем|"
            r"мощност[ьи]\s+будет\s+выделят",
            re.I,
        ),
        "Вт",
    ),
    (
        re.compile(
            r"найдите\s+сил[уы]|определите\s+сил[уы]|"
            r"модуль\s+силы|сил[ауиеы]\s+натяжен|сил[ауиеы]\s+упруг|"
            r"сил[ауиеы]\s+трения|изменен\w*\s+силы\s+натяжен",
            re.I,
        ),
        "Н",
    ),
    (
        re.compile(
            r"период\s+обращен|период\s+колебан|время\s+движен|"
            r"время\s+пол[её]та|через\s+сколько\s+времен",
            re.I,
        ),
        "с",
    ),
    (re.compile(r"модуль\s+индукци|индукци\w*\s+магнитн", re.I), "Тл"),
    (
        re.compile(
            r"какова\s+температур|чему\s+равна\s+температур|"
            r"найдите\s+температур|определите\s+температур|"
            r"температура\s+газа\s+в\s+состояни",
            re.I,
        ),
        "К",
    ),
]


def _question_focus(task_text: str) -> str:
    """Хвост условия с формулировкой вопроса (не вводные данные)."""
    text = re.sub(r"\s+", " ", (task_text or "").strip())
    if not text:
        return ""
    # Убрать markdown-картинку в хвосте
    text = re.sub(r"!\[[^\]]*\]\([^)]+\)\s*$", "", text).strip()
    chunks = re.split(r"(?<=[.!?])\s+", text)
    for chunk in reversed(chunks):
        c = chunk.strip()
        if not c:
            continue
        if "?" in c or re.match(
            r"^(?:найдите|определите|чему|какая|каково|каков|какое|укажите|вычислите)\b",
            c,
            flags=re.I,
        ):
            return c
    return text[-500:] if len(text) > 500 else text


def infer_sought_unit(task_text: str) -> str | None:
    """Искомая единица по формулировке вопроса в условии."""
    focus = _question_focus(task_text)
    if not focus:
        return None
    for pattern, unit in _ASK_UNIT_RULES:
        if pattern.search(focus):
            return unit
    return None


# Совместимые альтернативы (г↔кг, см↔м) — не считаем опечаткой.
_COMPATIBLE = {
    "кг": {"г", "мг", "кг"},
    "г": {"кг", "мг", "г"},
    "м": {"см", "мм", "м"},
    "см": {"м", "мм", "см"},
    "Дж": {"кДж", "МДж", "мкДж", "нДж", "Дж"},
    "кДж": {"Дж", "МДж", "кДж"},
    "Вт": {"кВт", "Вт"},
    "Ом": {"кОм", "МОм", "Ом"},
    "В": {"кВ", "мВ", "В"},
    "А": {"мА", "кА", "А"},
    "Н": {"кН", "мН", "Н"},
    "с": {"мс", "с"},
}

_INCOMPATIBLE = {
    "кг": {"Н", "кН", "мН", "Ом", "В", "А", "Дж", "Вт", "Па", "с"},
    "г": {"Н", "Ом", "В", "А", "Вт"},
    "кг/м³": {"Н", "кг", "г", "Ом", "В", "А", "Вт", "Па"},
    "Н": {"кг", "г", "Ом", "В", "с", "Вт", "кг/м³"},
    "Ом": {"В", "А", "кг", "Н", "Дж", "Вт", "кг/м³"},
    "В": {"Ом", "А", "кг", "Н", "Вт", "кг/м³"},
    "А": {"Ом", "В", "кг", "Н"},
    "Вт": {"Ом", "В", "кг", "Н", "А"},
    "с": {"Н", "кг", "Ом", "В"},
    "Дж": {"Ом", "В", "Н", "кг"},
    "кДж": {"Ом", "В", "Н", "кг", "К", "°C"},
    "К": {"кДж", "Дж", "Ом", "В", "Н", "кг", "рад/с"},
    "°C": {"кДж", "Дж", "Ом", "В", "Н", "кг"},
    "Тл": {"рад/с", "Ом", "В", "Н", "кг", "с"},
    "рад/с": {"Тл", "Ом", "В", "Н", "кг"},
}


@dataclass(frozen=True)
class AnswerUnitFix:
    old_answer: str
    new_answer: str
    old_unit: str
    new_unit: str
    reason: str


def html_to_plain(content_html: str | None) -> str:
    return BeautifulSoup(content_html or "", "html.parser").get_text(" ", strip=True)


def parse_answer_unit(answer: str | None) -> tuple[str, str] | None:
    text = (answer or "").strip()
    if not text:
        return None
    match = _ANSWER_UNIT_RE.match(text)
    if not match:
        return None
    return match.group("head").rstrip(), match.group("unit")


def maybe_fix_answer_unit(
    answer: str | None,
    *,
    task_text: str | None = None,
    content_html: str | None = None,
) -> AnswerUnitFix | None:
    """Если единица ключа противоречит смыслу задачи — вернуть замену."""
    parsed = parse_answer_unit(answer)
    if not parsed:
        return None
    head, current_unit = parsed
    plain = (task_text or "").strip() or html_to_plain(content_html)
    expected = infer_sought_unit(plain)
    if not expected:
        return None
    if current_unit == expected:
        return None
    if current_unit in _COMPATIBLE.get(expected, set()):
        return None
    bad = _INCOMPATIBLE.get(expected, set())
    if current_unit not in bad:
        return None
    new_answer = f"{head.strip()} {expected}".strip()
    return AnswerUnitFix(
        old_answer=(answer or "").strip(),
        new_answer=new_answer,
        old_unit=current_unit,
        new_unit=expected,
        reason=f"искомая величина → {expected}, в ключе было {current_unit}",
    )


def apply_answer_unit_fix(
    answer: str | None,
    *,
    task_text: str | None = None,
    content_html: str | None = None,
) -> str | None:
    """Вернуть ответ с исправленной единицей или исходный."""
    if answer is None:
        return None
    fix = maybe_fix_answer_unit(
        answer, task_text=task_text, content_html=content_html
    )
    return fix.new_answer if fix else answer


def validate_and_correct_answer_unit(
    answer: str | None,
    *,
    task_text: str | None = None,
    content_html: str | None = None,
) -> tuple[str | None, AnswerUnitFix | None]:
    """Валидация эталонного ответа (BookTask.answer) и автокоррекция размерности.

    Если единица заведомо неверна относительно искомой величины в условии
    (масса↔Н, плотность↔Н/кг, напряжение↔Ом и т.п.) — возвращает исправленную
    строку и описание правки. Иначе — исходный ответ и None.
    """
    fix = maybe_fix_answer_unit(
        answer, task_text=task_text, content_html=content_html
    )
    if fix is None:
        return answer, None
    return fix.new_answer, fix
