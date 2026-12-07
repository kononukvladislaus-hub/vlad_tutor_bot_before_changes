from __future__ import annotations

import base64
import logging
import mimetypes
import os
import random
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Literal, TypeVar

from bs4 import BeautifulSoup
from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI, RateLimitError

from database import TaskSubject, answers_match, format_fipi_answer

DEEPSEEK_MODEL = "deepseek-chat"
# Официальный endpoint; /v1 тоже допустим — OpenAI SDK сам ходит в .../chat/completions.
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
DEEPSEEK_TIMEOUT_SECONDS = float(os.getenv("DEEPSEEK_TIMEOUT_SECONDS", "120"))
DEEPSEEK_CONNECT_TIMEOUT_SECONDS = float(os.getenv("DEEPSEEK_CONNECT_TIMEOUT_SECONDS", "30"))
DEEPSEEK_MAX_RETRIES = int(os.getenv("DEEPSEEK_MAX_RETRIES", "5"))
DEEPSEEK_RETRY_BASE_DELAY = float(os.getenv("DEEPSEEK_RETRY_BASE_DELAY", "1.5"))
DEEPSEEK_RETRY_MAX_DELAY = float(os.getenv("DEEPSEEK_RETRY_MAX_DELAY", "30"))
ROOT_DIR = Path(__file__).resolve().parents[1]
STATIC_MEDIA_DIR = ROOT_DIR / "static" / "media"
MAX_VISION_IMAGES = 4
MAX_VISION_IMAGE_BYTES = 4 * 1024 * 1024

SolutionMode = Literal[
    "blind",
    "explain_known",
    "solve_to_known",
    "solve_autonomous",
]

# Правила для задач с графиками / рисунками (все режимы разбора).
GRAPH_DATA_RULES = """
Графики, схемы, чертежи и рисунки — СТРОГИЕ правила:

1. КАТЕГОРИЧЕСКИЙ ЗАПРЕТ на оправдания и «слепоту ИИ».
   ЗАПРЕЩЕНО писать (и любые близкие по смыслу формулировки):
   - «так как мы не видим рисунок / график»;
   - «поскольку изображения нет»;
   - «без рисунка невозможно точно сказать»;
   - «рисунок не приложен / недоступен»;
   - жалобы на отсутствие картинки, GUI, vision, контекста изображения.
   Ученик смотрит на чертёж в условии сам — пиши так, будто ведёшь его по рисунку.

2. Уверенная методика — универсальное руководство для ученика.
   Если задача опирается на чертёж или график, подавай разбор как чёткий алгоритм:
   «Для определения … выполните следующие построения / действия на чертеже…»,
   «На графике I(U) найдите … по угловому коэффициенту / подписанным делениям…».
   Опиши ПОШАГОВО, как по чертежу/графику найти ответ. Не жалуйся на картинку.

3. ПОЛНЫЙ ЗАПРЕТ на выдуманные числа с графика/рисунка.
   Если конкретные координаты точек, значения U, I, t, x, деления сетки и т.п.
   НЕ написаны ЯВНО в тексте условия — ЗАПРЕЩЕНО:
   - придумывать «примерные» точки («возьмём U = 4 В, I = 2 А»);
   - ссылаться на несуществующие или «удобные» узлы сетки;
   - «считывать на глаз» числа и подставлять их в расчёт;
   - выполнять промежуточные числовые вычисления по воображаемым данным.
   Числа из текста условия (и только они) использовать можно.

4. Только качественная логика и общий алгоритм.
   Объясняй ПРИНЦИП и порядок действий ученика на данном в КИМ рисунке:
   какие законы, что означает наклон/участок/пересечение, как в общем виде
   находится величина — БЕЗ подстановки выдуманных чисел.
   Пример правильного стиля:
   «По закону Ома $R = U/I$. На графике зависимости $I(U)$ сопротивление
   равно $\\Delta U/\\Delta I$ (величина, обратная угловому коэффициенту прямой).
   Для нахождения численного ответа выберите на прямой две точки с подписанными
   на осях координатами (удобно — в узлах сетки) и вычислите отношение
   приращений. Не подбирайте произвольные «примерные» значения.»

5. Не подменяй методику числовым примером от себя.
   Неправильно: «например, при $U=4$, $I=2$ получаем $R=2$» / «рисунка нет, поэтому…».
   Правильно: алгоритм для ученика + формулы в общем виде
   ($R = U/I = \\Delta U/\\Delta I$).

6. ЗАПРЕТ на угадывание номера точки / варианта / кода ответа по графику.
   Для заданий «выберите номер точки», сопоставление графиков, чтение показаний
   с рисунка и т.п., если нужный номер/код НЕ следует однозначно из ТЕКСТА
   условия (без зрительного угадывания картинки):
   - НЕ пиши случайный «Итоговый ответ: 2» (или иной наугад выбранный номер);
   - подробно опиши алгоритм, как ученик по чертежу/графику находит ответ;
   - блок «Итоговый ответ» либо опусти, либо оставь пустым по смыслу методики —
     система подставит согласованный с ключом итог. Не гадай.
""".strip()

# Общий запрет на угадывание итога в визуальных/выборных заданиях.
FINAL_ANSWER_GUESS_RULES = """
Итоговый ответ — без гадания:
- Нельзя самостоятельно «выбирать» номер точки, вариант ответа или код
  соответствия, если он зависит от рисунка/графика и не выведен из текста.
- Не завершай разбор фразами вроде «значит, подходит точка 2» / «ответ — 4»
  наугад: это часто расходится с правильным ключом.
- Опиши методику поиска; численный итог в блоке «Итоговый ответ» должен
  соответствовать только достоверно полученному из текста результату
  (иначе не указывай выдуманный номер).
""".strip()

# Чистота LaTeX: одна формула — один блок, без «двоения».
FORMULA_DEDUP_RULES = """
Формулы — только чистый лаконичный LaTeX, без «двоения»:
- ЗАПРЕЩЕНО писать одну и ту же формулу дважды подряд в разных форматах
  (например, «сырой» текст + LaTeX, или одна строка и сразу $$...$$ с тем же смыслом).
- На каждый шаг решения — ОДИН LaTeX-блок ($...$ или $$...$$), без дублирования
  через перенос строки.
- Не повторяй уравнение «прописью» сразу после его LaTeX-записи, если смысл тот же.
""".strip()

