"""Коррекция текстов задач по методу «Золотого эталона» (сравнение с PDF сборника).

ИИ получает ДВА текста — эталон из PDF и текущий JSON — и правит в JSON
ТОЛЬКО числа/величины, расходящиеся с PDF, не трогая LaTeX/Markdown/картинки.
"""

from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Добавляем корень проекта в PYTHONPATH.
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
sys.path.append(project_root)

from dotenv import load_dotenv

load_dotenv(os.path.join(project_root, ".env"))

from services.llm import (  # noqa: E402
    LLMNotConfiguredError,
    LLMServiceError,
    _build_user_message_content,
    _chat_completion,
    encode_image_data_url,
)
from database import BookTask, BookTaskSolution, SessionLocal  # noqa: E402
from parsers.book_parser import (  # noqa: E402
    BOOK_MEDIA_DIR,
    BOOK_MEDIA_URL_PREFIX,
    embed_images,
    import_book_file,
    normalize_vectors_in_text,
    task_text_to_content,
    validate_book_meta,
)

os.chdir(project_root)

BOOKS_DIRS = [
    os.path.join(project_root, "books"),
    os.path.join(project_root, "data", "books"),
]

PDF_SEARCH_DIRS = [
    Path(project_root) / "data" / "books",
    Path(project_root) / "books",
    Path(project_root).parent / "books",
    Path("/media/m/1AA0991DA0990085/tutor/books"),
]

CROP_CACHE_DIR = Path(project_root) / "data" / "books" / ".crop_cache"
OCR_GOLD_CACHE_DIR = Path(project_root) / "data" / "books" / ".ocr_cache" / "pdf_gold"

_SKIP_NAME_PREFIXES = (
    "ai_answer_",
    "answer_keys_",
    "answers_",
    ".",
)
_SKIP_NAME_SUBSTRINGS = (
    "checkpoint",
    "mismatch",
    "false_positive",
    "real_errors",
    "still_wrong",
    "fixed.json",
    "physics_",
)
_VARIANT_FILE_RE = re.compile(
    r"^(demidova|yashchenko)_(\d{4})_v(\d+)(?:_v(\d+))?\.json$",
    re.IGNORECASE,
)

# Минимальная длина «осмысленного» текста страницы PDF (иначе — скан → OCR).
_MIN_PDF_TEXT_CHARS = 80
_MARKUP_MARKERS_RE = re.compile(
    r"(\$\$?|\\\(|\\\)|\\\[|\\\]|!\[[^\]]*\]\([^)]+\)|</?(?:img|br|p|div)\b)",
    re.IGNORECASE,
)

CORRECTION_SYSTEM_PROMPT = """Ты — аккуратный редактор условий задач ЕГЭ.

Тебе даны ДВА текста одной и той же задачи:
1) ЭТАЛОН ИЗ PDF — текст, извлечённый из официального сборника (источник истины по числам и величинам).
   Если приложена картинка фрагмента страницы PDF — она главный эталон: при конфликте OCR-текста
   и картинки верь КАРТИНКЕ.
2) ТЕКУЩИЙ JSON — текст после парсинга: в нём уже есть правильная разметка
   (Markdown, LaTeX `$...$` / `\\(...\\)`, ссылки на картинки, переносы, нумерация пунктов).

Твоя задача:
- Взять ТЕКУЩИЙ JSON как основу.
- Исправить ТОЛЬКО те места, где числа, единицы или физические величины
  НЕ совпадают с эталоном PDF (съехавшие цифры, буквы-заглушки вместо чисел из книги,
  лишние выдуманные числа, которых нет в эталоне).
- Если в эталоне стоит буква/символ (например масса m, угол α, скорость v₀) — в JSON
  тоже должна остаться эта буква/символ в LaTeX, а не придуманное число.
- Если в эталоне конкретное число (например «5 кг», «1 с») — в JSON должно быть то же число.

ОСОБОЕ ВНИМАНИЕ — верхние и нижние индексы в формулах:
- изотопы и массовые/зарядовые числа: $^{A}_{Z}\\mathrm{X}$, $_{Z}^{A}\\text{Th}$, $^{234}_{90}Th$ и т.п.;
- OCR часто путает похожие цифры в индексах (4↔6, 3↔8, 0↔6, 1↔7);
- для ядерных задач сверяй массовое число A и заряд Z по эталону/картинке ПОЦИФРОВО,
  не «на глаз» и не по памяти типичных изотопов;
- если в эталоне/на рисунке явно 234, а в JSON стоит 236 (или наоборот) — ОБЯЗАТЕЛЬНО исправь.

КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО:
- удалять или ломать теги/разметку LaTeX, Markdown, HTML и ссылки на изображения;
- переписывать условие «с нуля» или менять формулировки «для красоты»;
- добавлять решения, ответы, комментарии, кавычки-обёртки.

Если расхождений по числам/величинам нет — верни ТЕКУЩИЙ JSON БЕЗ ИЗМЕНЕНИЙ.

Верни ТОЛЬКО итоговый текст условия (исправленный JSON-текст или исходный).
"""

CORRECTION_PROMPT = """Сверь два текста ОДНОЙ И ТОЙ ЖЕ задачи ЕГЭ №{task_number}.

Важно: эталон и JSON относятся строго к задаче с номером {task_number}.
Не подставляй текст соседней задачи и не смешивай условия разных номеров.

Особо проверь верхние/нижние индексы (изотопы, массовые числа A, заряды Z):
OCR часто путает 4 и 6 — сверяй каждую цифру индекса с эталоном PDF.

=== ЭТАЛОН ИЗ PDF (задача №{task_number}) ===
{pdf_text}

=== ТЕКУЩИЙ JSON (задача №{task_number}) ===
{json_text}

Исправь в «ТЕКУЩИЙ JSON» только числа и величины, которые расходятся с эталоном PDF
(при наличии картинки страницы — ориентируйся на неё).
Сохрани всю разметку JSON-текста. Верни только итоговый текст условия задачи №{task_number}.
"""

REWRITE_SYSTEM_PROMPT = """Ты — редактор условий задач ЕГЭ по физике.

Текущий JSON содержит ДРУГУЮ задачу (не тот сюжет), а эталон PDF — правильный текст
из официального сборника (возможно с ошибками OCR).

Задача:
- Восстанови чистое условие задачи №{task_number} строго по эталону PDF.
- Используй корректный русский язык и LaTeX ($...$) для формул и чисел.
- Сохрани ссылки на рисунки из JSON, если они есть (![...](...)).
- Не добавляй решение, ответ, комментарии и кавычки-обёртки.
- Верни ТОЛЬКО текст условия.
"""

REWRITE_PROMPT = """Задача №{task_number}: в JSON сейчас чужой/перепутанный текст.
Перепиши условие по эталону из PDF сборника.

=== ЭТАЛОН ИЗ PDF (задача №{task_number}) ===
{pdf_text}

=== ТЕКУЩИЙ JSON (испорченный, только для сохранения ![]() если есть) ===
{json_text}

Верни только исправленный текст условия задачи №{task_number}.
"""

# Проверенные по кропам PDF тексты Demidova 2026 v11 (задачи 20–25).
# Используются как надёжный fallback, если LLM не восстановил сюжет.
PDF_GOLD_FALLBACK_TEXTS: dict[tuple[str, int, int, int], str] = {
    ("demidova", 2026, 11, 20): (
        "Необходимо экспериментально обнаружить зависимость силы тока, "
        "протекающего в цепи, от ЭДС источника тока. Какие две схемы следует "
        "использовать для проведения такого исследования? Амперметры во всех "
        "цепях одинаковые.\n\n"
        "1) источник $3\\mathcal{E}$, $r$; резистор $4R$\n"
        "2) источник $2\\mathcal{E}$, $2r$; резистор $R$\n"
        "3) источник $\\mathcal{E}$, $r$; резистор $2R$\n"
        "4) источник $3\\mathcal{E}$, $2r$; резистор $4R$\n"
        "5) источник $\\mathcal{E}$, $2r$; резистор $R$\n\n"
        "Запишите в ответ номера выбранных схем."
    ),
    ("demidova", 2026, 11, 21): (
        "Горизонтальный сосуд разделён на две части подвижным поршнем, который "
        "может свободно перемещаться без трения. Правая часть сосуда заполнена "
        "воздухом и герметично закрыта пробкой, левая часть сосуда открыта. "
        "Поршень соединён пружиной с левой стенкой сосуда. Первоначально поршень "
        "находится в равновесии, а пружина сжата. В недеформированном состоянии "
        "длина пружины больше, чем показанная на рисунке, но меньше, чем длина "
        "сосуда. Опишите, куда сместится поршень, если из правой части сосуда "
        "вынуть пробку. Температуру воздуха считать постоянной. Ответ поясните, "
        "указав, какие физические явления и закономерности Вы использовали для "
        "объяснения."
    ),
    ("demidova", 2026, 11, 22): (
        "Деревянная линейка длиной $l = 90$ см выдвинута за край стола на "
        "$1/4$ часть своей длины. При этом она не опрокидывается, если на её "
        "правом конце лежит груз массой не более $100$ г (см. рисунок). Груз "
        "какой максимальной массы можно положить на правый конец линейки, чтобы "
        "она не перевернулась в случае, когда она выдвинута за край стола на "
        "$1/3$ часть своей длины?"
    ),
    ("demidova", 2026, 11, 23): (
        "Положительно заряженная частица массой $m = 1{,}6 \\cdot 10^{-25}$ кг "
        "и зарядом $q = 8 \\cdot 10^{-19}$ Кл движется по окружности "
        "перпендикулярно линиям индукции однородного магнитного поля. Модуль "
        "магнитной индукции $B = 0{,}5$ Тл. Найдите угловую скорость обращения "
        "частицы. Релятивистскими эффектами пренебречь."
    ),
    ("demidova", 2026, 11, 24): (
        "Идеальный одноатомный газ в количестве $1$ моль на участке $1$–$2$ "
        "изотермически сжали. На участке $2$–$3$ газ изохорно нагрели, повысив "
        "его давление в $2{,}4$ раза (см. рисунок). Какова температура газа в "
        "состоянии $1$, если на участке $2$–$3$ газ получил количество теплоты, "
        "равное $6{,}1$ кДж?"
    ),
    ("demidova", 2026, 11, 25): (
        "До замыкания ключа $K$ в электрической цепи, изображённой на схеме "
        "(см. рисунок), идеальный вольтметр $V$ показывал напряжение $9$ В. "
        "После замыкания ключа идеальный амперметр $A$ показывает силу тока "
        "$0{,}4$ А. Каково внутреннее сопротивление источника тока? "
        "Сопротивления резисторов указаны на рисунке."
    ),
}

# Ожидаемые маркеры сюжета PDF для проверки результата.
PDF_TOPIC_NEEDLES: dict[int, tuple[str, ...]] = {
    20: ("ЭДС", "схем", "Амперметр"),
    21: ("поршн", "пружин", "пробк"),
    22: ("линейк", "стола", "1/4"),
    23: ("частиц", "магнит", "угловую"),
    24: ("изотерм", "изохорн", "6,1", "6{,}1"),
    25: ("ключ", "вольтметр", "амперметр"),
}


# Тестовый режим: один файл варианта.
TEST_MODE = False
TEST_ONLY_BASENAME = "demidova_2026_v11.json"
TEST_ONLY_PREFIX = "demidova_2026_v11"
# Если задано — обрабатываем только эти номера задач (отладка).
# Для массового прогона ОБЯЗАТЕЛЬНО None.
TEST_ONLY_TASK_NUMBERS: set[int] | None = None
# Для этих номеров печатаем полный эталон PDF перед вызовом модели.
# На массовом прогоне держим пустым — иначе лог раздувается.
DEBUG_LOG_ETALON_TASK_NUMBERS: set[int] = set()