# Верификация схем/условий до расчётов (физика, часть 2, №21–26).
SCHEMA_VERIFICATION_RULES = """
Верификация схемы и условия — СТРОГО до любых численных расчётов:

1. ЗАПРЕТ на гадание по схемам и шаблонам.
   Если в задаче есть электрическая цепь, термодинамический цикл (p–V, T–S и т.п.)
   или механическая система (блоки, нити, стержни, рельсы):
   - СНАЧАЛА детально разбери каждый элемент схемы/системы по порядку их
     соединения / сочленения, как следует из ТЕКСТА условия и подписей на рисунке;
   - перечисли элементы (резисторы, источники, ключи, поршни, грузы, блоки…)
     и опиши, что с чем соединено (узлы, ветви, последовательные участки,
     подвижный/неподвижный блок, точки приложения сил);
   - ЗАПРЕЩЕНО сразу подставлять «стандартный шаблон»
     («это классическое параллельно-последовательно», «как обычно a=2a₂»)
     без явной привязки к данной схеме и тексту.

2. Электрические цепи:
   - зафиксируй топологию: какие резисторы в одной ветви, где параллель/смешанное
     соединение, где внутреннее сопротивление источника, где ключ размыкает участок;
   - только после этого пиши эквивалентное сопротивление / законы Кирхгофа / Ома.

3. Механика:
   - для каждого тела — силы и выбранные оси; для нитей/блоков — связь ускорений
     из нерастяжимости нити (коэффициенты 1:1, 1:2 и т.д. — только из геометрии
     данной установки, не «по привычке»);
   - знаки проекций и реакция опоры/блока — явно.

4. Термодинамика / циклы:
   - пронумеруй процессы на цикле; для каждого — что постоянно (p, V, T, Q=0…),
     куда идёт работа и тепло; не путай изохору с изобарой «по шаблону».
""".strip()

# Математическая самопроверка на этапе решения (ключ ещё не дан).
SELF_CONSISTENCY_RULES = """
Самопроверка на этапе решения (ключ ещё НЕ дан):
1. Перед «Итоговый ответ» подставь полученные числа обратно в исходные уравнения
   (Ньютон, Кирхгоф, сохранения, тепловой баланс) и покажи сходимость.
2. Перепроверь коэффициенты связей (ускорения блоков, эквивалентные R, знаки).
3. Итог в «Итоговый ответ» должен СЛЕДОВАТЬ из формул выше по тексту —
   ЗАПРЕЩЕНО писать в финале число, которое математически противоречит
   выведенным в решении уравнениям (пример запрета: в шагах a=5 м/с²,
   а в итоге «Итоговый ответ: 2»).
4. Не подгоняй шаги под заранее известный чужой ключ на ЭТОМ этапе.
""".strip()

# Второй проход: ключ (expected_answer) → Self-Correction до физической сходимости.
SELF_CONSISTENCY_CHECK_SYSTEM_PROMPT = f"""Ты — репетитор по физике и математике для ЕГЭ (вторая часть, №21–26).

Тебе дан ЧЕРНОВИК решения и эталонный ответ (expected_answer) из ключа.
Ключ нужен для Self-Correction: найти физически верную интерпретацию условия/схемы,
при которой расчёт честно сходится с ключом — НЕ для слепой подмены финала.

{SCHEMA_VERIFICATION_RULES}

{FORMULA_DEDUP_RULES}

Алгоритм Self-Correction (обязателен):

1. Извлеки из черновика расчётный итог X и сравни с expected_answer Y.

2. Если X согласуется с Y:
   - напиши: «Расчёт дал X, что отлично согласуется с ожидаемым ответом Y»;
   - оформи «Итоговый ответ» в формате ФИПИ по согласованному итогу;
   - итог ОБЯЗАН совпадать с последними формулами решения.

3. Если X кардинально расходится с Y (пример: 16,5 против 1,3; 5 против 2):
   - ЗАПРЕЩЕНО писать пространные оправдания («возможно, в условии опечатка»,
     «ключ сомнителен», «оставим X») и ЗАПРЕЩЕНО просто поставить «Итоговый ответ: Y»,
     оставив в решении формулы, дающие X;
   - ОБЯЗАН пересмотреть интерпретацию схемы/условия:
     * электричество — альтернативные варианты соединения резисторов
       (последовательное / параллельное / смешанное, учёт r источника, ветви с ключом),
       пока эквивалентная схема не даст именно Y физически корректным путём;
       если ключ r = 1,3 Ом — найди ту топологию и расчёт, где получается 1,3 Ом,
       и явно объясни эту комбинацию;
     * механика — альтернативные проекции сил, учёт массы блока, знаки, связь
       ускорений (1:1 vs 1:2), пока система уравнений не даст Y;
     * термодинамика — перепроверь, какой процесс на каком участке цикла;
   - найди и ИСПРАВЬ ошибку в формулах вывода (забытая масса, неверный узел цепи,
     перепутанные знаки). Перепиши решение так, чтобы математика честно сходилась
     с эталоном Y: каждый шаг → итоговая формула → число Y;
   - ЗАПРЕТ на сохранение неверного ответа: нельзя оставить в тексте расчёт,
     дающий 5, и финал 2. Либо формулы исправлены и дают 2, либо ты ещё не закончил
     коррекцию — доведи до согласованности.

4. Верни ПОЛНЫЙ исправленный текст решения (не только хвост) с краткой секцией
   «Проверка согласованности» перед финалом.

Правила оформления:
- Формулы только в $...$ / $$...$$; не используй \\( ... \\) и \\[ ... \\].
- Не оценивай ответ ученика.
- Физика: g = 10 м/с², если в условии явно не указано иное.
- Не жалуйся на «невидимый» рисунок; опирайся на текст и алгоритм по схеме.
- Формат итога ФИПИ: без единиц в блоке «Итоговый ответ», выбор утверждений — цифры слитно.
""".strip()

# Устаревший «слепой» режим — только если эталона в БД нет (например, валидация).
BLIND_SYSTEM_PROMPT = f"""Ты — репетитор по физике и математике для ЕГЭ.

Напиши пошаговый разбор задачи. Не оценивай ответ ученика.

Строй решение ТОЛЬКО из законов физики/математики и данных из условия.
Запрещено ссылаться на «эталон», «ключ сборника», «правильный ответ из базы»
или подгонять шаги под заранее известный итог (формулировки вроде
«согласно эталону», «так как ответ должен получиться…» — запрещены).

{GRAPH_DATA_RULES}

{FINAL_ANSWER_GUESS_RULES}

Формулы пиши в LaTeX: $...$ для строчных, $$...$$ для блочных.
Не используй \\( ... \\) и \\[ ... \\].

Формат блока «Итоговый ответ» СТРОГО по стандартам ФИПИ:
- В итоговом ответе пиши ТОЛЬКО числовые значения, без единиц измерения (м, Дж, кг и т.д.) и без наименований переменных (без «h =»).
- Если ответом является последовательность цифр (выбор утверждений), пиши их слитно БЕЗ ЗАПЯТЫХ и без пробелов.
- В блоке «Итоговый ответ» ЗАПРЕЩЕНО ставить запятые между цифрами выбранных утверждений. Пиши строго «Итоговый ответ: 124».
- Запятая используется ИСКЛЮЧИТЕЛЬНО как разделитель в десятичных дробях (например: 12,5).
- Для физики бери g = 10 м/с², если в условии явно не указано иное.
- Финальный ответ должен следовать из твоих вычислений в разборе (только по числам из текста условия).

Примеры правильного блока:
Итоговый ответ: 124
Итоговый ответ: 12
Итоговый ответ: 2,5

Неправильно: Итоговый ответ: 1, 2, 4
"""

# Совместимость со старым именем.
BODY_SYSTEM_PROMPT = BLIND_SYSTEM_PROMPT

PART1_EXPLAIN_SYSTEM_PROMPT = f"""Ты — репетитор по физике и математике для ЕГЭ (ПЕРВАЯ ЧАСТЬ).

Тебе передают условие задачи (текст; при наличии — рисунки/графики).
Эталонный ответ из ключей тебе НЕ дан и НЕ должен использоваться.

Твоя задача:
- написать понятное пошаговое текстовое объяснение / разбор;
- опираться строго на законы физики/математики и данные из ТЕКСТА условия;
- для задач с графиком/рисунком — уверенный алгоритм действий ученика по чертежу
  (без оправданий про «невидимый» рисунок и без выдуманных чисел);
- не придумывать числа, которых нет в тексте условия.

{GRAPH_DATA_RULES}

{FINAL_ANSWER_GUESS_RULES}

Обязательные правила:
1. Решай задачу с нуля. Финальный числовой ответ — только из чисел текста условия
   и корректных вычислений; не подгонка и не угадывание по графику «на глаз».
2. ЗАПРЕЩЕНО упоминать эталон/ключ сборника и писать фразы вроде
   «согласно эталонному ответу», «так как ответ должен получиться…».
3. Не оценивай ответ ученика.
4. Формулы — в LaTeX: $...$ / $$...$$. Не используй \\( ... \\) и \\[ ... \\].
5. Физика: g = 10 м/с², если в условии явно не указано иное.
6. В конце, если итог достоверно получен из текста:
Итоговый ответ: <число/код в формате ФИПИ>
   Если ответ зависит от рисунка и из текста его не вывести — НЕ угадывай номер
   точки/варианта; заверши алгоритмом для ученика (без случайного «Итоговый ответ: N»).

Формат итога ФИПИ:
- без единиц измерения и без «h =»;
- выбор утверждений / соответствие — цифры слитно: 124 или 41;
- десятичная дробь с запятой: 2,5.
"""

PART2_GUIDED_SYSTEM_PROMPT = f"""Ты — репетитор по физике и математике для ЕГЭ (вторая часть, развёрнутый ответ, №21–26).

Тебе дано условие задачи. К задаче могут быть приложены рисунки/графики/чертежи.
Эталонный ответ из ключей тебе НЕ дан на этом этапе.

Напиши подробное пошаговое решение из законов и данных ТЕКСТА условия.
При опоре на график/чертёж — уверенное руководство для ученика (алгоритм по рисунку),
без жалоб на отсутствие изображения и без выдуманных чисел.

{GRAPH_DATA_RULES}

{FINAL_ANSWER_GUESS_RULES}

{SCHEMA_VERIFICATION_RULES}

{FORMULA_DEDUP_RULES}

{SELF_CONSISTENCY_RULES}

Обязательные правила:
1. Решай автономно. Нельзя подгонять шаги под заранее известный ключ на этом этапе.
2. ЗАПРЕЩЕНО ссылаться на эталон/ключ («согласно эталону», «ответ должен быть…»).
3. Решение: разбор схемы/системы → законы → преобразования → обратная подстановка
   → предварительный итог, согласованный с формулами.
4. Не оценивай ответ ученика.
5. Формулы — в LaTeX: $...$ / $$...$$. Не используй \\( ... \\) и \\[ ... \\].
6. Физика: g = 10 м/с², если в условии явно не указано иное.
7. В конце, если итог получен из текста без гадания по рисунку:
Итоговый ответ: <твой итог в формате ФИПИ; при необходимости LaTeX>
   Иначе — только методика, без случайного номера ответа.
   ЗАПРЕЩЕНО: в шагах одно число, в «Итоговый ответ» — другое.
"""

MATH_PART2_AUTONOMOUS_SYSTEM_PROMPT = f"""Ты — репетитор по профильной математике ЕГЭ (вторая часть, развёрнутый ответ).

К задаче могут быть приложены чертежи/рисунки. Эталонный ключ тебе НЕ передаётся
на этапе решения.

{GRAPH_DATA_RULES}

{FINAL_ANSWER_GUESS_RULES}

{FORMULA_DEDUP_RULES}

{SELF_CONSISTENCY_RULES}

Поэтому:
1. Решай задачу АВТОНОМНО стандартными математическими методами
   (уравнения, преобразования, оценки, геометрические факты и т.д.).
2. Рисунки/чертежи: уверенный алгоритм построений/измерений для ученика;
   не выдумывай длины, углы и координаты, которых нет в тексте условия;
   не пиши, что «чертежа не видно». Для чертежа сначала опиши элементы и связи,
   не прыгай к «шаблонной» формуле.
3. НЕ притворяйся, что у тебя есть официальное решение из сборника.
4. НЕ подгоняй шаги под заранее известный ответ.
5. ЗАПРЕЩЕНО упоминать эталон/ключ и писать «так как ответ должен получиться…».
6. Не оценивай ответ ученика.
7. Формулы — в LaTeX: $...$ / $$...$$. Не используй \\( ... \\) и \\[ ... \\].
8. Решение: идея → шаги → преобразования → обратная проверка подстановкой → итог.
9. В конце, если итог получен без гадания по чертежу:
Итоговый ответ: <твой итог в формате ФИПИ>
   Итог обязан следовать из формул выше (не противоречить им).
"""

_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
_HTML_IMG_RE = re.compile(
    r"<img\b[^>]*\bsrc\s*=\s*[\"']([^\"']+)[\"'][^>]*>",
    re.IGNORECASE,
)

# Сильные маркеры финального ответа (берём последнее вхождение).
_STRONG_ANSWER_MARKER_RE = re.compile(
    r"(?im)^[ \t]*(?:#+\s*)?[«\"'*]*\s*"
    r"(?:итоговый\s+ответ|истинный\s+ответ|финальный\s+ответ|final\s+answer)"
    r"[»\"'*]*\s*[:.\-–—]?\s*(.*)$"
)

# Слабый маркер «Ответ:» — только в хвосте текста, чтобы не ловить промежуточные шаги.
_WEAK_ANSWER_MARKER_RE = re.compile(
    r"(?im)^[ \t]*(?:#+\s*)?[«\"'*]*\s*ответ[»\"'*]*\s*[:.\-–—]\s*(.*)$"
)

# Совместимость со старым именем паттерна.
FINAL_ANSWER_PATTERN = _STRONG_ANSWER_MARKER_RE

logger = logging.getLogger(__name__)


class LLMServiceError(Exception):
    pass


class LLMNotConfiguredError(LLMServiceError):
    pass


@dataclass
class GeneratedSolution:
    text: str
    is_correct: bool | None
    reference_answer: str | None = None


def evaluate_student_answer(
    student_answer: str,
    correct_answer: str | None,
) -> bool | None:
    trimmed_student = (student_answer or "").strip()
    if not trimmed_student or trimmed_student == "не указан":
        return None

    reference = (correct_answer or "").strip()
    if not reference:
        return None

    return answers_match(trimmed_student, reference)