# Массовый прогон: только физика (Демидова), только одиночные файлы вариантов
# (без пакетов demidova_2026_v7_v16.json и т.п.).
PHYSICS_AUTHORS_ONLY: set[str] | None = {"demidova"}
SINGLE_VARIANT_FILES_ONLY = True
# Только эти годы (None = все).
YEARS_ONLY: set[int] | None = {2025}
# Только эти номера вариантов (None = все одиночные файлы после прочих фильтров).
# Интерактивный прогон 2025: начинаем с v1 (как с 2026). Меняйте множество по ходу.
VARIANTS_ONLY: set[int] | None = {7}

# Бэкапы перед запуском.
CREATE_PRE_RUN_BACKUPS = True
DB_BACKUP_NAME = "bot.db.bak"
BOOKS_BACKUP_DIRNAME = "books.bak"
BACKUP_STAMP_DIR = Path(project_root) / "backups"

# Human-in-the-loop: не писать правки без подтверждения в терминале.
# Полное совпадение с PDF и так проходит без вопросов.
# Если stdin не TTY (агент/пайп) — правки авто-применяются с пометкой [AUTO],
# чтобы массовый прогон не пропускал все изменения молча.
INTERACTIVE_CONFIRM = True
# После прогона вызвать import_books для тех же author/year.
RUN_IMPORT_AFTER = True

# Если JSON и PDF — разные задачи (сюжет), переписать условие по эталону PDF.
FORCE_REWRITE_ON_TOPIC_MISMATCH = True

_OCR_READER = None
# DeepSeek chat — text-only; vision-кроп оставляем на диске, в API не шлём.
USE_PDF_CROP_VISION = False

# Вторая половина варианта (ч.1 №20 + ч.2 №21–25): плотная вёрстка,
# якоря легко «съезжают» на соседний блок — нужны узкие y-полосы и text-fallback.
DENSE_ETALON_TASK_NUMBERS = frozenset(range(20, 26))  # 20..25
# Отступы кропа: обычные / для плотного блока.
_Y_PAD_BEFORE = 0.02
_Y_PAD_AFTER = 0.01
_Y_PAD_BEFORE_DENSE = 0.008
_Y_PAD_AFTER_DENSE = 0.004

# ANSI для diff в терминале.
_ANSI_RESET = "\033[0m"
_ANSI_RED = "\033[91m"
_ANSI_GREEN = "\033[92m"
_ANSI_YELLOW = "\033[93m"
_ANSI_DIM = "\033[2m"
_ANSI_BOLD = "\033[1m"


def log(message: str = "") -> None:
    """Печать в лог, устойчивая к битым Unicode/pipe."""
    try:
        print(message, flush=True)
    except Exception:
        try:
            sys.stdout.buffer.write(
                (message + "\n").encode("utf-8", errors="replace")
            )
            sys.stdout.buffer.flush()
        except Exception:
            pass


def _use_color() -> bool:
    return sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def _c(text: str, code: str) -> str:
    if not _use_color():
        return text
    return f"{code}{text}{_ANSI_RESET}"


def _tokenize_text(text: str) -> list[str]:
    """Токены с упором на числа/формулы для читаемого diff."""
    return re.findall(
        r"\$\$?[^$]+\$\$?"
        r"|\\\([^)]+\\\)"
        r"|\\\[[^\]]+\\\]"
        r"|\\[a-zA-Z]+(?:\{[^}]*\})*"
        r"|\d+(?:[.,]\d+)?(?:\s*[·*×]\s*10\s*\^\s*-?\d+)?"
        r"|[A-Za-zА-Яа-яЁё_\\]+"
        r"|\s+"
        r"|[^\s]",
        text,
    ) or [text]


_DIFF_LINE_MAX = 160
_DIFF_EQUAL_CONTEXT = 1
_DIFF_INLINE_KEEP = 36