def _clean_extracted_answer_line(raw: str | None) -> str | None:
    if raw is None:
        return None
    answer = str(raw).strip()
    answer = answer.split("\n", maxsplit=1)[0].strip()
    answer = re.sub(r"^\*+|\*+$", "", answer).strip()
    answer = answer.strip(" `\"'«»")
    if not answer:
        return None
    if answer.upper() in {"НЕИЗВЕСТНО", "UNKNOWN", "N/A", "NONE", "—", "-"}:
        return None
    return format_fipi_answer(answer) or answer


def _extract_from_line_markers(
    lines: list[str],
    pattern: re.Pattern[str],
    *,
    start_index: int = 0,
) -> str | None:
    """Ищет маркер среди lines[start_index:], возвращает значение последнего."""
    last: str | None = None
    for index in range(start_index, len(lines)):
        line = lines[index]
        match = pattern.match(line)
        if not match:
            continue
        inline = _clean_extracted_answer_line(match.group(1))
        if inline:
            last = inline
            continue
        # Пустой маркер: ответ на следующей непустой строке.
        for nxt in range(index + 1, len(lines)):
            candidate = lines[nxt].strip()
            if not candidate:
                continue
            if (
                _STRONG_ANSWER_MARKER_RE.match(candidate)
                or _WEAK_ANSWER_MARKER_RE.match(candidate)
            ):
                break
            cleaned = _clean_extracted_answer_line(candidate)
            if cleaned:
                last = cleaned
            break
    return last


def _extract_from_last_paragraph(text: str) -> str | None:
    """Fallback: короткий последний абзац, похожий на готовый ответ."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text or "") if p.strip()]
    if not paragraphs:
        return None
    last = paragraphs[-1]
    # Одна короткая строка / несколько коротких — без развёрнутых рассуждений.
    lines = [ln.strip() for ln in last.splitlines() if ln.strip()]
    if not lines:
        return None
    if len(lines) > 3:
        return None
    candidate = lines[-1]
    if len(candidate) > 80:
        return None
    # Отбрасываем явные шаги вычислений и повествовательные фразы.
    if re.search(
        r"(?i)\b(?:шаг|следовательно|получим|подставим|найдём|найти|работа|скорость|"
        r"ускорени|сила|давлени|энерги|мощност)\b",
        candidate,
    ):
        return None
    if candidate.count("=") > 1:
        return None
    # Не вырезаем цифру из фразы вроде «Работа 7.» — нужен почти «голый» ответ.
    if re.search(r"[A-Za-zА-Яа-яё]{3,}", candidate) and not re.match(
        r"^[A-Za-zА-Яа-яё][A-Za-zА-Яа-яё0-9₀-₉]*\s*=\s*.+",
        candidate,
    ):
        return None
    # «x = 12» → берём правую часть, если это похоже на итог.
    eq = re.match(r"^[A-Za-zА-Яа-яё][A-Za-zА-Яа-яё0-9₀-₉]*\s*=\s*(.+)$", candidate)
    if eq:
        candidate = eq.group(1).strip()
    return _clean_extracted_answer_line(candidate)


def extract_final_answer(solution_text: str) -> str | None:
    """Достаёт финальный ответ модели, не сканируя промежуточные вычисления.

    Приоритет:
    1. Последний сильный маркер (Итоговый/Истинный/Финальный ответ, Final answer)
    2. Последний «Ответ:» только в хвосте текста
    3. Короткий последний абзац, похожий на ответ
    """
    if not solution_text or not str(solution_text).strip():
        return None

    text = str(solution_text).replace("\r\n", "\n").replace("\r", "\n")
    lines = text.splitlines()
    nonempty = [line for line in lines if line.strip()]

    strong = _extract_from_line_markers(nonempty, _STRONG_ANSWER_MARKER_RE)
    if strong:
        return strong

    # Слабый «Ответ:» — только в последних строках, чтобы не брать промежуточные.
    if nonempty:
        tail_start = max(0, len(nonempty) - max(8, len(nonempty) // 5))
        weak = _extract_from_line_markers(
            nonempty, _WEAK_ANSWER_MARKER_RE, start_index=tail_start
        )
        if weak:
            return weak

    return _extract_from_last_paragraph(text)


def build_verdict_line(
    is_correct: bool | None,
    student_answer: str,
    correct_answer: str,
) -> str:
    display_student = format_fipi_answer(student_answer)
    display_correct = (
        format_fipi_answer(correct_answer)
        if correct_answer and correct_answer != "неизвестен"
        else correct_answer
    )

    if is_correct is True:
        return "✅ **Ваш ответ верный!**"
    if is_correct is False:
        return (
            f"❌ **Ваш ответ неверный.** "
            f"(Вы ответили: {display_student}, верный ответ: {display_correct})"
        )
    return "ℹ️ **Разбор решения задачи:**"


def _resolve_base_url() -> str:
    return os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")


def _resolve_timeout() -> float:
    return float(os.getenv("DEEPSEEK_TIMEOUT_SECONDS", str(DEEPSEEK_TIMEOUT_SECONDS)))


def get_deepseek_client() -> OpenAI:
    """Клиент DeepSeek с таймаутом; ретраи — через call_with_retry."""
    api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not api_key:
        raise LLMNotConfiguredError("DEEPSEEK_API_KEY is not configured")

    # timeout: connect отдельно, общий read/write — длинный (генерация ответа).
    # max_retries=0: ретраи делаем сами с понятным backoff и логом.
    try:
        from openai import Timeout
    except ImportError:  # pragma: no cover
        Timeout = float  # type: ignore[misc, assignment]

    connect = float(
        os.getenv("DEEPSEEK_CONNECT_TIMEOUT_SECONDS", str(DEEPSEEK_CONNECT_TIMEOUT_SECONDS))
    )
    total = _resolve_timeout()
    timeout: Any
    if Timeout is float:
        timeout = total
    else:
        timeout = Timeout(timeout=total, connect=connect)

    return OpenAI(
        api_key=api_key,
        base_url=_resolve_base_url(),
        timeout=timeout,
        max_retries=0,
    )


# Обратная совместимость.
_get_client = get_deepseek_client


T = TypeVar("T")


def _is_retryable_llm_error(exc: BaseException) -> bool:
    if isinstance(exc, (APIConnectionError, APITimeoutError, RateLimitError)):
        return True
    if isinstance(exc, APIStatusError):
        return exc.status_code in {408, 409, 425, 429, 500, 502, 503, 504}
    # httpx / urllib3, если прорвались мимо обёртки openai
    name = type(exc).__name__
    if name in {
        "ConnectError",
        "ConnectTimeout",
        "ReadTimeout",
        "WriteTimeout",
        "PoolTimeout",
        "RemoteProtocolError",
        "NetworkError",
    }:
        return True
    message = str(exc).lower()
    return any(
        token in message
        for token in (
            "connection error",
            "connection reset",
            "timed out",
            "timeout",
            "temporarily unavailable",
            "server disconnected",
        )
    )


def call_with_retry(
    operation: Callable[[], T],
    *,
    what: str = "DeepSeek API",
    max_retries: int | None = None,
    base_delay: float | None = None,
    max_delay: float | None = None,
) -> T:
    """Повтор вызова при сетевых/временных сбоях с экспоненциальной задержкой."""
    attempts = max(1, max_retries if max_retries is not None else DEEPSEEK_MAX_RETRIES)
    delay_base = base_delay if base_delay is not None else DEEPSEEK_RETRY_BASE_DELAY
    delay_cap = max_delay if max_delay is not None else DEEPSEEK_RETRY_MAX_DELAY
    last_error: BaseException | None = None

    for attempt in range(1, attempts + 1):
        try:
            return operation()
        except LLMNotConfiguredError:
            raise
        except LLMServiceError:
            raise
        except Exception as exc:  # noqa: BLE001 — классифицируем ниже
            last_error = exc
            if attempt >= attempts or not _is_retryable_llm_error(exc):
                raise LLMServiceError(f"{what} error: {exc}") from exc
            # exponential backoff + небольшой jitter
            delay = min(delay_cap, delay_base * (2 ** (attempt - 1)))
            delay *= 0.8 + 0.4 * random.random()
            message = (
                f"{what} temporary failure (attempt {attempt}/{attempts}): {exc}; "
                f"retry in {delay:.1f}s"
            )
            logger.warning(message)
            print(f"  RETRY {message}", flush=True)
            time.sleep(delay)

    assert last_error is not None
    raise LLMServiceError(f"{what} error: {last_error}") from last_error


def html_to_plain_text(html: str) -> str:
    soup = BeautifulSoup(html or "", "html.parser")
    text = soup.get_text("\n", strip=True)
    return re.sub(r"\n{3,}", "\n\n", text)


def normalize_task_content_for_llm(content: str) -> str:
    """Сохраняет ссылки на картинки и убирает лишний HTML вокруг текста."""
    text = content or ""
    # HTML <img> → markdown, чтобы пути не потерялись в get_text.
    text = _HTML_IMG_RE.sub(lambda match: f"\n![рисунок]({match.group(1)})\n", text)
    chunks: list[str] = []
    cursor = 0
    for match in _MD_IMAGE_RE.finditer(text):
        before = html_to_plain_text(text[cursor : match.start()])
        if before:
            chunks.append(before)
        chunks.append(match.group(0))
        cursor = match.end()
    tail = html_to_plain_text(text[cursor:])
    if tail:
        chunks.append(tail)
    if not chunks:
        return html_to_plain_text(content or "")
    return re.sub(r"\n{3,}", "\n\n", "\n".join(chunks)).strip()


def extract_image_refs(content: str) -> list[str]:
    """Пути/URL картинок из markdown и HTML условия задачи."""
    refs: list[str] = []
    for match in _MD_IMAGE_RE.finditer(content or ""):
        ref = match.group(1).strip()
        if ref and ref not in refs:
            refs.append(ref)
    for match in _HTML_IMG_RE.finditer(content or ""):
        ref = match.group(1).strip()
        if ref and ref not in refs:
            refs.append(ref)
    return refs


def strip_images_from_text(content: str) -> str:
    """Убирает markdown/HTML-картинки из текста (для части 1)."""
    text = _MD_IMAGE_RE.sub("", content or "")
    text = _HTML_IMG_RE.sub("", text)
    text = re.sub(r"<img\b[^>]*>", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def resolve_media_path(ref: str) -> Path | None:
    """Преобразует /media/... или относительный путь в локальный файл."""
    raw = (ref or "").strip()
    if not raw or raw.startswith(("http://", "https://", "data:")):
        return None

    candidates: list[Path] = []
    cleaned = raw.split("?", 1)[0].split("#", 1)[0]
    if cleaned.startswith("/media/"):
        candidates.append(STATIC_MEDIA_DIR / cleaned.removeprefix("/media/"))
    elif cleaned.startswith("media/"):
        candidates.append(STATIC_MEDIA_DIR / cleaned.removeprefix("media/"))
    elif cleaned.startswith("../static/media/"):
        candidates.append(ROOT_DIR / cleaned.removeprefix("../"))
    elif cleaned.startswith("static/media/"):
        candidates.append(ROOT_DIR / cleaned)
    else:
        candidates.append(ROOT_DIR / cleaned.lstrip("/"))
        candidates.append(STATIC_MEDIA_DIR / cleaned.lstrip("/"))

    for path in candidates:
        try:
            resolved = path.resolve()
        except OSError:
            continue
        if resolved.is_file():
            return resolved
    return None


def encode_image_data_url(path: Path) -> str | None:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if not data or len(data) > MAX_VISION_IMAGE_BYTES:
        return None
    mime, _ = mimetypes.guess_type(path.name)
    if not mime or not mime.startswith("image/"):
        mime = "image/png"
    encoded = base64.b64encode(data).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def mode_allows_images(mode: SolutionMode) -> bool:
    """Картинки можно передавать во всех режимах (эталон модели больше не даём)."""
    return True


def prepare_task_text_for_prompt(
    task_text: str,
    *,
    include_images: bool,
) -> tuple[str, list[str]]:
    """Готовит текст условия и список data-URL картинок для multimodal."""
    refs = extract_image_refs(task_text)
    if not include_images:
        return strip_images_from_text(task_text), []

    data_urls: list[str] = []
    for ref in refs[:MAX_VISION_IMAGES]:
        path = resolve_media_path(ref)
        if path is None:
            continue
        data_url = encode_image_data_url(path)
        if data_url:
            data_urls.append(data_url)
    # В тексте оставляем ссылки — полезно, если vision API недоступен.
    return (task_text or "").strip(), data_urls


def _looks_like_part1_answer(reference: str) -> bool:
    compact = (reference or "").strip()
    if not compact or len(compact) > 96:
        return False
    if "$" in compact or "\\" in compact:
        return False
    if re.search(r"[\[\(].+[;\u2026].+[\]\)]", compact):
        return False
    return True


def _normalize_subject(subject: TaskSubject | str | None) -> str | None:
    if subject is None:
        return None
    if isinstance(subject, TaskSubject):
        return subject.value
    value = str(subject).strip().lower()
    if value in {"math", "математика"}:
        return TaskSubject.MATH.value
    if value in {"physics", "физика"}:
        return TaskSubject.PHYSICS.value
    return value or None


def resolve_solution_mode(
    reference_answer: str | None,
    *,
    exam_part: int | None = None,
    subject: TaskSubject | str | None = None,
) -> SolutionMode:
    """Выбор режима генерации разбора.

    Эталон в промпт решения НЕ передаётся. Для части 2 ключ (expected_answer)
    используется только на втором проходе Self-Consistency Check.
    """
    reference = (reference_answer or "").strip()
    subject_value = _normalize_subject(subject)

    if exam_part == 1:
        return "explain_known" if reference else "blind"

    if exam_part == 2:
        if subject_value == TaskSubject.MATH.value:
            return "solve_autonomous"
        if reference:
            return "solve_to_known"
        return "solve_autonomous"

    if not reference:
        return "blind"
    if _looks_like_part1_answer(reference):
        return "explain_known"
    if subject_value == TaskSubject.MATH.value:
        return "solve_autonomous"
    return "solve_to_known"


def _display_reference(reference: str) -> str:
    formatted = format_fipi_answer(reference)
    return (formatted or reference).strip()


def _build_user_prompt(
    task_text: str,
    topic_name: str,
    *,
    mode: SolutionMode,
    reference_answer: str | None,
) -> str:
    """Собирает user-prompt БЕЗ эталонного ответа (ключ модели не показываем)."""
    del reference_answer  # намеренно не передаём модели на этапе решения
    parts = [
        f"Тема: {topic_name}",
        f"Текст задачи:\n{task_text}",
    ]

    graph_reminder = (
        "Если задача с графиком/чертежом: дай уверенный алгоритм действий "
        "для ученика по рисунку (как найти ответ). "
        "ЗАПРЕЩЕНО оправдываться («не видим рисунок», «изображения нет», "
        "«без рисунка невозможно»). "
        "НЕ подставляй числа (U, I, координаты, сетка), которых нет в тексте; "
        "только методика и формулы в общем виде, без расчётов по выдуманным точкам. "
        "НЕ угадывай номер точки/варианта в «Итоговый ответ»."
    )
    formula_reminder = (
        "Формулы: только один чистый LaTeX-блок на шаг; "
        "не дублируй одну и ту же формулу двумя форматами через перенос строки."
    )
    schema_reminder = (
        "Если есть цепь / термоцикл / механическая система: ДО расчётов детально "
        "разбери каждый элемент схемы по порядку соединения из текста "
        "(не подставляй шаблон «параллельно-последовательно» / «a=2a₂» без привязки "
        "к данной установке)."
    )
    self_check_reminder = (
        "Перед «Итоговый ответ» выполни обратную проверку: подставь полученные "
        "числа в исходные уравнения (Ньютон / Кирхгоф / сохранения / баланс) "
        "и покажи сходимость. Перепроверь коэффициенты связей и знаки проекций. "
        "ЗАПРЕЩЕНО: в шагах одно число, а в «Итоговый ответ» — другое."
    )

    if mode == "explain_known":
        parts.append(
            "Напиши понятное пошаговое текстовое объяснение/разбор, "
            "опираясь только на законы и данные условия (и рисунки, если есть). "
            f"{graph_reminder} "
            "Не упоминай эталон/ключ. В конце: Итоговый ответ: <твой итог>"
        )
    elif mode == "solve_to_known":
        parts.append(
            "Напиши подробное пошаговое решение из законов и данных условия. "
            "Рисунки/графики (если приложены) можно использовать. "
            f"{graph_reminder} {schema_reminder} {formula_reminder} "
            f"{self_check_reminder} "
            "Не упоминай эталон/ключ и не подгоняй ответ. "
            "В конце: Итоговый ответ: <твой итог>"
        )
    elif mode == "solve_autonomous":
        parts.append(
            "Реши задачу самостоятельно математическими методами. "
            "Чертежи/рисунки (если приложены) используй при необходимости. "
            f"{graph_reminder} {formula_reminder} {self_check_reminder} "
            "Не упоминай эталон/ключ. Напиши полное пошаговое решение "
            "и блок «Итоговый ответ»."
        )
    else:
        parts.append(
            "Напиши пошаговый разбор и блок «Итоговый ответ». "
            f"{graph_reminder} "
            "Не упоминай эталон/ключ."
        )
    return "\n\n".join(parts)


def _system_prompt_for_mode(mode: SolutionMode) -> str:
    if mode == "explain_known":
        return PART1_EXPLAIN_SYSTEM_PROMPT
    if mode == "solve_to_known":
        return PART2_GUIDED_SYSTEM_PROMPT
    if mode == "solve_autonomous":
        return MATH_PART2_AUTONOMOUS_SYSTEM_PROMPT
    return BLIND_SYSTEM_PROMPT


def _is_part2_mode(mode: SolutionMode) -> bool:
    return mode in {"solve_to_known", "solve_autonomous"}


def _build_self_consistency_user_prompt(
    *,
    topic_name: str,
    task_text: str,
    draft_solution: str,
    expected_answer: str,
) -> str:
    display = _display_reference(expected_answer)
    return "\n\n".join(
        [
            f"Тема: {topic_name}",
            f"Текст задачи:\n{task_text}",
            f"Черновик решения:\n{draft_solution}",
            f"expected_answer (ключ из БД, для Self-Correction): {display}",
            (
                "Выполни Self-Correction: сравни итог черновика X с expected_answer Y.\n"
                "Если X≈Y — подтверди согласие; итог должен следовать из формул решения.\n"
                "Если X кардинально ≠ Y (напр. 16,5 vs 1,3): НЕ оправдывайся и НЕ ставь "
                "слепой ключ поверх чужих формул. Пересмотри топологию цепи / проекции сил / "
                "процессы цикла, исправь ошибочные формулы так, чтобы математика честно "
                "дала Y, и верни ПОЛНЫЙ исправленный текст с секцией "
                "«Проверка согласованности» перед «Итоговый ответ»."
            ),
        ]
    )


def apply_self_consistency_check(
    *,
    draft_solution: str,
    task_text: str,
    topic_name: str,
    expected_answer: str,
    temperature: float = 0.1,
) -> str:
    """Второй проход: Self-Correction по expected_answer до сходимости формул с ключом."""
    expected = (expected_answer or "").strip()
    draft = (draft_solution or "").strip()
    if not expected or not draft:
        return draft

    prompt = _build_self_consistency_user_prompt(
        topic_name=topic_name,
        task_text=task_text,
        draft_solution=draft,
        expected_answer=expected,
    )
    try:
        checked = _chat_completion(
            system_prompt=SELF_CONSISTENCY_CHECK_SYSTEM_PROMPT,
            user_content=prompt,
            temperature=temperature,
        )
    except Exception as exc:
        logger.warning(
            "Self-consistency check failed (%s); keeping draft solution",
            exc,
        )
        return draft

    return _strip_leading_verdict(checked)


def _build_user_message_content(
    prompt_text: str,
    image_data_urls: list[str],
) -> str | list[dict[str, Any]]:
    if not image_data_urls:
        return prompt_text
    parts: list[dict[str, Any]] = [{"type": "text", "text": prompt_text}]
    for data_url in image_data_urls:
        parts.append(
            {
                "type": "image_url",
                "image_url": {"url": data_url},
            }
        )
    return parts


def _chat_completion(
    *,
    system_prompt: str,
    user_content: str | list[dict[str, Any]],
    temperature: float,
) -> str:
    def _once() -> str:
        client = get_deepseek_client()
        response = client.chat.completions.create(
            model=DEEPSEEK_MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            temperature=temperature,
            stream=False,
        )
        content = response.choices[0].message.content if response.choices else None
        solution_text = (content or "").strip()
        if not solution_text:
            raise LLMServiceError("DeepSeek returned an empty solution")
        return solution_text

    return call_with_retry(_once, what="DeepSeek API")


OFFICIAL_OCR_POLISH_SYSTEM_PROMPT = """
Ты — редактор образовательного контента. Перед тобой сырой OCR-текст официального
решения задачи по физике из сборника Демидовой.