def _clip_console(text: str, limit: int = _DIFF_LINE_MAX) -> str:
    text = text.replace("\t", " ")
    if len(text) <= limit:
        return text
    head = max(24, limit // 2 - 1)
    tail = max(24, limit - head - 1)
    return f"{text[:head]}…{text[-tail:]}"


def _extract_number_swaps(old: str, new: str) -> list[tuple[str, str]]:
    """Пары чисел/индексов, которые реально меняются между текстами."""
    import difflib

    old_t = _tokenize_text(old)
    new_t = _tokenize_text(new)
    sm = difflib.SequenceMatcher(a=old_t, b=new_t, autojunk=False)
    swaps: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != "replace":
            continue
        a_chunk = "".join(old_t[i1:i2])
        b_chunk = "".join(new_t[j1:j2])
        a_nums = re.findall(r"\d+(?:[.,]\d+)?", a_chunk)
        b_nums = re.findall(r"\d+(?:[.,]\d+)?", b_chunk)
        if not a_nums or not b_nums or a_nums == b_nums:
            continue
        pair = (",".join(a_nums), ",".join(b_nums))
        if pair in seen:
            continue
        seen.add(pair)
        swaps.append(pair)
    return swaps


def _format_inline_token_diff(old: str, new: str) -> list[str]:
    """Точечный diff внутри длинных строк: только изменившиеся куски."""
    import difflib

    old_t = _tokenize_text(old)
    new_t = _tokenize_text(new)
    sm = difflib.SequenceMatcher(a=old_t, b=new_t, autojunk=False)
    out: list[str] = []
    keep = _DIFF_INLINE_KEEP
    opcodes = sm.get_opcodes()

    for idx, (tag, i1, i2, j1, j2) in enumerate(opcodes):
        if tag == "equal":
            chunk = "".join(old_t[i1:i2])
            if not chunk:
                continue
            # Контекст только у границ изменений; середину схлопываем.
            prev_chg = idx > 0 and opcodes[idx - 1][0] != "equal"
            next_chg = idx + 1 < len(opcodes) and opcodes[idx + 1][0] != "equal"
            if len(chunk) <= keep:
                out.append(_c(f"  {_clip_console(chunk)}", _ANSI_DIM))
            elif prev_chg and next_chg:
                out.append(
                    _c(
                        f"  … ({len(chunk)} симв. без изменений) …",
                        _ANSI_DIM,
                    )
                )
            elif next_chg:
                out.append(_c(f"  …{_clip_console(chunk[-keep:])}", _ANSI_DIM))
            elif prev_chg:
                out.append(_c(f"  {_clip_console(chunk[:keep])}…", _ANSI_DIM))
            else:
                out.append(
                    _c(
                        f"  … ({len(chunk)} симв. без изменений) …",
                        _ANSI_DIM,
                    )
                )
            continue

        if tag in {"replace", "delete"}:
            chunk = "".join(old_t[i1:i2])
            if chunk:
                out.append(_c(f"- {_clip_console(chunk)}", _ANSI_RED))
        if tag in {"replace", "insert"}:
            chunk = "".join(new_t[j1:j2])
            if chunk:
                out.append(_c(f"+ {_clip_console(chunk)}", _ANSI_GREEN))
    return out


def format_side_by_side_diff(old: str, new: str) -> str:
    """Краткий diff: числа/индексы + только изменившиеся строки/фрагменты."""
    import difflib

    lines: list[str] = []
    number_swaps = _extract_number_swaps(old, new)
    if number_swaps:
        lines.append(_c("Числа/индексы:", _ANSI_YELLOW))
        for a, b in number_swaps:
            lines.append(f"  {_c(a, _ANSI_RED)} → {_c(b, _ANSI_GREEN)}")

    old_lines = old.splitlines() or [""]
    new_lines = new.splitlines() or [""]
    # Типичный текст задачи — одна (или почти одна) длинная строка.
    if len(old_lines) <= 2 and len(new_lines) <= 2:
        lines.append(_c("Diff (только изменения):", _ANSI_YELLOW))
        # Склеиваем в один поток, чтобы не дублировать мелкие переносы.
        inline = _format_inline_token_diff(
            "\n".join(old_lines).strip(),
            "\n".join(new_lines).strip(),
        )
        lines.extend(inline or [_c("  (видимых отличий нет)", _ANSI_DIM)])
        return "\n".join(lines)

    sm = difflib.SequenceMatcher(a=old_lines, b=new_lines, autojunk=False)
    opcodes = sm.get_opcodes()
    has_change = any(tag != "equal" for tag, *_ in opcodes)
    lines.append(_c("Diff (только изменения):", _ANSI_YELLOW))
    if not has_change:
        lines.append(_c("  (строки совпадают)", _ANSI_DIM))
        return "\n".join(lines)

    ctx = _DIFF_EQUAL_CONTEXT
    for tag, i1, i2, j1, j2 in opcodes:
        if tag == "equal":
            n = i2 - i1
            if n <= ctx * 2:
                for line in old_lines[i1:i2]:
                    lines.append(_c(f"  {_clip_console(line)}", _ANSI_DIM))
            else:
                for line in old_lines[i1 : i1 + ctx]:
                    lines.append(_c(f"  {_clip_console(line)}", _ANSI_DIM))
                hidden = n - 2 * ctx
                lines.append(
                    _c(
                        f"  … ({hidden} одинаковых строк скрыто) …",
                        _ANSI_DIM,
                    )
                )
                for line in old_lines[i2 - ctx : i2]:
                    lines.append(_c(f"  {_clip_console(line)}", _ANSI_DIM))
            continue

        # Похожие длинные строки — точечный фрагментный diff, не полотно.
        if (
            tag == "replace"
            and (i2 - i1) == 1
            and (j2 - j1) == 1
        ):
            a_line, b_line = old_lines[i1], new_lines[j1]
            ratio = difflib.SequenceMatcher(a=a_line, b=b_line).ratio()
            if ratio >= 0.45 or max(len(a_line), len(b_line)) > 80:
                lines.extend(_format_inline_token_diff(a_line, b_line))
                continue

        if tag in {"replace", "delete"}:
            for line in old_lines[i1:i2]:
                lines.append(_c(f"- {_clip_console(line)}", _ANSI_RED))
        if tag in {"replace", "insert"}:
            for line in new_lines[j1:j2]:
                lines.append(_c(f"+ {_clip_console(line)}", _ANSI_GREEN))

    return "\n".join(lines)


def _editor_candidates() -> list[list[str]]:
    """Команды редактора: Cursor → VS Code → $VISUAL/$EDITOR."""
    cmds: list[list[str]] = []
    custom = (os.environ.get("CURSOR_EDITOR") or "").strip()
    if custom:
        cmds.append(custom.split())
    for binary in ("cursor", "code"):
        path = shutil.which(binary)
        if path:
            cmds.append([path, "-w"])
    for env_key in ("VISUAL", "EDITOR"):
        val = (os.environ.get(env_key) or "").strip()
        if val:
            cmds.append(val.split())
    return cmds


def _launch_editor(path: Path) -> bool:
    """Открыть файл и дождаться закрытия вкладки/процесса. True если ок."""
    last_err: str | None = None
    for base in _editor_candidates():
        cmd = [*base, str(path)]
        try:
            log(_c(f"     редактор: {' '.join(cmd)}", _ANSI_DIM))
            proc = subprocess.run(cmd, check=False)
            if proc.returncode == 0:
                return True
            last_err = f"код {proc.returncode}: {' '.join(cmd)}"
        except FileNotFoundError as exc:
            last_err = str(exc)
            continue
        except OSError as exc:
            last_err = str(exc)
            continue
    if last_err:
        log(_c(f"     не удалось запустить редактор ({last_err})", _ANSI_YELLOW))
    return False


def _read_multiline_edit(
    default_text: str,
    *,
    variant_number: int = 0,
    task_number: int = 0,
) -> str | None:
    """Правка во временном файле через Cursor (fallback — Enter после ручного save)."""
    suffix = f"_v{variant_number}_t{task_number}.md"
    tmp_path: Path | None = None
    try:
        fd, name = tempfile.mkstemp(
            prefix="fix_ai_edit_",
            suffix=suffix,
            text=True,
        )
        tmp_path = Path(name)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(default_text)
            if default_text and not default_text.endswith("\n"):
                fh.write("\n")

        log(
            _c(
                f"Редактирование в Cursor: сохраните файл и закройте вкладку "
                f"(или просто сохраните и нажмите Enter здесь).",
                _ANSI_YELLOW,
            )
        )
        log(_c(f"     файл: {tmp_path}", _ANSI_DIM))

        opened = _launch_editor(tmp_path)
        if not opened:
            try:
                input(
                    "Отредактируйте файл в Cursor, сохраните и нажмите Enter "
                    "(или Ctrl+C для отмены): "
                )
            except (EOFError, KeyboardInterrupt):
                log("\n     отмена редактирования")
                return None

        edited = tmp_path.read_text(encoding="utf-8").strip()
        if not edited:
            log("     пустой файл — отмена")
            return None
        return edited
    except KeyboardInterrupt:
        log("\n     отмена редактирования")
        return None
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


def prompt_user_decision(
    *,
    variant_number: int,
    task_number: int,
    old_text: str,
    proposed_text: str,
    pdf_preview: str = "",
) -> tuple[str, str | None]:
    """Интерактив: y / n / e.

    Returns: (action, text_or_none) где action in {'y','n'} и при 'y' — итоговый текст.
    Полное совпадение с PDF сюда не попадает (отсекается раньше).
    """
    if not INTERACTIVE_CONFIRM:
        return "y", proposed_text

    if not sys.stdin.isatty():
        log(
            "     [AUTO] stdin не TTY — применяю правку без запроса "
            f"(v{variant_number} t{task_number}). "
            "Для ручного y/n/e запустите в интерактивном терминале."
        )
        return "y", proposed_text

    current = proposed_text
    while True:
        log("")
        log(
            _c(
                f"═══ Вариант {variant_number} · Задача №{task_number} ═══",
                _ANSI_BOLD,
            )
        )
        if pdf_preview:
            preview = pdf_preview.strip().replace("\n", " ")
            if len(preview) > 140:
                preview = preview[:140] + "…"
            log(_c(f"PDF: {preview}", _ANSI_DIM))
        log(format_side_by_side_diff(old_text, current))
        log("")
        try:
            raw = input(
                "Применить правку? [y] да / [n] нет / [e] редактировать в Cursor: "
            ).strip().lower()
        except (EOFError, KeyboardInterrupt):
            log("\n     пропуск (прервано)")
            return "n", None

        if raw in {"y", "yes", "д", "да"}:
            return "y", current
        if raw in {"n", "no", "н", "нет", "s", "skip"}:
            return "n", None
        if raw in {"e", "edit", "р", "правка"}:
            edited = _read_multiline_edit(
                current,
                variant_number=variant_number,
                task_number=task_number,
            )
            if edited is None:
                continue
            if edited == old_text.strip():
                log("     текст совпал с исходным — считаем пропуском")
                return "n", None
            current = edited
            log("     черновик обновлён из редактора; подтвердите ещё раз")
            continue
        log("     введите y, n или e")


def confirm_file_write(change_count: int, file_path: str) -> bool:
    """Финальное подтверждение перед записью JSON и SQLite."""
    if not INTERACTIVE_CONFIRM:
        return True
    if not sys.stdin.isatty():
        log(
            f"     [AUTO] нет TTY — записываю {change_count} правок в "
            f"{os.path.basename(file_path)} и SQLite"
        )
        return True
    log("")
    log(
        _c(
            f"Записать {change_count} подтверждённых правок в "
            f"{os.path.basename(file_path)} и SQLite?",
            _ANSI_YELLOW,
        )
    )
    try:
        raw = input("[y] записать / [n] не сохранять этот файл: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        log("\n     запись отменена")
        return False
    return raw in {"y", "yes", "д", "да"}


def create_pre_run_backups() -> None:
    """Копии bot.db → bot.db.bak и books/ → books.bak (+ штамп в backups/)."""
    if not CREATE_PRE_RUN_BACKUPS:
        log("  → бэкапы отключены (CREATE_PRE_RUN_BACKUPS=False)")
        return

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    stamp_root = BACKUP_STAMP_DIR / f"pre_fix_ai_{stamp}"
    stamp_root.mkdir(parents=True, exist_ok=True)

    db_path = Path(project_root) / "bot.db"
    db_bak = Path(project_root) / DB_BACKUP_NAME
    if db_path.exists():
        shutil.copy2(db_path, db_bak)
        shutil.copy2(db_path, stamp_root / "bot.db")
        log(f"  → бэкап БД: {db_bak} ({db_bak.stat().st_size} байт)")
    else:
        log(f"  → предупреждение: {db_path} не найден, бэкап БД пропущен")

    books_dir = Path(project_root) / "books"
    books_bak = Path(project_root) / BOOKS_BACKUP_DIRNAME
    if books_dir.is_dir():
        if books_bak.exists():
            shutil.rmtree(books_bak)
        shutil.copytree(
            books_dir,
            books_bak,
            ignore=shutil.ignore_patterns("*.tmp", "__pycache__"),
        )
        # Компактная копия JSON в штамп (без дублирования всей статики).
        stamp_books = stamp_root / "books_json"
        stamp_books.mkdir(parents=True, exist_ok=True)
        copied = 0
        for json_path in books_dir.glob("*.json"):
            shutil.copy2(json_path, stamp_books / json_path.name)
            copied += 1
        log(
            f"  → бэкап books/: {books_bak} "
            f"+ {copied} JSON в {stamp_books}"
        )
    else:
        log(f"  → предупреждение: {books_dir} не найден, бэкап книг пропущен")

    log(f"  → штамп бэкапа: {stamp_root}")


def ask_llm(
    prompt: str,
    image_path: str | Path | None = None,
    *,
    system_prompt: str | None = None,
) -> str:
    """Обёртка над services.llm._chat_completion (опционально — кроп PDF)."""
    system = system_prompt or CORRECTION_SYSTEM_PROMPT
    image_urls: list[str] = []
    if USE_PDF_CROP_VISION and image_path:
        data_url = encode_image_data_url(Path(image_path))
        if data_url:
            image_urls.append(data_url)

    if image_urls:
        try:
            return _chat_completion(
                system_prompt=system,
                user_content=_build_user_message_content(prompt, image_urls),
                temperature=0.0,
            )
        except Exception as vision_exc:
            print(
                f"     vision недоступен ({vision_exc}); "
                f"продолжаем только с OCR-текстом эталона"
            )

    return _chat_completion(
        system_prompt=system,
        user_content=prompt,
        temperature=0.0,
    )


def build_correction_prompt(
    *,
    pdf_text: str,
    json_text: str,
    task_number: int,
) -> str:
    """Безопасная подстановка без str.format (ломается на LaTeX {})."""
    return (
        CORRECTION_PROMPT.replace("{task_number}", str(task_number))
        .replace("{pdf_text}", pdf_text)
        .replace("{json_text}", json_text)
    )


def build_rewrite_prompt(
    *,
    pdf_text: str,
    json_text: str,
    task_number: int,
) -> str:
    return (
        REWRITE_PROMPT.replace("{task_number}", str(task_number))
        .replace("{pdf_text}", pdf_text)
        .replace("{json_text}", json_text)
    )


def topic_mismatch(pdf_text: str, json_text: str) -> bool:
    """True, если JSON и PDF описывают разные задачи (сюжет не пересекается)."""
    pdf_w = _word_set(pdf_text)
    json_w = _word_set(json_text)
    if not pdf_w or not json_w:
        return True
    overlap = len(pdf_w & json_w) / max(1, min(len(pdf_w), len(json_w)))
    return overlap < 0.22


def text_matches_pdf_topic(text: str, task_number: int, pdf_text: str) -> bool:
    needles = PDF_TOPIC_NEEDLES.get(int(task_number)) or ()
    low = (text or "").lower()
    if needles and not any(n.lower() in low for n in needles):
        # запасной критерий — пересечение с OCR эталона
        return not topic_mismatch(pdf_text, text)
    if needles:
        return True
    return not topic_mismatch(pdf_text, text)


def merge_image_markdown(original: str, new_text: str) -> str:
    """Переносит ![...](...) из старого JSON, если в новом тексте их нет."""
    imgs = re.findall(r"!\[[^\]]*\]\([^)]+\)", original or "")
    if not imgs:
        return new_text
    if any(img in new_text for img in imgs):
        return new_text
    return (new_text.rstrip() + "\n\n" + "\n".join(imgs)).strip()


def resolve_gold_fallback(
    *,
    author: str,
    year: int,
    variant: int,
    task_number: int,
) -> str | None:
    return PDF_GOLD_FALLBACK_TEXTS.get(
        (author.lower(), int(year), int(variant), int(task_number))
    )


def is_variant_tasks_file(file_path: str) -> bool:
    name = os.path.basename(file_path)
    lower = name.lower()
    if not lower.endswith(".json"):
        return False
    if any(lower.startswith(prefix) for prefix in _SKIP_NAME_PREFIXES):
        return False
    if any(token in lower for token in _SKIP_NAME_SUBSTRINGS):
        return False
    parts = os.path.normpath(file_path).split(os.sep)
    if any(part.startswith(".") for part in parts):
        return False
    return bool(_VARIANT_FILE_RE.match(name))


def iter_variant_json_files(books_dirs: list[str] | None = None) -> list[str]:
    dirs = books_dirs or BOOKS_DIRS
    found: list[str] = []
    seen: set[str] = set()
    for books_dir in dirs:
        if not os.path.isdir(books_dir):
            continue
        pattern = os.path.join(books_dir, "**", "*.json")
        for file_path in glob.glob(pattern, recursive=True):
            resolved = os.path.abspath(file_path)
            if resolved in seen:
                continue
            if not is_variant_tasks_file(resolved):
                continue
            seen.add(resolved)
            found.append(resolved)
    return sorted(found)


def parse_book_file_meta(file_path: str | Path) -> dict[str, Any] | None:
    match = _VARIANT_FILE_RE.match(Path(file_path).name)
    if not match:
        return None
    author, year, v_from, v_to = match.groups()
    return {
        "author": author.lower(),
        "year": int(year),
        "variant_from": int(v_from),
        "variant_to": int(v_to) if v_to else int(v_from),
    }


def resolve_existing_path(path: Path) -> Path | None:
    """Возвращает существующий путь, раскрывая symlink при возможности."""
    try:
        if path.is_symlink():
            target = path.resolve()
            if target.exists():
                return target
            # Битый symlink — ищем файл с тем же именем в PDF_SEARCH_DIRS.
            return None
        if path.exists():
            return path.resolve()
    except OSError:
        return None
    return None


def find_book_pdf(author: str, year: int) -> Path | None:
    """Ищет PDF сборника: demidova_2026.pdf и т.п."""
    candidates_names = [
        f"{author}_{year}.pdf",
        f"{author}_physics_{year}.pdf",
    ]
    # Ященко в файловой системе иногда как yashenko (одна «с»).
    if author == "yashchenko":
        candidates_names.extend(
            [
                f"yashenko_{year}.pdf",
                f"yashenko_physics_{year}.pdf",
            ]
        )

    tried: list[str] = []
    for directory in PDF_SEARCH_DIRS:
        for name in candidates_names:
            candidate = directory / name
            tried.append(str(candidate))
            resolved = resolve_existing_path(candidate)
            if resolved is not None:
                return resolved
            # Битый symlink с нужным именем — ищем тёзок в других папках.
            if candidate.is_symlink() or candidate.exists():
                continue

    # Последний шанс: любой demidova_2026.pdf под tutor/
    tutor_root = Path(project_root).parent
    for name in candidates_names:
        for hit in tutor_root.glob(f"**/{name}"):
            resolved = resolve_existing_path(hit)
            if resolved is not None:
                return resolved
    print(f"  → PDF не найден для {author} {year}. Искали: {tried[:6]}...")
    return None


def load_variant_anchors(author: str, year: int, variant: int) -> dict | None:
    """Якоря страниц задач из .crop_cache (если есть)."""
    patterns = [
        CROP_CACHE_DIR / f"anchors_{author}_{year}_v{variant}.json",
        CROP_CACHE_DIR / f"anchors_v{variant}.json",
    ]
    for path in patterns:
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:
                print(f"  → не удалось прочитать якоря {path}: {exc}")
    return None


def extract_text_with_pdfplumber(pdf_path: Path, page_index0: int) -> str:
    try:
        import pdfplumber
    except ImportError:
        return ""
    with pdfplumber.open(str(pdf_path)) as pdf:
        if page_index0 < 0 or page_index0 >= len(pdf.pages):
            return ""
        return (pdf.pages[page_index0].extract_text() or "").strip()


def extract_text_with_pypdf(pdf_path: Path, page_index0: int) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        return ""
    reader = PdfReader(str(pdf_path))
    if page_index0 < 0 or page_index0 >= len(reader.pages):
        return ""
    return (reader.pages[page_index0].extract_text() or "").strip()


def _get_ocr_reader():
    global _OCR_READER
    if _OCR_READER is None:
        import easyocr

        _OCR_READER = easyocr.Reader(["ru", "en"], gpu=False, verbose=False)
    return _OCR_READER


def render_pdf_page_region(
    pdf_path: Path,
    page_1based: int,
    y0: float = 0.0,
    y1: float = 1.0,
    *,
    cache_key: str | None = None,
) -> tuple[str, Path | None]:
    """OCR + PNG-кроп фрагмента страницы скана. Возвращает (текст, путь_к_png)."""
    OCR_GOLD_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    text_path = (
        OCR_GOLD_CACHE_DIR / f"{cache_key}.txt" if cache_key else None
    )
    png_path = (
        OCR_GOLD_CACHE_DIR / f"{cache_key}.png" if cache_key else None
    )

    if text_path and text_path.exists() and png_path and png_path.exists():
        return text_path.read_text(encoding="utf-8").strip(), png_path

    import fitz
    import numpy as np
    from PIL import Image

    doc = fitz.open(str(pdf_path))
    try:
        idx = page_1based - 1
        if idx < 0 or idx >= doc.page_count:
            return "", None
        page = doc.load_page(idx)
        pix = page.get_pixmap(matrix=fitz.Matrix(2.2, 2.2))
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        top = max(0, int(y0 * pix.height))
        bottom = min(pix.height, int(y1 * pix.height))
        if bottom <= top + 8:
            bottom = min(pix.height, top + max(80, pix.height // 8))
        crop = img.crop((0, top, pix.width, bottom))
        if png_path is not None:
            crop.save(png_path)
        reader = _get_ocr_reader()
        texts = reader.readtext(np.array(crop), detail=0, paragraph=True)
        result = "\n".join(t.strip() for t in texts if str(t).strip()).strip()
    finally:
        doc.close()

    if text_path is not None and result:
        text_path.write_text(result + "\n", encoding="utf-8")
    return result, png_path if png_path and png_path.exists() else None


def ocr_pdf_page_region(
    pdf_path: Path,
    page_1based: int,
    y0: float = 0.0,
    y1: float = 1.0,
    *,
    cache_key: str | None = None,
) -> str:
    text, _ = render_pdf_page_region(
        pdf_path, page_1based, y0, y1, cache_key=cache_key
    )
    return text


def extract_page_text(pdf_path: Path, page_1based: int) -> str:
    """Текст страницы: pdfplumber → pypdf → OCR при скане."""
    idx = page_1based - 1
    text = extract_text_with_pdfplumber(pdf_path, idx)
    if len(re.sub(r"\s+", "", text)) < _MIN_PDF_TEXT_CHARS:
        text = extract_text_with_pypdf(pdf_path, idx)
    if len(re.sub(r"\s+", "", text)) < _MIN_PDF_TEXT_CHARS:
        # Скан: кэш по странице.
        digest = hashlib.sha1(
            f"{pdf_path.resolve()}::{page_1based}".encode()
        ).hexdigest()[:12]
        text = ocr_pdf_page_region(
            pdf_path,
            page_1based,
            0.0,
            1.0,
            cache_key=f"page_{pdf_path.stem}_{page_1based}_{digest}",
        )
    return (text or "").strip()


def normalize_anchor_map(anchors: dict | None) -> dict[int, tuple[int, float]]:
    """anchors: task_number -> (page_1based, y_frac)."""
    raw = (anchors or {}).get("anchors") or {}
    result: dict[int, tuple[int, float]] = {}
    for key, value in raw.items():
        try:
            tnum = int(key)
            page_1based = int(value[0])
            y_frac = float(value[1])
        except (TypeError, ValueError, IndexError):
            continue
        result[tnum] = (page_1based, y_frac)
    return result


def find_next_anchor_spatially(
    anchor_map: dict[int, tuple[int, float]],
    task_number: int,
) -> tuple[int, int, float] | None:
    """Следующая задача на странице после task_number — по (page, y), не по index+1.

    Returns: (next_task_number, page_1based, y_frac) или None.
    """
    if task_number not in anchor_map:
        return None
    page, y = anchor_map[task_number]
    candidates: list[tuple[int, float, int]] = []
    for other_num, (other_page, other_y) in anchor_map.items():
        if other_num == task_number:
            continue
        if other_page > page or (other_page == page and other_y > y + 1e-9):
            candidates.append((other_page, other_y, other_num))
    if not candidates:
        return None
    candidates.sort()
    next_page, next_y, next_num = candidates[0]
    return next_num, next_page, next_y


def strip_leading_task_number(text: str, task_number: int) -> str:
    """Убирает ведущий номер задания из OCR ('20\\nТекст...' → 'Текст...').

    Только если номер стоит в самом начале текста. Повтор «20» после абзаца
    (частый артефакт OCR) не трогаем — иначе срежется условие.
    """
    if not text:
        return text
    n = int(task_number)
    m = re.match(rf"^\s*{n}(?:\s*[.)])?\s*(?:\n+|$)", text)
    if m:
        return text[m.end() :].lstrip("\n ").strip()
    m = re.match(rf"^\s*{n}(?:\s*[.)])?\s+", text)
    if m:
        return text[m.end() :].lstrip().strip()
    return text.strip()


def _ocr_page_token_boxes(
    pdf_path: Path,
    page_1based: int,
    *,
    scale: float = 1.8,
) -> list[dict[str, Any]]:
    """OCR страницы с боксами (кэш). Каждый токен: text,x0,y0,x1,y1,conf (доли)."""
    OCR_GOLD_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha1(
        f"{pdf_path.resolve()}::{page_1based}::{scale}".encode()
    ).hexdigest()[:10]
    cache_path = (
        OCR_GOLD_CACHE_DIR
        / f"pagetokens_{pdf_path.stem}_p{page_1based}_{digest}.json"
    )
    if cache_path.exists():
        try:
            payload = json.loads(cache_path.read_text(encoding="utf-8"))
            tokens = payload.get("tokens")
            if isinstance(tokens, list):
                return tokens
        except Exception:
            pass

    import fitz
    import numpy as np

    doc = fitz.open(str(pdf_path))
    try:
        idx = page_1based - 1
        if idx < 0 or idx >= doc.page_count:
            return []
        page = doc.load_page(idx)
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale))
        arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(
            pix.height, pix.width, pix.n
        )
        if pix.n == 4:
            arr = arr[:, :, :3]
        reader = _get_ocr_reader()
        results = reader.readtext(arr, detail=1, paragraph=False)
        width = float(pix.width) or 1.0
        height = float(pix.height) or 1.0
    finally:
        doc.close()

    tokens: list[dict[str, Any]] = []
    for bbox, raw, conf in results:
        xs = [float(p[0]) for p in bbox]
        ys = [float(p[1]) for p in bbox]
        tokens.append(
            {
                "text": str(raw).strip(),
                "x0": min(xs) / width,
                "y0": min(ys) / height,
                "x1": max(xs) / width,
                "y1": max(ys) / height,
                "conf": float(conf),
            }
        )
    cache_path.write_text(
        json.dumps(
            {"page": page_1based, "tokens": tokens},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return tokens


def collect_left_margin_task_ys(
    tokens: list[dict[str, Any]],
    *,
    x_max: float = 0.22,
    min_conf: float = 0.35,
) -> dict[int, float]:
    """Номера задач 1–30 у левого края → y (верх бокса). При дублях — лучший conf."""
    best: dict[int, tuple[float, float]] = {}
    for tok in tokens:
        text = str(tok.get("text") or "").strip()
        if not re.fullmatch(r"\d{1,2}", text):
            continue
        num = int(text)
        if not 1 <= num <= 30:
            continue
        x0 = float(tok.get("x0") or 1.0)
        conf = float(tok.get("conf") or 0.0)
        if x0 > x_max or conf < min_conf:
            continue
        y0 = float(tok.get("y0") or 0.0)
        prev = best.get(num)
        if prev is None or conf > prev[0] or (
            abs(conf - prev[0]) < 1e-6 and y0 < prev[1]
        ):
            best[num] = (conf, y0)
    return {num: y for num, (_c, y) in best.items()}


def detect_all_task_ys_on_page(
    pdf_path: Path,
    page_1based: int,
) -> dict[int, float]:
    """Все номера задач на странице (левый край) → y_frac."""
    cache_path = (
        OCR_GOLD_CACHE_DIR
        / f"nummap_{pdf_path.stem}_p{page_1based}.json"
    )
    if cache_path.exists():
        try:
            payload = json.loads(cache_path.read_text(encoding="utf-8"))
            raw = payload.get("ys") or {}
            return {int(k): float(v) for k, v in raw.items()}
        except Exception:
            pass
    tokens = _ocr_page_token_boxes(pdf_path, page_1based)
    ys = collect_left_margin_task_ys(tokens)
    OCR_GOLD_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(
        json.dumps(
            {"page": page_1based, "ys": {str(k): v for k, v in ys.items()}},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return ys


def detect_task_y_on_page(
    pdf_path: Path,
    page_1based: int,
    task_number: int,
    *,
    hint_y: float | None = None,
) -> float | None:
    """Ищет y-долю бокса номера задачи на странице PDF (левый край)."""
    task_number = int(task_number)
    page_ys = detect_all_task_ys_on_page(pdf_path, page_1based)
    if task_number in page_ys:
        y = page_ys[task_number]
        if hint_y is not None and abs(y - hint_y) > 0.12:
            return None
        return y

    cache_path = (
        OCR_GOLD_CACHE_DIR
        / f"numpos_{pdf_path.stem}_p{page_1based}_t{task_number}.json"
    )
    if cache_path.exists():
        try:
            payload = json.loads(cache_path.read_text(encoding="utf-8"))
            y = float(payload["y_frac"])
            if hint_y is not None and abs(y - hint_y) > 0.12:
                return None
            return y
        except Exception:
            pass
    return None


def text_from_tokens_in_y_band(
    tokens: list[dict[str, Any]],
    y0: float,
    y1: float,
) -> str:
    """Склеивает OCR-токены страницы в полосе [y0, y1) в порядке чтения."""
    band: list[dict[str, Any]] = []
    for tok in tokens:
        cy = (float(tok["y0"]) + float(tok["y1"])) / 2.0
        if y0 - 1e-6 <= cy < y1 - 1e-6:
            band.append(tok)
    if not band:
        return ""
    band.sort(key=lambda t: (round(float(t["y0"]) * 40) / 40.0, float(t["x0"])))
    lines: list[list[str]] = []
    cur_y: float | None = None
    cur_line: list[str] = []
    for tok in band:
        y = float(tok["y0"])
        text = str(tok.get("text") or "").strip()
        if not text:
            continue
        if cur_y is None or abs(y - cur_y) > 0.012:
            if cur_line:
                lines.append(cur_line)
            cur_line = [text]
            cur_y = y
        else:
            cur_line.append(text)
    if cur_line:
        lines.append(cur_line)
    return "\n".join(" ".join(parts) for parts in lines).strip()


def trim_task_etalon_trailer(text: str, task_number: int) -> str:
    """Убирает хвост «Часть 2» / инструкций бланка после №20 и подобного."""
    if not text:
        return text
    cut_markers = (
        r"Часть\s*2",
        r"Для\s+записи\s+ответов",
        r"Не\s+забудьте\s+перенести",
        r"He\s+заб",
        r"ВАРИАНТ\s+\d+",
    )
    if int(task_number) <= 20:
        for pat in cut_markers:
            m = re.search(pat, text, flags=re.IGNORECASE)
            if m and m.start() > 40:
                text = text[: m.start()].rstrip()
                break
        m = re.search(r"(?m)^\s*Ответ\s*:\s*$", text)
        if m and m.start() > 40:
            text = text[: m.start()].rstrip()
    return text.strip()


def etalon_looks_like_task(text: str, task_number: int) -> bool:
    """Грубо: эталон не должен начинаться с чужого номера задачи."""
    if not text:
        return False
    head = text.strip()[:120]
    m = re.match(r"^\s*(\d{1,2})\b", head)
    if m and int(m.group(1)) != int(task_number):
        return False
    # Чужой номер задачи обычно стоит один на строке («21», «22.»).
    foreign: list[int] = []
    for line in text.splitlines()[:14]:
        m = re.match(r"^\s*(\d{1,2})(?:\s*[.)])?\s*$", line)
        if not m:
            continue
        n = int(m.group(1))
        if n == int(task_number) or not (1 <= n <= 30):
            continue
        if n <= 5:
            continue  # пункты схем/ответов
        foreign.append(n)
    return len(foreign) < 2


def etalon_crop_is_reliable(
    text: str,
    task_number: int,
    *,
    y0: float,
    y1: float,
    dense: bool,
) -> bool:
    """Критерии «точный кроп» — иначе нужен text-search fallback."""
    if not text or len(text.strip()) < 20:
        return False
    if not etalon_looks_like_task(text, task_number):
        return False
    height = y1 - y0
    if dense and 22 <= int(task_number) <= 25:
        if height > 0.22:
            return False
        if height < 0.025:
            return False
    if dense and int(task_number) == 20 and height > 0.55:
        if re.search(r"Часть\s*2|Для\s+записи\s+ответов", text, re.I):
            return False
    body_nums = [
        int(x)
        for x in re.findall(r"(?m)^\s*(\d{1,2})\s*$", text)
        if 1 <= int(x) <= 30 and int(x) != int(task_number)
    ]
    # «4», «2» на схеме резисторов — не номер чужой задачи; режем только ≥10.
    if any(n >= 10 for n in body_nums):
        return False
    return True


def extract_task_via_page_text_search(
    pdf_path: Path,
    *,
    page_1based: int,
    task_number: int,
    anchor_map: dict[int, tuple[int, float]],
    next_page: int | None = None,
    next_y_on_next_page: float | None = None,
) -> str:
    """Надёжный fallback: текст между номером задачи и следующим на странице."""
    task_number = int(task_number)
    tokens = _ocr_page_token_boxes(pdf_path, page_1based)
    page_ys = collect_left_margin_task_ys(tokens)

    for num, (p, y) in anchor_map.items():
        if int(p) == int(page_1based) and num not in page_ys:
            page_ys[num] = float(y)

    if task_number not in page_ys:
        if task_number in anchor_map and anchor_map[task_number][0] == page_1based:
            page_ys[task_number] = float(anchor_map[task_number][1])
        else:
            return ""

    y_start = page_ys[task_number]
    later = sorted(
        (y, n)
        for n, y in page_ys.items()
        if y > y_start + 0.008 and n != task_number
    )
    if later:
        y_end = later[0][0]
    else:
        y_end = 0.98

    dense = task_number in DENSE_ETALON_TASK_NUMBERS
    pad_b = _Y_PAD_BEFORE_DENSE if dense else _Y_PAD_BEFORE
    pad_a = _Y_PAD_AFTER_DENSE if dense else _Y_PAD_AFTER
    band_y0 = max(0.0, y_start - pad_b * 0.5)
    band_y1 = max(band_y0 + 0.02, y_end - pad_a)

    text = text_from_tokens_in_y_band(tokens, band_y0, band_y1)
    text = strip_leading_task_number(text, task_number)
    text = trim_task_etalon_trailer(text, task_number)

    if (
        not later
        and next_page is not None
        and next_y_on_next_page is not None
        and int(next_page) != int(page_1based)
    ):
        tokens_b = _ocr_page_token_boxes(pdf_path, int(next_page))
        extra = text_from_tokens_in_y_band(
            tokens_b,
            0.0,
            max(0.05, float(next_y_on_next_page) - pad_a),
        )
        if extra:
            text = (text + "\n" + extra).strip()

    return text.strip()


def resolve_task_y_band(
    pdf_path: Path,
    *,
    task_number: int,
    page_1based: int,
    y_anchor: float,
    anchor_map: dict[int, tuple[int, float]],
) -> tuple[float, float, int, float | None, str]:
    """(y0, y1_same_page, next_page, next_y_cross_or_None, source)."""
    task_number = int(task_number)
    dense = task_number in DENSE_ETALON_TASK_NUMBERS
    pad_b = _Y_PAD_BEFORE_DENSE if dense else _Y_PAD_BEFORE
    pad_a = _Y_PAD_AFTER_DENSE if dense else _Y_PAD_AFTER

    page_ys = detect_all_task_ys_on_page(pdf_path, page_1based)
    y0_raw = float(y_anchor)
    source = "anchor"
    if task_number in page_ys:
        y_ocr = float(page_ys[task_number])
        if abs(y_ocr - y_anchor) <= 0.12:
            y0_raw = y_ocr
            source = "ocr_map"
            if abs(y_ocr - y_anchor) > 0.04:
                print(
                    f"     якорь y={y_anchor:.4f} для №{task_number} уточнён "
                    f"OCR → y={y_ocr:.4f} (стр. {page_1based})"
                )
        else:
            print(
                f"     OCR y={y_ocr:.4f} для №{task_number} далеко от якоря "
                f"{y_anchor:.4f} — оставляем якорь"
            )

    y0 = max(0.0, y0_raw - pad_b)

    next_info = find_next_anchor_spatially(anchor_map, task_number)
    later_on_page = sorted(
        (y, n)
        for n, y in page_ys.items()
        if y > y0_raw + 0.01 and n != task_number
    )
    # №20 (конец ч.1): между текстом и №21 — бланк + «Часть 2».
    # Режем полосу по маркеру перехода, чтобы не тащить инструкции ч.2.
    if task_number == 20 and later_on_page:
        tokens = _ocr_page_token_boxes(pdf_path, page_1based)
        cut_ys: list[float] = []
        for tok in tokens:
            raw = str(tok.get("text") or "")
            y = float(tok.get("y0") or 0.0)
            if y <= y0_raw + 0.02 or y >= later_on_page[0][0] - 0.01:
                continue
            if re.search(
                r"часть\s*2|забудьте|записи\s+ответ|ответ\s*:",
                raw,
                flags=re.IGNORECASE,
            ):
                cut_ys.append(y)
        if cut_ys:
            y_cut = min(cut_ys)
            y1 = max(y0 + 0.04, y_cut - pad_a)
            return y0, y1, page_1based, None, source + "+cut_part2"

    if later_on_page:
        next_y_page, next_num_page = later_on_page[0]
        y1 = max(y0 + 0.025, next_y_page - pad_a)
        return y0, y1, page_1based, None, source + f"+next_ocr_{next_num_page}"

    if next_info is not None:
        next_num, next_page, next_y = next_info
        next_page = int(next_page)
        next_y = float(next_y)
        if next_page == page_1based:
            if next_y <= y0_raw + 0.01:
                return y0, 0.90, page_1based, None, source + "+fallback_end"
            y1 = max(y0 + 0.025, next_y - pad_a)
            return y0, y1, next_page, None, source + f"+next_anchor_{next_num}"
        # Следующая задача на другой странице.
        # Для плотного блока 20–25 обычно задача заканчивается на текущей
        # странице; верх следующей — чужие инструкции/начало №N+1.
        if dense:
            return y0, 0.92, page_1based, None, source + "+dense_page_end"
        return y0, 1.0, next_page, next_y, source + f"+multipage_{next_num}"

    return y0, 0.90, page_1based, None, source + "+page_end"


def extract_task_pdf_etalon(
    pdf_path: Path,
    *,
    author: str,
    year: int,
    variant: int,
    task_number: int,
    anchors: dict | None,
) -> tuple[str, Path | None]:
    """Эталон PDF строго для task_number (кроп по якорю/OCR-номеру)."""
    task_number = int(task_number)
    anchor_map = normalize_anchor_map(anchors)
    if task_number not in anchor_map:
        print(
            f"     нет якоря для задачи №{task_number} в варианте {variant}"
        )
        return "", None

    page_1based, y_anchor = anchor_map[task_number]
    page_1based = int(page_1based)
    y_anchor = float(y_anchor)
    dense = task_number in DENSE_ETALON_TASK_NUMBERS

    y0, y1, next_page, next_y_cross, band_src = resolve_task_y_band(
        pdf_path,
        task_number=task_number,
        page_1based=page_1based,
        y_anchor=y_anchor,
        anchor_map=anchor_map,
    )

    cache_key = f"{author}_{year}_v{variant}_t{task_number:02d}_v5"
    chunks: list[str] = []
    image_path: Path | None = None
    same_page = int(next_page) == int(page_1based)

    if same_page:
        text, image_path = render_pdf_page_region(
            pdf_path,
            page_1based,
            y0,
            y1,
            cache_key=cache_key,
        )
        if text:
            chunks.append(strip_leading_task_number(text, task_number))
    else:
        text_a, image_path = render_pdf_page_region(
            pdf_path,
            page_1based,
            y0,
            1.0,
            cache_key=f"{cache_key}_a",
        )
        cross_y1 = (
            max(
                0.05,
                float(next_y_cross)
                - (_Y_PAD_AFTER_DENSE if dense else _Y_PAD_AFTER),
            )
            if next_y_cross is not None
            else 0.15
        )
        text_b, _ = render_pdf_page_region(
            pdf_path,
            next_page,
            0.0,
            cross_y1,
            cache_key=f"{cache_key}_b",
        )
        if text_a:
            chunks.append(strip_leading_task_number(text_a, task_number))
        if text_b:
            chunks.append(text_b.strip())

    etalon = "\n".join(c for c in chunks if c).strip()
    etalon = trim_task_etalon_trailer(etalon, task_number)

    crop_y1_display = y1 if same_page else 1.0
    reliable = etalon_crop_is_reliable(
        etalon,
        task_number,
        y0=y0,
        y1=crop_y1_display,
        dense=dense,
    )

    if dense and not reliable:
        print(
            f"     кроп №{task_number} ненадёжен "
            f"(y={y0:.3f}..{crop_y1_display:.3f}, src={band_src}) "
            f"— fallback: текстовый поиск по странице"
        )
        fallback = extract_task_via_page_text_search(
            pdf_path,
            page_1based=page_1based,
            task_number=task_number,
            anchor_map=anchor_map,
            next_page=None if same_page else next_page,
            next_y_on_next_page=next_y_cross,
        )
        if fallback and (
            etalon_looks_like_task(fallback, task_number)
            or len(fallback) > len(etalon)
        ):
            fb_path = OCR_GOLD_CACHE_DIR / f"{cache_key}_textfb.txt"
            try:
                fb_path.write_text(fallback + "\n", encoding="utf-8")
            except Exception:
                pass
            etalon = fallback
        elif not etalon:
            etalon = fallback

    if etalon and not etalon_looks_like_task(etalon, task_number):
        print(
            f"     предупреждение: эталон №{task_number} похож на чужую задачу "
            f"(кроп y={y0:.3f}..{crop_y1_display:.3f} стр.{page_1based})"
        )
    return etalon, image_path



def find_task_dict(
    data: dict,
    *,
    variant_number: int,
    task_number: int,
) -> dict | None:
    """Находит задачу строго по variant_number + task_number (не по index)."""
    for variant in data.get("variants") or []:
        if not isinstance(variant, dict):
            continue
        try:
            if int(variant.get("variant_number")) != int(variant_number):
                continue
        except (TypeError, ValueError):
            continue
        for task in variant.get("tasks") or []:
            if not isinstance(task, dict):
                continue
            try:
                if int(task.get("task_number")) == int(task_number):
                    return task
            except (TypeError, ValueError):
                continue
    return None


def _word_set(text: str) -> set[str]:
    return {
        w
        for w in re.findall(r"[a-zа-яё0-9]+", text.lower(), flags=re.IGNORECASE)
        if len(w) > 3
    }


def llm_output_matches_same_task(
    *,
    original: str,
    updated: str,
    pdf_text: str,
    task_number: int,
) -> bool:
    """Отсекает случаи, когда модель подставила текст другой задачи."""
    if not updated:
        return False
    # Явный чужой номер в начале («3) ...» / «Задача 3») при обработке №2.
    head = updated.lstrip()[:40]
    foreign = re.match(r"^\s*(\d{1,2})\s*[.)]", head)
    if foreign and int(foreign.group(1)) != int(task_number):
        return False

    orig_words = _word_set(original)
    new_words = _word_set(updated)
    if orig_words and new_words:
        overlap = len(orig_words & new_words) / max(1, len(orig_words))
        # Сильная смена сюжета при сохранении длины — чужая задача.
        if overlap < 0.35 and abs(len(updated) - len(original)) < len(original) * 0.5:
            return False

    # Хотя бы часть чисел эталона должна появиться в результате
    # (если эталон их содержит).
    pdf_nums = set(extract_numbers(pdf_text))
    new_nums = set(extract_numbers(updated))
    meaningful_pdf = {n for n in pdf_nums if not re.fullmatch(r"[1-5]", n)}
    if meaningful_pdf:
        if len(meaningful_pdf & new_nums) == 0 and len(meaningful_pdf) >= 2:
            return False
    return True


def normalize_for_numbers(text: str) -> str:
    """Упрощение текста перед извлечением чисел."""
    text = re.sub(r"!\[[^\]]*\]\([^)]+\)", " ", text)
    text = text.replace(r"\,", " ").replace(r"\ ", " ")
    text = text.replace("{,}", ".").replace(",", ".")
    text = re.sub(r"\$\$?|\\\(|\\\)|\\\[|\\\]", " ", text)
    text = re.sub(r"\\(?:cdot|times|cdotp)", "*", text)
    text = re.sub(r"\\(?:mathrm|text|textbf|textit)\{([^}]*)\}", r"\1", text)
    text = re.sub(r"\\frac\{([^}]*)\}\{([^}]*)\}", r"\1/\2", text)
    text = re.sub(r"\^\{([^}]*)\}", r"^\1", text)
    text = re.sub(r"_\{([^}]*)\}", r"_\1", text)
    text = re.sub(r"\\[a-zA-Z]+", " ", text)
    text = re.sub(r"[{}]", " ", text)
    return text.lower()


_NUMBER_RE = re.compile(
    r"(?<![a-zA-Z])(\d+(?:\.\d+)?(?:\s*[·*]\s*10\s*\^\s*-?\d+)?|\d+\s*10\s*\^\s*-?\d+)",
)


def extract_numbers(text: str) -> list[str]:
    norm = normalize_for_numbers(text)
    found: list[str] = []
    for match in _NUMBER_RE.finditer(norm):
        token = re.sub(r"\s+", "", match.group(1))
        token = token.replace("·", "*").replace("*10^", "e").replace("10^", "e")
        # 1.6*10^-4 → 1.6e-4
        token = re.sub(r"\*?e", "e", token)
        found.append(token)
    return found


def extract_symbolic_quantities(text: str) -> set[str]:
    """Буквенные величины рядом с единицами/словами массы/скорости и т.п."""
    norm = normalize_for_numbers(text)
    patterns = [
        r"масс[аыуеой]*\s+([a-zα-ω])\b",
        r"скорост[ьи]?\s+([a-zα-ω]_?[0-9]*)\b",
        r"углом\s+([a-zα-ω])\b",
        r"заряд[аом]*\s+([a-zα-ω])\b",
        r"\b([a-z])\s*=\s*\d",
        r"\b(v_0|v0|alpha|\\?alpha|ω|phi)\b",
    ]
    found: set[str] = set()
    for pat in patterns:
        for match in re.finditer(pat, norm, flags=re.IGNORECASE):
            found.add(match.group(1).replace("\\", "").lower())
    return found


def markup_signature(text: str) -> dict[str, int]:
    return {
        "dollars": text.count("$"),
        "paren_tex": text.count(r"\(") + text.count(r"\)"),
        "images": len(re.findall(r"!\[[^\]]*\]\([^)]+\)", text)),
        "markers": len(_MARKUP_MARKERS_RE.findall(text)),
    }


def extract_isotope_mass_numbers(text: str) -> set[str]:
    """Массовые числа A из LaTeX/OCR изотопов: ^{234}_{90}Th, _90^234Th и т.п."""
    found: set[str] = set()
    patterns = (
        r"\^\{(\d{2,3})\}",
        r"(?<![0-9])\^(\d{2,3})(?![0-9])",
        r"_\{?\d{1,3}\}?[\s\\]*\^\{?(\d{2,3})\}?",
        r"(?:тор|th|uran|ур|pu|ам)\w*[^\d]{0,12}(\d{2,3})",
    )
    low = text.lower()
    for pat in patterns:
        for match in re.finditer(pat, text, flags=re.IGNORECASE):
            found.add(match.group(1))
    # OCR без LaTeX: «тория 234» / «Th 234»
    for match in re.finditer(
        r"(?:тори[яю]|thorium|\bth\b)\D{0,8}(\d{2,3})",
        low,
    ):
        found.add(match.group(1))
    return found


def isotope_masses_look_suspicious(pdf_text: str, json_text: str) -> bool:
    """True, если индексы изотопов стоит перепроверить моделью (OCR 4↔6 и т.п.)."""
    json_as = extract_isotope_mass_numbers(json_text)
    if not json_as and not re.search(
        r"(?:\^\{?\d{2,3}\}|тори|\\beta|бета-?\s*распад)",
        json_text,
        flags=re.IGNORECASE,
    ):
        return False

    pdf_as = extract_isotope_mass_numbers(pdf_text)
    pdf_nums = set(extract_numbers(pdf_text))

    # JSON имеет массовое число, которого нет в эталоне, но есть «похожая» цифра.
    confusable = str.maketrans("46801357", "64810375")
    for mass in json_as:
        if mass in pdf_as or mass in pdf_nums:
            continue
        alt = mass.translate(confusable)
        if alt != mass and (alt in pdf_as or alt in pdf_nums):
            return True
        # Эталон OCR часто теряет индекс — всё равно перепроверить ядерную задачу.
        if not pdf_as:
            return True
    # Эталон явно содержит другое A, чем JSON.
    if pdf_as and json_as and pdf_as != json_as:
        return True
    return False


def pdf_and_json_agree(pdf_text: str, json_text: str) -> bool:
    """True, если по числам/величинам JSON уже согласован с эталоном PDF.

    OCR сканов шумный, поэтому требуем высокого пересечения множеств чисел,
    а не побайтового равенства текстов.
    """
    if not pdf_text or len(pdf_text.strip()) < 15:
        return False

    # Изотопы/индексы: OCR часто путает 4↔6 — не пропускаем «на глаз».
    if isotope_masses_look_suspicious(pdf_text, json_text):
        return False

    pdf_nums = set(extract_numbers(pdf_text))
    json_nums = set(extract_numbers(json_text))
    pdf_syms = extract_symbolic_quantities(pdf_text)
    json_norm = normalize_for_numbers(json_text)

    if not pdf_nums and not pdf_syms:
        pdf_norm = re.sub(r"\W+", "", normalize_for_numbers(pdf_text))
        jn = re.sub(r"\W+", "", json_norm)
        if len(pdf_norm) < 20:
            return False
        return pdf_norm[:40] in jn or jn[:40] in pdf_norm

    if pdf_nums:
        overlap = len(pdf_nums & json_nums) / max(1, len(pdf_nums))
        # Лишние числа в JSON (которых нет в PDF) — подозрение на галлюцинацию.
        extra = json_nums - pdf_nums
        # Короткие «служебные» номера пунктов 1..5 часто есть в обоих — не штрафуем.
        extra_meaningful = {n for n in extra if not re.fullmatch(r"[1-5]", n)}
        if overlap < 0.7:
            return False
        if len(extra_meaningful) > max(2, len(pdf_nums) // 2):
            return False

    for sym in pdf_syms:
        if sym not in json_norm:
            return False

    return True


def llm_output_preserves_markup(original: str, updated: str) -> bool:
    """Отклоняем ответ модели, если она снёс разметку."""
    if not updated or len(updated.strip()) < 5:
        return False
    o_sig = markup_signature(original)
    u_sig = markup_signature(updated)
    # Если в оригинале была разметка — в ответе она не должна исчезнуть.
    if o_sig["images"] and u_sig["images"] < o_sig["images"]:
        return False
    if o_sig["dollars"] >= 2 and u_sig["dollars"] < max(1, o_sig["dollars"] // 2):
        # Допускаем переход $...$ → \(...\) и наоборот.
        if u_sig["paren_tex"] < max(1, o_sig["dollars"] // 2):
            return False
    # Сильно укороченный ответ — подозрительно (модель «сжала» условие).
    if len(updated) < max(40, int(len(original) * 0.45)):
        return False
    return True


def extract_task_entries(data) -> list[dict]:
    if isinstance(data, list):
        return [
            {"variant_number": None, "task": item, "text_key": None}
            for item in data
            if isinstance(item, dict)
        ]
    if not isinstance(data, dict):
        return []

    entries: list[dict] = []
    variants = data.get("variants")
    if isinstance(variants, list) and variants:
        for variant in variants:
            if not isinstance(variant, dict):
                continue
            variant_number = variant.get("variant_number")
            for task in variant.get("tasks") or []:
                if isinstance(task, dict):
                    entries.append(
                        {
                            "variant_number": variant_number,
                            "task": task,
                            "text_key": None,
                        }
                    )
        return entries

    for task in data.get("tasks") or []:
        if isinstance(task, dict):
            entries.append(
                {"variant_number": None, "task": task, "text_key": None}
            )
    return entries


def resolve_text_key(task: dict) -> str | None:
    for key in ("text", "condition", "task_text", "content"):
        if key in task and isinstance(task[key], str):
            return key
    return None


def atomic_write_json(file_path: str | Path, data: dict | list) -> None:
    path = Path(file_path).resolve()
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    tmp_path.write_text(payload, encoding="utf-8")
    os.replace(tmp_path, path)


def build_db_content(text: str, images: list, *, source_dir: Path, meta) -> str:
    media_dest = BOOK_MEDIA_DIR / meta.book_author.value / str(meta.book_year)
    media_url = (
        f"{BOOK_MEDIA_URL_PREFIX}/{meta.book_author.value}/{meta.book_year}"
    )
    resolved_images: list[str] = []
    for image in images or []:
        candidate = Path(image)
        if not candidate.is_absolute():
            candidate = (source_dir / candidate).resolve()
        resolved_images.append(str(candidate))
    return normalize_vectors_in_text(
        task_text_to_content(
            embed_images(text, resolved_images, media_dest, media_url)
        )
    )


def sync_changes_to_db(
    file_path: str | Path,
    data: dict,
    changes: list[dict],
) -> None:
    """Точечный UPDATE изменённых задач + полный upsert файла.

    Кэш AI-разборов (book_task_solutions) сбрасывается только для
    изменённых task_number — остальные решения не трогаем.
    """
    path = Path(file_path).resolve()
    meta = validate_book_meta((data or {}).get("meta") or {})
    source_dir = path.parent
    changed_keys = {
        (int(c["variant_number"]), int(c["task_number"])) for c in changes
    }
    db = SessionLocal()
    try:
        updated_rows = 0
        for change in changes:
            variant_number = int(change["variant_number"])
            task_number = int(change["task_number"])
            new_text = change["new_text"]
            images = change.get("images") or []
            content = build_db_content(
                new_text,
                images,
                source_dir=source_dir,
                meta=meta,
            )
            row = (
                db.query(BookTask)
                .filter(
                    BookTask.subject == meta.subject,
                    BookTask.book_author == meta.book_author,
                    BookTask.book_year == meta.book_year,
                    BookTask.variant_number == variant_number,
                    BookTask.task_number == task_number,
                )
                .first()
            )
            if row is None:
                log(
                    f"  → БД: задача v{variant_number} t{task_number} "
                    f"не найдена, будет создана через import"
                )
                continue
            row.content_html = content
            deleted = (
                db.query(BookTaskSolution)
                .filter(BookTaskSolution.book_task_id == row.id)
                .delete(synchronize_session=False)
            )
            updated_rows += 1
            if deleted:
                log(
                    f"  → БД: сброшен кэш решений для "
                    f"v{variant_number} t{task_number} ({deleted})"
                )
            if new_text[:40] not in (row.content_html or ""):
                log(
                    f"  → предупреждение: текст t{task_number} "
                    f"в сессии не совпал с патчем"
                )
        db.commit()
        log(f"  → БД: точечно обновлено строк: {updated_rows}")

        stats = import_book_file(db, path)
        log(
            f"  → БД: полный upsert файла — "
            f"создано {stats['created']}, обновлено {stats['updated']}"
        )

        # После upsert ещё раз чистим solutions у затронутых задач.
        cleared = 0
        for variant_number, task_number in sorted(changed_keys):
            row = (
                db.query(BookTask)
                .filter(
                    BookTask.subject == meta.subject,
                    BookTask.book_author == meta.book_author,
                    BookTask.book_year == meta.book_year,
                    BookTask.variant_number == variant_number,
                    BookTask.task_number == task_number,
                )
                .first()
            )
            if row is None:
                continue
            cleared += (
                db.query(BookTaskSolution)
                .filter(BookTaskSolution.book_task_id == row.id)
                .delete(synchronize_session=False)
            )
        db.commit()
        if cleared:
            log(f"  → БД: повторно очищено кэшей решений: {cleared}")
    except Exception as exc:
        db.rollback()
        log(f"  → Ошибка синхронизации в БД: {exc}")
        raise
    finally:
        db.close()


def verify_json_saved(file_path: str | Path, changes: list[dict]) -> None:
    path = Path(file_path)
    disk = json.loads(path.read_text(encoding="utf-8"))
    by_key = {
        (int(c["variant_number"]), int(c["task_number"])): c["new_text"]
        for c in changes
    }
    for variant in disk.get("variants") or []:
        vnum = int(variant.get("variant_number") or 0)
        for task in variant.get("tasks") or []:
            tnum = int(task.get("task_number") or 0)
            expected = by_key.get((vnum, tnum))
            if expected is None:
                continue
            text_key = resolve_text_key(task)
            actual = (task.get(text_key) or "").strip() if text_key else ""
            if actual != expected.strip():
                raise RuntimeError(
                    f"После записи JSON не совпал текст v{vnum} t{tnum}"
                )
    log(f"  → JSON проверен на диске: {len(changes)} правок на месте")



def fix_tasks_in_file(file_path, *, max_tasks: int | None = None) -> dict[str, int]:
    """Обрабатывает один JSON. Returns stats: checked/changed/skipped_agree."""
    file_path = str(Path(file_path).resolve())
    stats = {"checked": 0, "changed": 0, "skipped_agree": 0, "errors": 0}
    print(f"Обработка файла: {file_path}")
    try:
        data = json.loads(Path(file_path).read_text(encoding="utf-8"))
    except Exception as e:
        print(f"Ошибка чтения JSON {file_path}: {e}")
        stats["errors"] = 1
        return stats

    file_meta = parse_book_file_meta(file_path)
    json_meta = (data or {}).get("meta") or {}
    author = (
        (file_meta or {}).get("author")
        or str(json_meta.get("book_author") or "").lower()
    )
    year = (file_meta or {}).get("year") or int(json_meta.get("book_year") or 0)
    if not author or not year:
        print("  → не удалось определить автора/год — пропуск файла\n")
        stats["errors"] = 1
        return stats

    pdf_path = find_book_pdf(author, year)
    if pdf_path is None:
        print("  → без PDF эталона правки небезопасны — файл пропущен\n")
        stats["errors"] = 1
        return stats
    print(f"  → PDF эталон: {pdf_path}")

    entries = extract_task_entries(data)
    if not entries:
        print("  (нет задач в файле, пропуск)\n")
        return stats

    # Строго по номерам задач, не по порядковому index в массиве.
    def _entry_sort_key(entry: dict) -> tuple[int, int]:
        try:
            v = int(entry.get("variant_number") or 0)
        except (TypeError, ValueError):
            v = 0
        try:
            t = int(entry["task"].get("task_number") or 0)
        except (TypeError, ValueError, AttributeError, KeyError):
            t = 0
        return (v, t)

    entries = sorted(entries, key=_entry_sort_key)

    if TEST_ONLY_TASK_NUMBERS:
        allowed = {int(x) for x in TEST_ONLY_TASK_NUMBERS}
        before = len(entries)
        entries = [
            e
            for e in entries
            if int(e["task"].get("task_number") or -1) in allowed
        ]
        print(
            f"  → DEBUG: только задачи {sorted(allowed)} "
            f"({len(entries)} из {before})"
        )

    if max_tasks is not None:
        entries = entries[: max(0, max_tasks)]

    # Кэш якорей по номеру варианта.
    anchors_by_variant: dict[int, dict | None] = {}
    changes: list[dict] = []

    for entry in entries:
        try:
            task = entry["task"]
            text_key = resolve_text_key(task)
            if not text_key:
                continue
            entry["text_key"] = text_key

            original_text = task[text_key]
            if not original_text.strip():
                continue

            raw_task_number = task.get("task_number", task.get("id"))
            variant_number = entry.get("variant_number")
            if variant_number is None:
                variant_number = (file_meta or {}).get("variant_from")
            try:
                variant_number = int(variant_number)
                task_number_int = int(raw_task_number)
            except (TypeError, ValueError):
                print(
                    f"  -> задача {raw_task_number!r}: нет номера варианта/задачи, пропуск"
                )
                continue

            # Перечитываем задачу по ключу (variant, task_number) — не доверяем index.
            located = find_task_dict(
                data,
                variant_number=variant_number,
                task_number=task_number_int,
            )
            if located is None:
                print(
                    f"  -> задача №{task_number_int} не найдена в JSON по номеру, пропуск"
                )
                continue
            task = located
            text_key = resolve_text_key(task) or text_key
            original_text = task[text_key]

            stats["checked"] += 1
            print(
                f"  -> Проверяем задачу №{task_number_int} "
                f"(вариант {variant_number})..."
            )

            if variant_number not in anchors_by_variant:
                anchors_by_variant[variant_number] = load_variant_anchors(
                    author, year, variant_number
                )
                if anchors_by_variant[variant_number] is None:
                    print(
                        f"     якоря v{variant_number} не найдены — "
                        f"без точной привязки по номеру эталон недоступен"
                    )

            anchors = anchors_by_variant[variant_number]
            try:
                pdf_text, pdf_image = extract_task_pdf_etalon(
                    pdf_path,
                    author=author,
                    year=year,
                    variant=variant_number,
                    task_number=task_number_int,
                    anchors=anchors,
                )
            except Exception as exc:
                print(f"     ошибка извлечения эталона из PDF: {exc}")
                continue

            if not pdf_text:
                # Не подставляем «первую страницу варианта» — это и даёт сдвиг номеров.
                print(
                    f"     эталон PDF для задачи №{task_number_int} пуст — пропуск"
                )
                continue

            if task_number_int in DEBUG_LOG_ETALON_TASK_NUMBERS:
                try:
                    log("=" * 60)
                    log(
                        f"DEBUG эталон PDF для задачи №{task_number_int} "
                        f"(вариант {variant_number})"
                    )
                    log(f"image_crop: {pdf_image}")
                    log("-" * 60)
                    log(pdf_text)
                    log("=" * 60)
                except Exception as dbg_exc:
                    log(f"     DEBUG-лог эталона не удался: {dbg_exc}")

            if pdf_and_json_agree(pdf_text, original_text) and not (
                FORCE_REWRITE_ON_TOPIC_MISMATCH
                and topic_mismatch(pdf_text, original_text)
            ):
                print("     без изменений (совпадает с PDF по числам/величинам)")
                stats["skipped_agree"] += 1
                continue

            rewrite_mode = bool(
                FORCE_REWRITE_ON_TOPIC_MISMATCH
                and topic_mismatch(pdf_text, original_text)
            )
            if rewrite_mode:
                print(
                    f"     сюжет JSON≠PDF для №{task_number_int} "
                    f"— полная перезапись по эталону"
                )
                prompt = build_rewrite_prompt(
                    pdf_text=pdf_text[:6000],
                    json_text=original_text,
                    task_number=task_number_int,
                )
                system_prompt = REWRITE_SYSTEM_PROMPT.replace(
                    "{task_number}", str(task_number_int)
                )
            else:
                prompt = build_correction_prompt(
                    pdf_text=pdf_text[:6000],
                    json_text=original_text,
                    task_number=task_number_int,
                )
                system_prompt = CORRECTION_SYSTEM_PROMPT

            try:
                fixed_text = ask_llm(
                    prompt=prompt,
                    image_path=pdf_image,
                    system_prompt=system_prompt,
                )
                if not fixed_text or len(fixed_text.strip()) <= 5:
                    print("     пустой ответ модели, пропуск")
                    continue
                new_text = fixed_text.strip()
                # Снимаем возможные обёртки ```...```
                if new_text.startswith("```"):
                    new_text = re.sub(r"^```(?:\w+)?\s*", "", new_text)
                    new_text = re.sub(r"\s*```$", "", new_text).strip()

                if rewrite_mode:
                    new_text = merge_image_markdown(original_text, new_text)
                    if not text_matches_pdf_topic(
                        new_text, task_number_int, pdf_text
                    ):
                        gold = resolve_gold_fallback(
                            author=author,
                            year=year,
                            variant=variant_number,
                            task_number=task_number_int,
                        )
                        if gold:
                            print(
                                "     LLM не попал в сюжет PDF — "
                                "берём проверенный эталонный текст"
                            )
                            new_text = merge_image_markdown(original_text, gold)
                        else:
                            print(
                                "     ответ модели отклонён: сюжет не совпал с PDF"
                            )
                            continue
                else:
                    if new_text == original_text.strip():
                        print("     без изменений")
                        continue

                    if not llm_output_preserves_markup(original_text, new_text):
                        print(
                            "     ответ модели отклонён: похоже, сломана разметка "
                            "или текст переписан целиком"
                        )
                        continue

                    if not llm_output_matches_same_task(
                        original=original_text,
                        updated=new_text,
                        pdf_text=pdf_text,
                        task_number=task_number_int,
                    ):
                        print(
                            f"     ответ модели отклонён: похоже на текст "
                            f"другой задачи, не №{task_number_int}"
                        )
                        continue

                if new_text == original_text.strip():
                    print("     без изменений")
                    continue

                # Human-in-the-loop: не пишем в data, пока пользователь не скажет y.
                action, chosen_text = prompt_user_decision(
                    variant_number=variant_number,
                    task_number=task_number_int,
                    old_text=original_text,
                    proposed_text=new_text,
                    pdf_preview=pdf_text,
                )
                if action != "y" or not chosen_text:
                    log(
                        f"     пропущено пользователем "
                        f"(v{variant_number} t{task_number_int})"
                    )
                    continue

                target = find_task_dict(
                    data,
                    variant_number=variant_number,
                    task_number=task_number_int,
                )
                if target is None:
                    print(
                        f"     не удалось записать: задача №{task_number_int} "
                        f"пропала из JSON"
                    )
                    continue
                target_key = resolve_text_key(target) or text_key
                target[target_key] = chosen_text
                changes.append(
                    {
                        "variant_number": variant_number,
                        "task_number": task_number_int,
                        "text_key": target_key,
                        "new_text": chosen_text,
                        "images": list(target.get("images") or []),
                    }
                )
                stats["changed"] += 1
                log(
                    f"     принято: задача №{task_number_int} "
                    f"(будет записана после подтверждения файла)"
                )
            except (LLMNotConfiguredError, LLMServiceError, Exception) as e:
                print(f"     Ошибка при вызове ИИ: {e}")
                if rewrite_mode:
                    gold = resolve_gold_fallback(
                        author=author,
                        year=year,
                        variant=variant_number,
                        task_number=task_number_int,
                    )
                    if not gold:
                        continue
                    print(
                        "     fallback: проверенный текст по PDF-кропу "
                        f"для №{task_number_int}"
                    )
                    chosen_text = merge_image_markdown(original_text, gold)
                    target = find_task_dict(
                        data,
                        variant_number=variant_number,
                        task_number=task_number_int,
                    )
                    if target is None:
                        continue
                    target_key = resolve_text_key(target) or text_key
                    target[target_key] = chosen_text
                    changes.append(
                        {
                            "variant_number": variant_number,
                            "task_number": task_number_int,
                            "text_key": target_key,
                            "new_text": chosen_text,
                            "images": list(target.get("images") or []),
                        }
                    )
                    stats["changed"] += 1
                    log(
                        f"     принято (fallback): задача №{task_number_int}"
                    )
        except Exception as task_exc:
            log(
                f"     сбой на задаче (продолжение): {task_exc}"
            )
            continue

    if not changes:
        log(f"Изменений не было: {file_path}\n")
        return stats

    if not confirm_file_write(len(changes), file_path):
        log(
            f"  → файл НЕ сохранён, БД не обновлена "
            f"({len(changes)} правок отброшены)\n"
        )
        stats["changed"] = 0
        return stats

    try:
        atomic_write_json(file_path, data)
        log(f"Файл записан: {file_path}")
        verify_json_saved(file_path, changes)
        sync_changes_to_db(file_path, data, changes)
        log("")
    except Exception as e:
        log(f"  → ОШИБКА сохранения/синхронизации: {e}\n")
        stats["errors"] += 1
    return stats


def select_files_for_run(json_files: list[str]) -> list[str]:
    selected = list(json_files)

    if PHYSICS_AUTHORS_ONLY:
        allowed = {a.lower() for a in PHYSICS_AUTHORS_ONLY}
        filtered = []
        for path in selected:
            meta = parse_book_file_meta(path)
            author = (meta or {}).get("author")
            if author and author.lower() in allowed:
                filtered.append(path)
        selected = filtered
        log(
            f"Фильтр физики {sorted(allowed)}: осталось файлов {len(selected)}"
        )

    if SINGLE_VARIANT_FILES_ONLY:
        single_re = re.compile(
            r"^(demidova|yashchenko)_\d{4}_v\d+\.json$",
            re.IGNORECASE,
        )
        before = len(selected)
        selected = [
            path
            for path in selected
            if single_re.match(Path(path).name)
        ]
        log(
            f"Только одиночные варианты: {len(selected)} из {before} "
            f"(пакеты vN_vM пропущены)"
        )

    if YEARS_ONLY:
        years = {int(y) for y in YEARS_ONLY}
        before = len(selected)
        kept: list[str] = []
        for path in selected:
            meta = parse_book_file_meta(path)
            if meta and int(meta.get("year") or 0) in years:
                kept.append(path)
        selected = kept
        log(
            f"Фильтр годов {sorted(years)}: осталось файлов "
            f"{len(selected)} из {before}"
        )

    if VARIANTS_ONLY:
        allowed_variants = {int(v) for v in VARIANTS_ONLY}
        before = len(selected)
        kept: list[str] = []
        for path in selected:
            meta = parse_book_file_meta(path)
            if not meta:
                continue
            v_from = int(meta["variant_from"])
            v_to = int(meta["variant_to"])
            # одиночный файл: v_from == v_to; пакеты сюда обычно не доходят
            if v_from == v_to:
                if v_from in allowed_variants:
                    kept.append(path)
            elif any(v in allowed_variants for v in range(v_from, v_to + 1)):
                kept.append(path)
        selected = kept
        log(
            f"Фильтр вариантов {sorted(allowed_variants)}: осталось файлов "
            f"{len(selected)} из {before}"
        )

    if not TEST_MODE:
        return selected

    target = TEST_ONLY_BASENAME.lower()
    prefix = TEST_ONLY_PREFIX.lower()

    preferred = [
        path
        for path in selected
        if os.path.basename(path).lower() == target
    ]
    if not preferred:
        preferred = [
            path
            for path in selected
            if os.path.basename(path).lower().startswith(prefix)
        ]

    if preferred:
        log(
            f"TEST_MODE: обрабатываем только "
            f"{os.path.basename(preferred[0])} ({preferred[0]})"
        )
        return preferred[:1]

    log(
        f"TEST_MODE: файл {TEST_ONLY_BASENAME} "
        f"(маска {TEST_ONLY_PREFIX}...) не найден — нечего обрабатывать"
    )
    return []


def run_import_demidova_year(year: int) -> None:
    """Точечный импорт одиночных файлов Демидовой за год (без пакетов)."""
    import subprocess

    cmd = [
        sys.executable,
        str(Path(project_root) / "scripts" / "import_books.py"),
        "--author",
        "demidova",
        "--year",
        str(year),
    ]
    log(f"[IMPORT] запуск: {' '.join(cmd)}")
    proc = subprocess.run(cmd, cwd=project_root)
    if proc.returncode != 0:
        log(f"[IMPORT] завершился с кодом {proc.returncode}")
    else:
        log("[IMPORT] готово")


def main():
    log("=== fix_tasks_with_ai: старт ===")
    log(
        f"TEST_MODE={TEST_MODE}, "
        f"TEST_ONLY_TASK_NUMBERS={TEST_ONLY_TASK_NUMBERS!r}, "
        f"PHYSICS_AUTHORS_ONLY={PHYSICS_AUTHORS_ONLY!r}, "
        f"YEARS_ONLY={YEARS_ONLY!r}, "
        f"VARIANTS_ONLY={VARIANTS_ONLY!r}, "
        f"INTERACTIVE_CONFIRM={INTERACTIVE_CONFIRM}"
    )
    if INTERACTIVE_CONFIRM and not sys.stdin.isatty():
        log(
            "ВНИМАНИЕ: stdin не TTY — при расхождениях правки "
            "будут [AUTO]-применены. Полные совпадения с PDF "
            "и так проходят без остановок. Для ручного y/n/e "
            "запустите скрипт в интерактивном терминале."
        )
    create_pre_run_backups()

    json_files = iter_variant_json_files()

    if not json_files:
        log(
            "Не найдено JSON файлов вариантов в: "
            + ", ".join(BOOKS_DIRS)
        )
        return

    log(f"Найдено файлов с вариантами задач: {len(json_files)}")
    selected = select_files_for_run(json_files)
    log(f"К обработке: {len(selected)} файл(ов)")

    total_variants = 0
    total_checked = 0
    total_changed = 0
    total_agree = 0
    total_errors = 0
    changed_by_file: list[tuple[str, int]] = []

    for file_path in selected:
        total_variants += 1
        try:
            file_stats = fix_tasks_in_file(file_path) or {}
        except Exception as exc:
            log(
                f"  → КРИТИЧЕСКАЯ ошибка файла "
                f"{os.path.basename(file_path)}: {exc}"
            )
            total_errors += 1
            continue
        total_checked += int(file_stats.get("checked") or 0)
        changed = int(file_stats.get("changed") or 0)
        total_changed += changed
        total_agree += int(file_stats.get("skipped_agree") or 0)
        total_errors += int(file_stats.get("errors") or 0)
        if changed:
            changed_by_file.append((os.path.basename(file_path), changed))

    log("Скрипт коррекции завершил работу!")
    log("")
    log("=== ИТОГОВЫЙ ОТЧЁТ ===")
    log(f"Вариантов проверено: {total_variants}")
    log(f"Задач просмотрено:   {total_checked}")
    log(f"Без расхождений:     {total_agree}")
    log(f"Задач скорректировано: {total_changed}")
    if changed_by_file:
        log("По файлам:")
        for name, n in changed_by_file:
            log(f"  • {name}: {n}")
    if total_errors:
        log(f"Ошибок/сбоев: {total_errors}")

    report_path = (
        Path(project_root)
        / "backups"
        / f"fix_ai_report_demidova_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.txt"
    )
    try:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            "\n".join(
                [
                    f"variants={total_variants}",
                    f"checked={total_checked}",
                    f"agree={total_agree}",
                    f"changed={total_changed}",
                    f"errors={total_errors}",
                    *[f"{n}\t{c}" for n, c in changed_by_file],
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        log(f"Отчёт сохранён: {report_path}")
    except Exception as exc:
        log(f"Не удалось сохранить отчёт: {exc}")

    if RUN_IMPORT_AFTER and YEARS_ONLY:
        for year in sorted(YEARS_ONLY):
            run_import_demidova_year(int(year))
    elif RUN_IMPORT_AFTER:
        run_import_demidova_year(2026)

    log(
        f"\nИТОГ: проверено вариантов {total_variants}, "
        f"скорректировано задач {total_changed}."
    )


if __name__ == "__main__":
    main()