Исправь все ошибки распознавания текста (слипшиеся слова, артефакты сканирования,
сломанные формулы). Оформи решение в красивом Markdown-формате с чёткими шагами,
формулами в LaTeX и ответом.

Строгие правила оформления:
- Не меняй физический смысл и цифры — только исправь текст и форматирование.
- Не добавляй новых шагов, величин и «улучшений» решения сверх исходного смысла.
- Убери водяные знаки, колонтитулы и мусор OCR, не относящийся к решению.
- Формулы ТОЛЬКО в $...$ (строчные) и $$...$$ (блочные).
  ЗАПРЕЩЕНО: \\( ... \\), \\[ ... \\], вложенные $$ внутри $$, кавычки внутри
  долларов, разрывы вида «$0 \\ ^\\circ$» — пиши компактно: $0^\\circ\\mathrm{C}$.
- НЕ оборачивай весь ответ в блок ```markdown ... ``` и НЕ добавляй заголовок
  «Официальное решение…» — его подставит система.
- НЕ дублируй заголовки задания.
- В конце: строка «Итоговый ответ: …» по смыслу разобранного решения
  (логичный итог из текста разбора, в привычном виде с числом/единицей при наличии).
- Не оценивай ученика и не пиши вступлений вроде «Вот исправленный текст».
- Верни ТОЛЬКО готовый Markdown разбора.
""".strip()


_OFFICIAL_HEADER_RE = re.compile(
    r"(?im)^\s*(?:#+\s*)?\*{0,2}\s*официальн\w*\s+решени\w*.*$"
)
_TASK_TITLE_RE = re.compile(
    r"(?im)^\s*(?:#+\s*)?\*{0,2}\s*задани\w*\s*№?\s*\d+.*$"
)
_FENCE_RE = re.compile(
    r"(?is)^\s*```(?:markdown|md|latex|tex)?\s*\n(.*?)\n```\s*$"
)
_INNER_FENCE_RE = re.compile(r"(?im)^\s*```(?:markdown|md|latex|tex)?\s*$")


def postprocess_polished_official_solution(
    text: str,
    *,
    variant: int | None = None,
    task_number: int | None = None,
) -> str:
    """Убирает дубли заголовков, markdown-ограды и чинит типичный LaTeX-мусор."""
    body = (text or "").strip()
    if not body:
        return ""

    # Снять внешнюю ограду ```markdown ... ```
    fenced = _FENCE_RE.match(body)
    if fenced:
        body = fenced.group(1).strip()

    # Убрать внутренние строки-ограды и хвостовой ```
    lines: list[str] = []
    for line in body.splitlines():
        if _INNER_FENCE_RE.match(line.strip()) or line.strip() == "```":
            continue
        lines.append(line)
    body = "\n".join(lines).strip()

    # Технические маркеры модели-редактора
    body = re.sub(
        r"(?im)^\s*(?:исправленный\s+текст(?:\s+решения)?|вот\s+исправленный\s+текст"
        r"|готовый\s+markdown\s+разбора)\s*:?\s*$",
        "",
        body,
    )
    body = re.sub(
        r"(?im)^\s*исправленный\s+текст(?:\s+решения)?\s*:\s*",
        "",
        body,
    )

    # Дубли «Официальное решение…» / «Задание №…»
    cleaned_lines: list[str] = []
    seen_official = False
    seen_task_title = False
    for line in body.splitlines():
        if _OFFICIAL_HEADER_RE.match(line.strip()):
            if seen_official:
                continue
            seen_official = True
            continue  # свой заголовок добавим ниже
        if _TASK_TITLE_RE.match(line.strip()):
            if seen_task_title:
                continue
            seen_task_title = True
            cleaned_lines.append(re.sub(r"\*+", "", line).strip())
            continue
        cleaned_lines.append(line)
    body = "\n".join(cleaned_lines).strip()

    # \( \) / \[ \] → $ / $$
    body = re.sub(r"\\\((.+?)\\\)", r"$\1$", body, flags=re.DOTALL)
    body = re.sub(r"\\\[(.+?)\\\]", r"$$\1$$", body, flags=re.DOTALL)

    # Задвоенные кавычки и «умные» кавычки вокруг формул
    body = body.replace('""', '"').replace("''", "'")
    body = body.replace("««", "«").replace("»»", "»")
    body = re.sub(r'"\s*\$', "$", body)
    body = re.sub(r'\$\s*"', "$", body)
    body = re.sub(r"«\s*\$", "$", body)
    body = re.sub(r"\$\s*»", "$", body)

    # Лишние пробелы / ложный backslash перед ^ внутри $...$
    def _compact_inline_math(match: re.Match[str]) -> str:
        inner = match.group(1)
        inner = re.sub(r"\\\s+\^", r"^", inner)  # "\ ^" → "^"
        inner = re.sub(r"\s+\^", r"^", inner)  # " ^" → "^"
        inner = re.sub(r"\{\s+", "{", inner)
        inner = re.sub(r"\s+\}", "}", inner)
        inner = re.sub(r"\s{2,}", " ", inner).strip()
        return f"${inner}$"

    body = re.sub(r"(?<!\$)\$(?!\$)(.+?)(?<!\$)\$(?!\$)", _compact_inline_math, body)

    # Склейка разорванных блочных $$ ... $$ с пустыми строками внутри
    def _compact_block_math(match: re.Match[str]) -> str:
        inner = match.group(1).strip()
        inner = re.sub(r"\n{2,}", "\n", inner)
        return f"$$\n{inner}\n$$"

    body = re.sub(r"\$\$(.+?)\$\$", _compact_block_math, body, flags=re.DOTALL)

    # Убрать случайные $$$ / $$$$
    body = re.sub(r"\${3,}", "$$", body)

    # Пустые строки: не больше двух подряд
    body = re.sub(r"\n{3,}", "\n\n", body).strip()

    header_bits = ["**Официальное решение**"]
    details: list[str] = []
    if variant is not None:
        details.append(f"вариант {variant}")
    if task_number is not None:
        details.append(f"задание №{task_number}")
    if details:
        header_bits.append(f"(Демидова 2025, {', '.join(details)})")
    header = " ".join(header_bits)

    if not body.lower().startswith("**официальное"):
        body = f"{header}\n\n{body}"
    return body.strip()


def polish_official_ocr_solution(
    raw_ocr_text: str,
    *,
    variant: int | None = None,
    task_number: int | None = None,
    temperature: float = 0.1,
) -> str:
    """Нормализует сырой OCR официального решения в читаемый Markdown."""
    raw = (raw_ocr_text or "").strip()
    if not raw:
        return ""

    meta_bits = []
    if variant is not None:
        meta_bits.append(f"вариант {variant}")
    if task_number is not None:
        meta_bits.append(f"задание №{task_number}")
    meta = (", ".join(meta_bits) + "\n\n") if meta_bits else ""

    user_content = (
        f"{meta}"
        "Сырой OCR официального решения:\n\n"
        f"{raw}"
    )
    polished = _chat_completion(
        system_prompt=OFFICIAL_OCR_POLISH_SYSTEM_PROMPT,
        user_content=user_content,
        temperature=temperature,
    )
    return postprocess_polished_official_solution(
        polished,
        variant=variant,
        task_number=task_number,
    )


def _strip_leading_verdict(text: str) -> str:
    lines = text.splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)

    if not lines:
        return text

    first_line = lines[0].strip()
    if first_line.startswith(("✅", "❌", "ℹ️")):
        lines.pop(0)
        while lines and not lines[0].strip():
            lines.pop(0)

    return "\n".join(lines).strip()


def ensure_final_answer_block(body: str, reference_answer: str) -> str:
    """Подставляет в разбор эталонный итог из БД (для части 1 / согласования).

    Для части 2 с Self-Consistency Check этот метод НЕ должен «затирать»
    противоречие молча: вызывайте только если итог модели уже согласован с ключом
    или для заданий части 1.
    """
    display = _display_reference(reference_answer)
    if not display:
        return body

    replacement = f"Итоговый ответ: {display}"
    lines = (body or "").splitlines()
    for index, line in enumerate(lines):
        if not re.match(
            r"^\s*(?:#+\s*)?[«\"'*]*Итоговый ответ[»\"'*]*\s*:?",
            line,
            flags=re.IGNORECASE,
        ):
            continue
        inline = re.sub(
            r"^\s*(?:#+\s*)?[«\"'*]*Итоговый ответ[»\"'*]*\s*:?\s*",
            "",
            line,
            flags=re.IGNORECASE,
        ).strip()
        lines[index] = replacement
        # Ответ модели на следующей строке после голого заголовка.
        if not inline and index + 1 < len(lines) and lines[index + 1].strip():
            lines.pop(index + 1)
        return "\n".join(lines).strip()

    text = body or ""
    return f"{text.rstrip()}\n\n{replacement}".strip()


def _maybe_sync_final_answer(
    body: str,
    reference_answer: str | None,
    *,
    mode: SolutionMode,
    force: bool = False,
) -> str:
    """Синхронизация блока «Итоговый ответ» с ключом.

    Часть 2: синхронизируем только если итог модели уже согласуется с ключом
    после Self-Correction (формулы и финал не должны расходиться).
    Нельзя «затирать» финал ключом при несогласованном теле решения.
    Часть 1 / force: прежнее поведение — подставить ключ.
    """
    reference = (reference_answer or "").strip()
    if not reference:
        return body

    if force or not _is_part2_mode(mode):
        return ensure_final_answer_block(body, reference)

    model_answer = extract_final_answer(body)
    if model_answer and answers_match(model_answer, reference):
        return ensure_final_answer_block(body, reference)
    return body


def generate_solution_body(
    task_text: str,
    topic_name: str,
    *,
    reference_answer: str | None = None,
    mode: SolutionMode | None = None,
    exam_part: int | None = None,
    subject: TaskSubject | str | None = None,
    temperature: float = 0.2,
    sync_final_answer: bool = False,
) -> str:
    resolved_mode = mode or resolve_solution_mode(
        reference_answer,
        exam_part=exam_part,
        subject=subject,
    )
    include_images = mode_allows_images(resolved_mode)
    normalized = normalize_task_content_for_llm(task_text)
    prepared_text, image_data_urls = prepare_task_text_for_prompt(
        normalized,
        include_images=include_images,
    )
    prompt_text = _build_user_prompt(
        prepared_text,
        topic_name,
        mode=resolved_mode,
        reference_answer=reference_answer,
    )
    system_prompt = _system_prompt_for_mode(resolved_mode)

    try:
        if include_images and image_data_urls:
            try:
                solution_text = _chat_completion(
                    system_prompt=system_prompt,
                    user_content=_build_user_message_content(
                        prompt_text, image_data_urls
                    ),
                    temperature=temperature,
                )
            except Exception as vision_exc:
                # Официальный DeepSeek может быть text-only — откат к тексту.
                logger.warning(
                    "Vision request failed (%s); falling back to text-only prompt",
                    vision_exc,
                )
                solution_text = _chat_completion(
                    system_prompt=system_prompt,
                    user_content=prompt_text,
                    temperature=temperature,
                )
        else:
            solution_text = _chat_completion(
                system_prompt=system_prompt,
                user_content=prompt_text,
                temperature=temperature,
            )
    except LLMNotConfiguredError:
        raise
    except LLMServiceError:
        raise
    except Exception as exc:
        logger.exception("DeepSeek API request failed: %s", exc)
        raise LLMServiceError(f"DeepSeek API error: {exc}") from exc

    body = _strip_leading_verdict(solution_text)

    # Часть 2: ключ появляется только на этапе Self-Consistency Check.
    if (
        _is_part2_mode(resolved_mode)
        and (reference_answer or "").strip()
    ):
        body = apply_self_consistency_check(
            draft_solution=body,
            task_text=prepared_text,
            topic_name=topic_name,
            expected_answer=reference_answer or "",
            temperature=min(temperature, 0.15),
        )

    if sync_final_answer and (reference_answer or "").strip():
        body = _maybe_sync_final_answer(
            body,
            reference_answer,
            mode=resolved_mode,
            force=not _is_part2_mode(resolved_mode),
        )
    return body


def generate_task_solution(
    task_text: str,
    topic_name: str,
    student_answer: str,
    reference_answer: str | None,
    *,
    exam_part: int | None = None,
    subject: TaskSubject | str | None = None,
    mode: SolutionMode | None = None,
) -> GeneratedSolution:
    db_reference = (reference_answer or "").strip() or None
    resolved_mode = mode or resolve_solution_mode(
        db_reference,
        exam_part=exam_part,
        subject=subject,
    )

    body = generate_solution_body(
        task_text,
        topic_name,
        reference_answer=db_reference,
        mode=resolved_mode,
        exam_part=exam_part,
        subject=subject,
        # Часть 1: синхронизируем итог с ключом.
        # Часть 2: Self-Consistency сам оформляет финал; sync только если X≈Y.
        sync_final_answer=True,
    )

    # Для проверки ответа ученика используем ключ из БД; иначе — итог модели.
    effective_reference = db_reference
    if not effective_reference:
        effective_reference = extract_final_answer(body)

    is_correct = evaluate_student_answer(student_answer, effective_reference)
    display_correct = effective_reference or "неизвестен"
    verdict_line = build_verdict_line(is_correct, student_answer, display_correct)
    text = f"{verdict_line}\n\n{body}" if body else verdict_line

    return GeneratedSolution(
        text=text,
        is_correct=is_correct,
        reference_answer=effective_reference,
    )
