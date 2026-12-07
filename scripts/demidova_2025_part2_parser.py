"""Парсинг части 2 (задачи 21–26) сборника Демидова 2025 из OCR PDF.

Также извлекает официальные авторские решения из хвоста книги
(«Возможное решение» / критерии) и умеет импортировать их в
book_task_solutions с solution_source=official.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OCR_DIR = ROOT / "data" / "books" / ".ocr_cache"
KEYS_PATH = ROOT / "data" / "books" / "answer_keys_part2_demidova_2025.json"
KEYS_V16_V30_PATH = ROOT / "data" / "books" / "answer_keys_part2_demidova_2025_v16_v30.json"

VARIANT_BASE_PAGE = 14
PAGES_PER_VARIANT = 7

# Стартовые страницы вариантов (PDF) по заголовкам OCR «ВАРИАНТ N».
VARIANT_START_PAGES: dict[int, int] = {
    1: 14,
    2: 21,
    3: 28,
    4: 35,
    5: 42,
    6: 49,
    7: 56,
    8: 63,
    9: 70,
    10: 77,
    11: 84,
    12: 91,
    13: 98,
    14: 105,
    15: 112,
    16: 120,
    17: 128,
    18: 136,
    19: 144,
    20: 151,
    21: 158,
    22: 165,
    23: 172,
    24: 180,
    25: 187,
    26: 194,
    27: 200,
    28: 207,
    29: 214,
    30: 222,
}

# Часть 2 v16–v18 совпадает с 2026 v(N+10) — можно брать чистые тексты оттуда.
PART2_SHIFT_MATCH: dict[int, int] = {variant: variant + 10 for variant in range(16, 19)}

PART2_BOILERPLATE = re.compile(
    r"(?is)(?:для\s+(?:записи|зanucu|зanuсu|зanиcu)\s+(?:ответ|omeem|umчem|amчem|omaem|wmtemut).*?"
    r"|бланк\s+ответ.*?"
    r"|запишите\s+сначала\s+номер.*?"
    r"|(?:21\s*[-–,]\s*26|21\s*,).*?(?=\S))",
    re.DOTALL,
)
WATERMARK_INLINE = re.compile(
    r"(?is)\s*(?:2025|~?издательство|националь|копирован|допуска|типовые\s+экзам|"
    r"sbor\d+\.me|капит|перепечат|прописью|@).*$",
)
WATERMARK_LINE = re.compile(
    r"(?is)^(?:.*?(?:2025|издатель|националь|копирован|допуска|типовые\s+экзам|"
    r"sbor\d+\.me|капит|перепечат|прописью|школьн).{0,120})$",
)
ANSWER_LINE = re.compile(
    r"(?is)(?:Ответ|Отнет|Отвст|Omeem|omeem)\s*[:;]\s*(.+?)"
    r"(?=(?:Ответ|Отнет|Отвст|Omeem|omeem)\s*[:;]|$)",
)
VARIANT_HEADER = re.compile(r"(?im)^\s*Вариант\s*(\d{1,2})\b")
GARBAGE_ANSWER = re.compile(
    r"(?i)(?:критер|балл|закон\s+ом|формул|теори|обоснован|выполнени|"
    r"приведено|элемент|недостат|издатель|копир|sbor25|допуска|возможн|вариант\s+\d)",
)

TASK21_START = re.compile(
    r"(?is)(?:горизонтальн\w*\s+сосуд|небольш\w*\s+рамк|"
    r"(?:на|ha)\s+фотограф|электрическ\w*\s+цеп.*(?:фотограф|начерт)|"
    r"на\s+рисунк|на\s+рисупк|на\s+v[tт]-диаграмм|на\s+p[tт]-диаграмм|"
    r"плоск\w*\s+(?:воздушн|по[яа]душн)|лёгк\w*\s+нит|"
    r"тонк\w*\s+однородн\w*\s+стержн|к\s+бруску\s+массой|"
    r"если\s+(?:в\s+)?установке|на\s+гладком\s+горизонтальном\s+столе|"
    r"в\s+закрытом\s+сосуд|влажн\w*\s+воздух|"
    r"опишите.*(?:график|диаграмм)|постройте\s+график|"
    r"воспользовавш\w*\s+оборудован|электрометр|"
    r"постоянн\w*\s+количеств\w*\s+одно[ая]томн|"
    r"между\s+двумя\s+металл|в\s+лев\w*\s+половин\w*\s+незаряжен|"
    r"электричк\w*\s+движ|проверь\w*\s+.*часть\s*2)",
)

TASK_ANCHORS: list[tuple[int, re.Pattern[str]]] = [
    (
        22,
        re.compile(
            r"(?i)(?:деревянн\w*\s+лин\w*к|две\s+одинаков\w*\s+(?:пластилин|шарик)|"
            r"прямол\w*\s+движ|столкнулись\s+два|два\s+шарик|"
            r"пластилинов\w*\s+шарик|рисунке\s+показан\w*\s+покоящ|"
            r"стякан\s+налил|заварк|"
            r"однородн\w*\s+шар\s+(?:плавает|действуют)|"
            r"объ[её]м\w*\s+шара|шар\s+.*ртут|"
            r"кастрюл\w*\s+находится)",
        ),
    ),
    (
        23,
        re.compile(
            r"(?i)(?:положительн\w*|заряжен\w+|заряженн\w+\s+частиц|"
            r"грузовик.*(?:начал|имея)|"
            r"какую\s+массу\s+горяч|"
            r"кастрюл\w*|стякан\s+налил|"
            r"мощност\w*\s+кипятильник|теплоёмкостью\s+стякан)",
        ),
    ),
    (
        24,
        re.compile(
            r"(?i)(?:идеальн\w+\s+одно[ая]томн\w+\s+(?:газ|гял)|"
            r"грузовик\s+массой.*(?:мощност|подъ[eё]м|в[ъь]ехать)|"
            r"изменени\w*\s+состояни\w*\s+постоянной\s+массы|"
            r"влажн\w*\s+воздух|"
            r"количеств\w+\s+(?:моль|ве\s+ма)|"
            r"рабоч\w*\s+тел\w*\s+теплов\w*\s+машин|кпд\s+этой\s+теплов)",
        ),
    ),
    (
        25,
        re.compile(
            r"(?i)(?:до\s+(?:замык|знныкан|замнн|чнн|чннлык)|до\s+\S+\s+ключ|"
            r"конденсатор\w*|идеальн\w+\s+вольтметр|"
            r"цепи.*диод|электрическ\w*\s+цеп.*диод|"
            r"качеств\w*\s+рабоч\w*\s+тел\w*|"
            r"переключател\w*\s+в\s+положени|"
            r"изолирован\w*\s+конденсатор|изолштранн)",
        ),
    ),
    (
        26,
        re.compile(
            r"(?i)(?:если\s+(?:в\s+)?установке|(?:na|ha|на)\s+гладком\s+горизон\w*льном\s+столе|"
            r"к\s+бруску\s+массой|тонк\w*\s+однородн\w*\s+стержн|"
            r"горизонтальн\w+\s+столе\s+находится\s+брусок|"
            r"пластилинов\w*\s+шарик|"
            r"тележк\w*\s+.*(?:толкн|грузик)|"
            r"брусок\s+массой\s+M\s*=)",
        ),
    ),
]

# Диапазоны страниц с решениями (PDF) для извлечения ответов 22–26.
VARIANT_SOLUTION_PAGES: dict[int, tuple[int, int]] = {
    1: (234, 240),
    2: (242, 244),
    3: (245, 247),
    4: (248, 250),
    5: (250, 252),
    6: (253, 257),
    7: (257, 259),
    8: (259, 264),
    9: (264, 266),
    10: (266, 268),
    11: (269, 271),
    12: (272, 274),
    13: (275, 277),
    14: (278, 281),
    15: (282, 284),
    16: (285, 287),
    17: (288, 290),
    18: (291, 293),
    19: (294, 297),
    20: (298, 300),
    21: (301, 303),
    22: (304, 306),
    23: (307, 309),
    24: (310, 311),
    25: (312, 315),
    26: (316, 318),
    27: (319, 321),
    28: (322, 324),
    29: (325, 327),
    30: (328, 329),
}

# Жёсткий контракт части 2: ровно 6 заданий с фиксированными номерами.
PART2_OFFICIAL_TASK_NUMBERS: tuple[int, ...] = (21, 22, 23, 24, 25, 26)
PART2_OFFICIAL_TASK_COUNT = len(PART2_OFFICIAL_TASK_NUMBERS)

TASK21_QUALITATIVE: dict[int, str] = {
    1: (
        "поршень сместится вправо; при удалении пробки давление в правой части сосуда "
        "уменьшается до атмосferного, силы перестают удерживать поршень в равновесии"
    ).replace("атмосferного", "атмосферного"),
    2: (
        "поршень сместится влево; при удалении пробки давление в правой части сосуда "
        "уменьшается до атмосферного, силы перестают удерживать поршень в равновесии"
    ),
    3: "рамка повернётся против часовой стрелки вокруг своей плоскости",
    4: "рамка повернётся против часовой стрелки вокруг своей плоскости",
    5: "показания амперметра уменьшатся; показания вольтметра увеличатся",
    6: "показания амперметра уменьшатся; показания вольтметра увеличатся",
    7: "график",
    8: "график",
    9: "график",
    10: "график",
    11: "график",
    12: "график",
    13: "график",
    14: "график",
    15: "график",
}

# Ручные правки ответов, где OCR решений даёт мусор.
ANSWER_OVERRIDES: dict[int, dict[int, str]] = {
    1: {22: "0,05", 23: "2,5·10^6", 24: "350", 25: "1,3", 26: "0,85"},
    2: {22: "20", 23: "2", 24: "7,5", 25: "2,9", 26: "0,05"},
    3: {22: "850", 23: "570", 24: "0,2", 25: "4;13", 26: "1"},
    4: {22: "0,54", 23: "30", 24: "20;10", 25: "0,2", 26: "4"},
    5: {21: "показания амперметра уменьшатся; показания вольтметра увеличатся", 22: "0,2", 23: "71", 24: "21", 25: "4", 26: "4"},
    6: {21: "показания амперметра уменьшатся; показания вольтметра увеличатся", 22: "0,9", 23: "120", 24: "14", 25: "50", 26: "1"},
    7: {22: "5", 23: "2493", 24: "6", 25: "0,05", 26: "1,8"},
    8: {22: "0,3", 23: "5", 24: "2493", 25: "6", 26: "0,05"},
    9: {22: "1600", 23: "1,9·10^5", 24: "1,9", 25: "3,2", 26: "0,15"},
    10: {22: "0,16", 23: "44", 24: "50", 25: "1,54", 26: "10"},
    11: {21: "1,5", 22: "6", 23: "12", 24: "0,28", 25: "0,06", 26: "301"},
    12: {21: "2", 22: "0,3", 23: "0,16", 24: "44", 25: "50", 26: "1,54"},
    # Официальные решения сборника (не путать с битым OCR ключей):
    # 22 — масса растаявшего льда; 23 — энергия в мкДж; 25 — относительная скорость.
    13: {
        22: "210 г",
        23: "0,3 мкДж",
        24: "0,8 кг",
        25: "1 м/с",
        26: "4 м/с²",
    },
    # Официальные решения сборника (не путать с битым OCR ключей):
    # 22 — масса воды; 23 — энергия в нДж; 24 — Δh; 25 — сопротивление стержня.
    14: {
        22: "630 г",
        23: "32 нДж",
        24: "1,1 см",
        25: "0,06 Ом",
        26: "2 м/с²",
    },
    # Официальные решения сборника (не путать с битым OCR ключей):
    # 22 — скорость шариков; 23 — масса воды; 24 — площадь поршня; 25 — тепло в мкДж.
    15: {
        21: "2,5 раз",
        22: "1 м/с",
        23: "0,5 кг",
        24: "(Q-Mg(3h/2+5(H-h)/2))/(5p0(H-h)/2) м²",
        25: "59 мкДж",
        26: "2,2 кг",
    },
}


def load_v16_v30_overrides() -> dict[int, dict[int, str]]:
    if not KEYS_V16_V30_PATH.exists():
        return {}
    raw = json.loads(KEYS_V16_V30_PATH.read_text(encoding="utf-8"))
    return {
        int(variant_str): {int(task_str): str(answer) for task_str, answer in tasks.items()}
        for variant_str, tasks in raw.items()
    }


FALLBACK_KEYWORDS: dict[int, tuple[str, ...]] = {
    22: (r"лин\w*к", r"шар\w*.*ртут", r"покоящ", r"прямол\w*", r"пластилин", r"поезд"),
    23: (r"заряжен\w+", r"положительн\w*", r"альфа[- ]?част", r"радиус\s+этой", r"кастрюл\w*", r"горяч\w*\s+вод", r"стякан"),
    24: (r"одно[ая]томн", r"изменени\w*\s+состояни", r"влажн\w*\s+воздух", r"вляжн\w*\s+воздух", r"кпд\s+этой"),
    25: (r"конденсатор", r"до\s+\S+\s+ключ", r"диод", r"вольтметр", r"батаре"),
    26: (r"(?:na|ha|на)\s+гладком", r"гладк\w*\s+горизон", r"если\s+(?:в\s+)?установке", r"брусок\s+массой", r"тележк", r"даск\w*\s+массой", r"пластилинов\w*\s+шарик"),
}


def fallback_task_text(blob: str, task_number: int) -> str:
    if not blob.strip():
        return ""
    for pattern in FALLBACK_KEYWORDS.get(task_number, ()):
        match = re.search(pattern, blob, flags=re.IGNORECASE)
        if not match:
            continue
        start = match.start()
        end = min(len(blob), start + 900)
        for later in range(task_number + 1, 27):
            for later_pattern in FALLBACK_KEYWORDS.get(later, ()):
                later_match = re.search(later_pattern, blob[start + 40 : end], flags=re.IGNORECASE)
                if later_match:
                    end = min(end, start + 40 + later_match.start())
        chunk = blob[start:end].strip()
        if len(chunk) > 40:
            return chunk
    return ""


def ocr_page(page_number: int) -> str:
    matches = sorted(OCR_DIR.glob(f"demidova_2025_p{page_number}_*.txt"))
    if not matches:
        return ""
    return matches[0].read_text(encoding="utf-8")


def variant_start_page(variant_number: int) -> int:
    if variant_number in VARIANT_START_PAGES:
        return VARIANT_START_PAGES[variant_number]
    return VARIANT_BASE_PAGE + (variant_number - 1) * PAGES_PER_VARIANT


def variant_end_page(variant_number: int) -> int:
    if variant_number + 1 in VARIANT_START_PAGES:
        return VARIANT_START_PAGES[variant_number + 1] - 1
    return variant_start_page(variant_number) + PAGES_PER_VARIANT - 1


def variant_pages(variant_number: int) -> range:
    start = variant_start_page(variant_number)
    end = variant_end_page(variant_number)
    return range(start, end + 1)


def normalize_spaces(text: str) -> str:
    text = text.replace("\u00a0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def strip_watermarks(text: str) -> str:
    cleaned_lines: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            cleaned_lines.append("")
            continue
        trimmed = WATERMARK_INLINE.sub("", line).strip()
        if len(trimmed) >= 25:
            cleaned_lines.append(trimmed)
            continue
        if WATERMARK_LINE.match(stripped) and len(stripped) < 80:
            continue
        cleaned_lines.append(line.rstrip())
    return "\n".join(cleaned_lines)


def clean_part2_blob(text: str) -> str:
    text = PART2_BOILERPLATE.sub("", text, count=1)
    text = strip_watermarks(text)
    text = re.sub(
        r"(?is)полное\s+(?:правил|tznua).{0,200}?(?=деревянн|положительно|идеальн|"
        r"до\s+(?:замык|чнн|знн)|если\s+(?:в\s+)?установке|небольш|горизонтальн|"
        r"на\s+гладком|к\s+бруску|тонк\w+\s+однородн|$)",
        "",
        text,
        count=1,
    )
    text = re.sub(
        r"(?is)пpoзерьmе\s+чmобы\s+кажdый\s+oma?em.*$",
        "",
        text,
    )
    return normalize_spaces(text)


def find_part2_start_page(variant_number: int) -> int | None:
    part2_markers = (
        r"(?i)часть\s*2",
        r"(?i)часть\s*$",
        r"(?i)для\s+з[au][np]ucu\s+(?:omeem|ответ)",
        r"(?i)плоский\s+воздушн",
        r"(?i)электрометр",
        r"(?i)постоянн\w*\s+количеств\w*\s+одно",
        r"(?i)между\s+двумя\s+металл",
    )
    for page in variant_pages(variant_number):
        text = ocr_page(page)
        if any(re.search(marker, text) for marker in part2_markers):
            return page
    pages = list(variant_pages(variant_number))
    if len(pages) >= 2:
        return pages[-2]
    return pages[0] if pages else None


def extract_part2_blob(variant_number: int) -> str:
    start_page = find_part2_start_page(variant_number)
    if start_page is None:
        return ""
    pages = list(variant_pages(variant_number))
    start_idx = pages.index(start_page)
    chunks = [ocr_page(p) for p in pages[start_idx:]]
    blob = "\n".join(chunks)
    match = re.search(r"(?is)часть\s*2", blob)
    if match:
        blob = blob[match.start():]
    return clean_part2_blob(blob)


def anchor_positions(blob: str) -> dict[int, int]:
    positions: dict[int, int] = {}

    task21 = TASK21_START.search(blob)
    if task21:
        positions[21] = task21.start()

    for task_number, pattern in TASK_ANCHORS:
        match = pattern.search(blob)
        if match:
            positions[task_number] = match.start()
    return positions


def infer_task21_start(blob: str, positions: dict[int, int]) -> int | None:
    if 21 in positions:
        return positions[21]
    earliest_other = min(
        (pos for task, pos in positions.items() if task >= 22),
        default=None,
    )
    if earliest_other is not None and earliest_other > 40:
        return 0
    header = re.search(
        r"(?is)(?:часть\s*2.*?)(?:$|\n)",
        blob,
    )
    if header:
        tail = blob[header.end() :].lstrip()
        if len(tail) > 40:
            return header.end()
    return None


def split_part2_tasks(blob: str) -> dict[int, str]:
    """Режет сплошной текст части 2 по маркерам 21–26 в начале строк."""
    if not blob.strip():
        return {}

    result: dict[int, str] = {}
    markers = _task_number_marker_starts(blob)
    if markers:
        for index, (start, task_number) in enumerate(markers):
            end = markers[index + 1][0] if index + 1 < len(markers) else len(blob)
            chunk = blob[start:end].strip()
            chunk = re.sub(
                r"(?m)^[ \t]*(?:№\s*)?2[1-6][ \t]*[.)：:\-—]?[ \t]*\n?",
                "",
                chunk,
                count=1,
            ).strip()
            chunk = _TASK_TITLE_LINE_RE.sub("", chunk, count=1).strip()
            if len(chunk) > 30:
                result[task_number] = chunk
        if len(result) >= 4:
            return result

    # Запасной путь: контентные якоря (номер = ключ якоря, без сдвига индекса).
    positions = anchor_positions(blob)
    start21 = infer_task21_start(blob, positions)
    if start21 is None:
        return result
    positions[21] = start21
    ordered = sorted(positions.items(), key=lambda item: item[1])
    for index, (task_number, start) in enumerate(ordered):
        end = ordered[index + 1][1] if index + 1 < len(ordered) else len(blob)
        chunk = blob[start:end].strip()
        if len(chunk) > 30:
            result.setdefault(task_number, chunk)
    return result


def task_start_pattern(task_number: int) -> re.Pattern[str] | None:
    if task_number == 21:
        return TASK21_START
    for number, pattern in TASK_ANCHORS:
        if number == task_number:
            return pattern
    return None


def fill_missing_tasks(blob: str, tasks: dict[int, str]) -> dict[int, str]:
    filled = dict(tasks)
    for task_number in PART2_OFFICIAL_TASK_NUMBERS:
        if task_number in filled:
            continue
        pattern = task_start_pattern(task_number)
        if pattern is None:
            continue
        match = pattern.search(blob)
        if not match:
            continue
        start = match.start()
        end = len(blob)
        for later in range(task_number + 1, 27):
            later_pattern = task_start_pattern(later)
            if later_pattern is None:
                continue
            later_match = later_pattern.search(blob, pos=start + 20)
            if later_match:
                end = min(end, later_match.start())
        chunk = blob[start:end].strip()
        if len(chunk) > 30:
            filled[task_number] = chunk
    return filled


def extract_part2_texts(variant_number: int) -> dict[int, str]:
    """Тексты №21–26: сплошной blob варианта → ровно 6 слотов."""
    blob = extract_part2_blob(variant_number)
    texts = fill_missing_tasks(blob, split_part2_tasks(blob))
    for task_number in PART2_OFFICIAL_TASK_NUMBERS:
        if task_number not in texts:
            fallback = fallback_task_text(blob, task_number)
            if fallback:
                texts[task_number] = fallback
    for task_number in PART2_OFFICIAL_TASK_NUMBERS:
        if task_number not in texts or not str(texts[task_number]).strip():
            texts[task_number] = (
                f"Задача {task_number}. Текст см. demidova_2025.pdf, "
                f"вариант {variant_number}."
            )
    return {
        num: normalize_spaces(text)
        for num, text in texts.items()
        if num in PART2_OFFICIAL_TASK_NUMBERS and text.strip()
    }


def normalize_answer(raw: str) -> str:
    text = normalize_spaces(raw)
    text = re.split(
        r"(?i)(?:2025|критер|возможн|балл|издатель|копир|капит|вариант\s+\d|"
        r"000\s*\.|~\s*нац)",
        text,
        maxsplit=1,
    )[0]
    text = text.rstrip(".;,")
    text = re.sub(r"^(?:[A-Za-zА-Яа-яё0-9]+\s*=\s*)+", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def is_plausible_answer(answer: str) -> bool:
    if not answer or len(answer) > 120:
        return False
    if GARBAGE_ANSWER.search(answer):
        return False
    if answer.lower() in {"график", "тачtg"}:
        return True
    if re.fullmatch(r"[\W\d\s,.;+\-*·^/\\%]+", answer):
        return len(answer) >= 1
    if re.search(r"[а-яё]{8,}", answer.lower()) and ";" not in answer:
        return False
    return True


def read_solution_pages(start: int, end: int) -> str:
    """Склеивает OCR страниц в один сплошной текст (стыки страниц не режут задачи)."""
    chunks: list[str] = []
    for page in range(start, end + 1):
        text = ocr_page(page)
        if text:
            chunks.append(text.rstrip())
    # Явный перевод строки между страницами, без «склейки» последних/первых слов.
    return "\n".join(chunks)


def answers_from_text(text: str) -> list[str]:
    answers: list[str] = []
    for match in ANSWER_LINE.finditer(text):
        answer = normalize_answer(match.group(1))
        if not answer:
            continue
        if "график" in answer.lower():
            answers.append("график")
            continue
        if not is_plausible_answer(answer):
            continue
        answers.append(answer)
    return answers


def extract_numeric_answers_for_variant(variant_number: int) -> dict[int, str]:
    """Ответы строго по номеру задачи из её блока решения (без сдвига списка)."""
    solutions = extract_official_solutions_for_variant(variant_number)
    mapping: dict[int, str] = {}
    for task_number in PART2_OFFICIAL_TASK_NUMBERS:
        body = solutions.get(task_number) or ""
        found = answers_from_text(body)
        if found:
            mapping[task_number] = found[-1]
    return mapping


def extract_part2_answer_keys() -> dict[str, dict[str, str]]:
    """Ключи части 2: слот N ← ответ задачи N (overrides имеют приоритет)."""
    result: dict[str, dict[str, str]] = {}
    extra_overrides = load_v16_v30_overrides()
    for variant in range(1, 31):
        answers: dict[int, str] = {}
        # 1) OCR из блока решения с тем же task_number
        if variant in VARIANT_SOLUTION_PAGES:
            for task_number, answer in extract_numeric_answers_for_variant(variant).items():
                if task_number in PART2_OFFICIAL_TASK_NUMBERS:
                    answers[task_number] = answer
        # 2) Качественный ответ №21
        qual = TASK21_QUALITATIVE.get(variant)
        if qual:
            answers[21] = qual
        # 3) Ручные overrides / v16–v30 — побеждают OCR
        overrides = dict(ANSWER_OVERRIDES.get(variant, {}))
        overrides.update(extra_overrides.get(variant, {}))
        for task_number, answer in overrides.items():
            if int(task_number) in PART2_OFFICIAL_TASK_NUMBERS:
                answers[int(task_number)] = answer
        # Только 21..26, без посторонних ключей
        filtered = {
            task_number: answers[task_number]
            for task_number in PART2_OFFICIAL_TASK_NUMBERS
            if task_number in answers and str(answers[task_number]).strip()
        }
        if filtered:
            result[str(variant)] = {str(k): v for k, v in filtered.items()}
    return result


def write_part2_answer_keys() -> Path:
    payload = extract_part2_answer_keys()
    KEYS_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return KEYS_PATH


def load_part2_answer_keys(*, regenerate: bool = False) -> dict[int, dict[int, str]]:
    if regenerate or not KEYS_PATH.exists():
        write_part2_answer_keys()
    raw = json.loads(KEYS_PATH.read_text(encoding="utf-8"))
    parsed: dict[int, dict[int, str]] = {}
    for variant_str, tasks in raw.items():
        parsed[int(variant_str)] = {int(task_str): str(answer) for task_str, answer in tasks.items()}
    return parsed


def load_part2_texts_from_2026(reference_variant: int) -> dict[int, str]:
    path = ROOT / "books" / f"demidova_2026_v{reference_variant}.json"
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    for variant in payload.get("variants", []):
        if int(variant.get("variant_number", 0)) != reference_variant:
            continue
        texts: dict[int, str] = {}
        for task in variant.get("tasks", []):
            num = int(task.get("task_number", 0))
            if 21 <= num <= 26:
                text = str(task.get("text") or "").strip()
                if text:
                    texts[num] = text
        return texts
    return {}


def get_part2_for_variant(variant_number: int) -> tuple[dict[int, str], dict[int, str]]:
    ref = PART2_SHIFT_MATCH.get(variant_number)
    if ref:
        texts = load_part2_texts_from_2026(ref)
        if len(texts) >= 4:
            for task_number in range(21, 27):
                if task_number not in texts:
                    texts[task_number] = extract_part2_texts(variant_number).get(
                        task_number, texts.get(task_number, "")
                    )
        else:
            texts = extract_part2_texts(variant_number)
    else:
        texts = extract_part2_texts(variant_number)
    keys = load_part2_answer_keys()
    answers = keys.get(variant_number, {})
    return texts, answers


# ---------------------------------------------------------------------------
# Официальные авторские решения части 2 (конец книги, OCR)
# ---------------------------------------------------------------------------

OFFICIAL_SOLUTIONS_CACHE = (
    ROOT / "data" / "books" / "official_solutions_demidova_2025.json"
)
OFFICIAL_SOLUTIONS_CLEAN_CACHE = (
    ROOT / "data" / "books" / "official_solutions_demidova_2025_clean.json"
)

# «Возможное решение» / OCR-искажения (Волможное, Козможное, Козиожпое, рсшение…).
_SOLUTION_HEADER_CORE = (
    r"[А-Яа-яЁёA-Za-z]\w{0,12}(?:мож|ожп)\w{0,10}"
    r"[\s.:]{1,10}"
    r"\w{0,6}(?:шен|шини|ешен|пеш|реш|ниш|рсш|рuш|решп|решс|реши|раш|репп)\w{0,10}"
)
SOLUTION_CHUNK_START = re.compile(
    r"(?is)"
    r"(?:"
    + _SOLUTION_HEADER_CORE
    + r"|"
    # «Решение» как шапка куска (в т.ч. после «:» в той же строке OCR)
    r"(?:^|\n|:\s*)\s*Решени[ея]\b"
    r")"
)
# «Вариант» / «Варнант» и т.п.; не требуем начала строки — OCR часто сливает с текстом.
VARIANT_IN_SOLUTIONS = re.compile(
    r"(?im)Вар\w{0,10}\s*(\d{1,2})\b"
)
# Внутренние маркеры для дорезания слипшихся кусков (когда < 6 шапок).
_INNER_SOLUTION_MARK = re.compile(
    r"(?is)"
    r"(?:Ответ\s*:[^\n]{0,120})?\s*"
    + _SOLUTION_HEADER_CORE
)
# Задание №26 часто начинается с «Обоснование» без нормальной шапки.
_JUSTIFICATION_START = re.compile(
    r"(?im)(?:^|[\n|:|&]\s*)Обоснован\w*"
)
_STRIP_SOLUTION_HEADER = re.compile(
    r"(?is)^\s*(?:"
    + _SOLUTION_HEADER_CORE
    + r"|"
    r"Решени[ея]\b"
    r")\s*"
)
# Жёсткая отсечка: всё с этой позиции — критерии/таблица баллов, не текст решения.
CRITERIA_CUTOFF = re.compile(
    r"(?is)"
    r"(?:"
    # «Критерии оценивания выполнения задания…» (+ OCR: Критерин пценивнния…)
    r"критер\w{0,10}\s+оцен\w{0,25}(?:\s+\w+){0,6}"
    r"|"
    # «ОТВЕТЫ И КРИТЕРИИ ОЦЕНИВАНИЯ» / «ОТВЕТЫ КРИТЕРИИ…»
    r"ответы?\s+(?:и\s+)?критер\w{0,10}"
    r"|"
    # Ячейка таблицы: «Приведено полное правильное решение…»
    r"приведено\s+полн\w{0,12}\s+(?:правильн\w{0,12}\s+)?решен"
    r"|"
    # Шапка таблицы баллов
    r"баллы\s*[|¦:/]"
    r"|"
    r"баллы\s+содержание"
    r"|"
    r"содержание\s+(?:критер|оцен)"
    r"|"
    r"элемент\w{0,8}\s+ответ"
    r"|"
    # «Окончание таблицы»
    r"окончани\w{0,5}\s+(?:таблиц|пъпэл|тавлиц)"
    r")"
)
# Строка целиком — мусор критериев (для построчной остановки).
CRITERIA_LINE = re.compile(
    r"(?im)^(?:"
    r".{0,20}критер\w{0,10}\s+оцен\w{0,20}.*"
    r"|ответы?\s+(?:и\s+)?критер\w{0,10}.*"
    r"|баллы\s*[|¦:/].*"
    r"|приведено\s+полн\w{0,12}\s+(?:правильн\w{0,12}\s+)?решен.*"
    r"|содержание\s+(?:критер|оцен).*"
    r"|элемент\w{0,8}\s+ответ.*"
    r"|окончани\w{0,5}\s+(?:таблиц|пъпэл).*"
    r"|и\s*\(\s*или\s*\).*"
    r")$"
)
# Обратная совместимость с прежним именем.
CRITERIA_HEADER = CRITERIA_LINE
WATERMARK_TAIL = re.compile(
    r"(?is)\s*(?:©|\(c\))?[\s.]*2025\b.*$"
)
OFFICIAL_WATERMARK_LINE = re.compile(
    r"(?im)^(?:.*?(?:издатель|националь|копирован|допускается|типовые\s+экзам|"
    r"sbor\d+\.me|капит|перепечат|прописью|ооо\s*[«\"]).*)$"
)
MIN_OFFICIAL_SOLUTION_CHARS = 80

# Маркеры номеров заданий в начале строки (после склейки страниц).
_TASK_NUMBER_LINE_RE = re.compile(
    r"(?m)^[ \t]*(?:№\s*)?(?P<num>2[1-6])(?=[ \t]*$|[ \t]*[.)：:\-—]|[ \t]+)"
)
_TASK_TITLE_LINE_RE = re.compile(
    r"(?im)^[ \t]*(?:задание|задани[ея])\s*№?\s*(?P<num>2[1-6])\b"
)


def _slice_variant_solution_blob(full_text: str, variant_number: int) -> str:
    """Вырезает сплошной текст решений варианта: от «Вариант X» до следующего."""
    text = full_text or ""
    matches = list(VARIANT_IN_SOLUTIONS.finditer(text))
    if not matches:
        return text

    start: int | None = None
    end = len(text)
    for index, match in enumerate(matches):
        try:
            found = int(match.group(1))
        except ValueError:
            continue
        if found != variant_number:
            continue
        # Включаем заголовок варианта в срез (удобно для отладки), контент — после него.
        start = match.end()
        for later in matches[index + 1 :]:
            try:
                later_v = int(later.group(1))
            except ValueError:
                continue
            if later_v != variant_number:
                end = later.start()
                break
        break

    if start is None:
        start = 0
        for match in matches:
            try:
                found = int(match.group(1))
            except ValueError:
                continue
            if found < variant_number:
                start = match.end()
            elif found > variant_number:
                end = match.start()
                break

    return text[start:end]


def read_variant_solutions_blob(variant_number: int) -> str:
    """Полный сплошной OCR решений варианта (все страницы блока склеены)."""
    if variant_number not in VARIANT_SOLUTION_PAGES:
        return ""
    start, end = VARIANT_SOLUTION_PAGES[variant_number]
    prev = VARIANT_SOLUTION_PAGES.get(variant_number - 1)
    nxt = VARIANT_SOLUTION_PAGES.get(variant_number + 1)
    # Захват заголовка «Вариант N» и хвоста №26 на соседних страницах.
    if prev is not None:
        read_start = max(1, prev[1] - 1)
    else:
        read_start = max(1, start - 2)
    if nxt is not None:
        read_end = max(end, nxt[0] + 1)
    else:
        read_end = end + 1

    raw = read_solution_pages(read_start, read_end)
    blob = _slice_variant_solution_blob(raw, variant_number)
    if len(blob.strip()) < 200:
        blob = read_solution_pages(start, end)
    return blob


def _cut_criteria_block(text: str) -> str:
    """Обрезает текст на первом маркере критериев оценивания."""
    body = text or ""
    if not body.strip():
        return ""
    match = CRITERIA_CUTOFF.search(body)
    if not match:
        return body
    # Маркер в самом начале — шапка страницы: выкидываем блок критериев
    # до следующего содержательного фрагмента решения.
    if match.start() < 60:
        rest = body[match.end() :]
        resume = re.search(
            r"(?is)(?:возможн\w{0,8}\s+\w{0,12}реш|обоснован|запишем|рассмотрим|ответ\s*:)",
            rest,
        )
        if resume and resume.start() > 0:
            return body[: match.start()] + rest[resume.start() :]
        return body[: match.start()]
    return body[: match.start()]


def clean_official_solution_text(text: str) -> str:
    """Чистит OCR решения: без критериев, водяных знаков и колонтитулов."""
    body = _cut_criteria_block(text or "")
    lines: list[str] = []
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped:
            if lines and lines[-1] != "":
                lines.append("")
            continue
        if CRITERIA_LINE.match(stripped) or CRITERIA_CUTOFF.search(stripped):
            break
        # Номера заданий 21–26 в начале строки — маркеры, не выкидываем как «номер страницы».
        if re.fullmatch(r"2[1-6]", stripped):
            lines.append(stripped)
            continue
        # Прочие короткие числа (номера страниц PDF) — пропускаем.
        if re.fullmatch(r"\d{2,3}", stripped):
            continue
        if OFFICIAL_WATERMARK_LINE.match(stripped) and len(stripped) < 160:
            continue
        stripped = WATERMARK_TAIL.sub("", stripped).strip()
        if not stripped:
            continue
        if (
            re.search(r"(?i)критер|баллы|элемент\s+ответ|оценивани", stripped)
            and len(stripped) < 100
        ):
            break
        lines.append(stripped)
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _task_number_marker_starts(text: str) -> list[tuple[int, int]]:
    """Позиции маркеров №21–26 в начале строк: [(pos, task_number), ...] по порядку."""
    found: list[tuple[int, int]] = []
    seen_at: set[int] = set()
    for pattern in (_TASK_TITLE_LINE_RE, _TASK_NUMBER_LINE_RE):
        for match in pattern.finditer(text or ""):
            try:
                num = int(match.group("num"))
            except (TypeError, ValueError):
                continue
            if num not in PART2_OFFICIAL_TASK_NUMBERS:
                continue
            pos = match.start()
            # Один маркер на позицию (±2 символа).
            if any(abs(pos - prev) <= 2 for prev in seen_at):
                continue
            # Не брать «21» из середины «критерии заданий 21–26».
            line_start = text.rfind("\n", 0, pos) + 1
            prefix = text[line_start:pos]
            if prefix.strip() and not re.fullmatch(r"[№#\s]*", prefix):
                continue
            found.append((pos, num))
            seen_at.add(pos)
    found.sort(key=lambda item: item[0])
    # Оставляем первое вхождение каждого номера (порядок книги).
    ordered: list[tuple[int, int]] = []
    seen_nums: set[int] = set()
    for pos, num in found:
        if num in seen_nums:
            continue
        # Номера должны идти неубывающе; иначе это ложное срабатывание.
        if ordered and num < ordered[-1][1]:
            continue
        ordered.append((pos, num))
        seen_nums.add(num)
    return ordered


def _vozmozhnoe_marker_starts(text: str) -> list[int]:
    """Позиции шапок «Возможное решение» / «Решение» в сплошном тексте."""
    starts: list[int] = []
    for match in SOLUTION_CHUNK_START.finditer(text or ""):
        pos = match.start()
        if text[pos] not in "\n:":
            if pos > 0 and text[pos - 1].isalnum():
                continue
        if not starts or pos - starts[-1] >= 40:
            starts.append(pos)
    return starts


def _strip_chunk_header(chunk: str) -> str:
    chunk = (chunk or "").strip()
    chunk = re.sub(r"^[:\s]+", "", chunk)
    chunk = _STRIP_SOLUTION_HEADER.sub("", chunk, count=1).strip()
    # Снять ведущий маркер номера «21» / «Задание №21».
    chunk = _TASK_TITLE_LINE_RE.sub("", chunk, count=1).strip()
    chunk = re.sub(r"(?m)^[ \t]*(?:№\s*)?2[1-6][ \t]*[.)：:\-—]?[ \t]*\n?", "", chunk, count=1)
    return chunk.strip()


def _split_by_task_number_markers(blob: str) -> dict[int, str]:
    """Нарезка по маркерам 21–26 в начале строк внутри сплошного текста варианта."""
    markers = _task_number_marker_starts(blob)
    if len(markers) < 2:
        return {}
    result: dict[int, str] = {}
    for index, (start, task_number) in enumerate(markers):
        end = markers[index + 1][0] if index + 1 < len(markers) else len(blob)
        chunk = clean_official_solution_text(_strip_chunk_header(blob[start:end]))
        if len(chunk) >= MIN_OFFICIAL_SOLUTION_CHARS:
            result[task_number] = chunk
    return result


def _split_by_vozmozhnoe_sequence(blob: str) -> list[str]:
    """Запасной путь: 6 кусков по порядку шапок «Возможное решение»."""
    text = blob or ""
    starts = _vozmozhnoe_marker_starts(text)
    chunks: list[str] = []
    if starts:
        for index, start in enumerate(starts):
            end = starts[index + 1] if index + 1 < len(starts) else len(text)
            chunk = clean_official_solution_text(_strip_chunk_header(text[start:end]))
            if len(chunk) >= MIN_OFFICIAL_SOLUTION_CHARS:
                chunks.append(chunk)
    # Склеить «Обоснование» + следующее «Решение» (часто хвост №26).
    chunks = _merge_justification_followups(chunks)
    if len(chunks) > PART2_OFFICIAL_TASK_COUNT:
        chunks = chunks[:PART2_OFFICIAL_TASK_COUNT]
    elif 0 < len(chunks) < PART2_OFFICIAL_TASK_COUNT:
        # Дорезать слипшиеся длинные куски по внутренним шапкам.
        rebuilt: list[str] = []
        for chunk in chunks:
            if len(chunk) >= 700:
                rebuilt.extend(_split_oversized_chunk(chunk))
            else:
                rebuilt.append(chunk)
        chunks = _merge_justification_followups(rebuilt)[:PART2_OFFICIAL_TASK_COUNT]
    return chunks


def _split_oversized_chunk(chunk: str) -> list[str]:
    """Дорезает слипшийся OCR-кусок по внутренним шапкам решений."""
    if len(chunk) < 700:
        return [chunk]
    cut_points = [m.start() for m in _INNER_SOLUTION_MARK.finditer(chunk) if m.start() > 60]
    for match in _JUSTIFICATION_START.finditer(chunk):
        pos = match.start()
        if pos > 200 and not any(abs(pos - c) < 30 for c in cut_points):
            prefix = chunk[:pos].lower()
            if "ответ" in prefix[-120:] or len(chunk) - pos >= MIN_OFFICIAL_SOLUTION_CHARS:
                cut_points.append(pos)
    cut_points = sorted(set(cut_points))
    if not cut_points:
        return [chunk]
    parts: list[str] = []
    prev = 0
    for pos in cut_points:
        parts.append(chunk[prev:pos])
        prev = pos
    parts.append(chunk[prev:])
    result: list[str] = []
    for part in parts:
        cleaned = clean_official_solution_text(_strip_chunk_header(part))
        if len(cleaned) >= MIN_OFFICIAL_SOLUTION_CHARS:
            result.append(cleaned)
    return result or [chunk]


def _merge_justification_followups(chunks: list[str]) -> list[str]:
    """Объединяет кусок «Обоснование…» со следующим, если тот — продолжение решения."""
    if len(chunks) < 2:
        return chunks
    merged: list[str] = []
    index = 0
    while index < len(chunks):
        current = chunks[index]
        if (
            index + 1 < len(chunks)
            and re.match(r"(?is)^\s*обоснован\w*", current.lstrip())
            and not re.match(r"(?is)^\s*обоснован\w*", chunks[index + 1].lstrip())
        ):
            follow = chunks[index + 1]
            merged.append(current.rstrip() + "\n\n" + follow.lstrip())
            index += 2
            continue
        merged.append(current)
        index += 1
    return merged


def _annotate_vozmozhnoe_as_task_numbers(blob: str) -> str:
    """Вставляет маркеры 21..26 перед шапками «Возможное решение» по порядку.

    OCR часто не содержит явных номеров заданий; после склейки страниц
    упорядоченные шапки решений = задачи 21–26. Дальнейшая нарезка идёт
    только по regex номеров.
    """
    starts = _vozmozhnoe_marker_starts(blob)
    if len(starts) >= PART2_OFFICIAL_TASK_COUNT:
        starts = starts[:PART2_OFFICIAL_TASK_COUNT]
        out = blob
        for offset in range(len(starts) - 1, -1, -1):
            pos = starts[offset]
            task_number = PART2_OFFICIAL_TASK_NUMBERS[offset]
            out = f"{out[:pos]}\n{task_number}\n{out[pos:]}"
        return out

    # Мало шапок — сначала дорезаем/склеиваем, затем помечаем куски.
    chunks = _split_by_vozmozhnoe_sequence(blob)
    if len(chunks) < PART2_OFFICIAL_TASK_COUNT:
        return blob
    parts: list[str] = []
    for offset, task_number in enumerate(PART2_OFFICIAL_TASK_NUMBERS):
        parts.append(f"{task_number}\n{chunks[offset]}")
    return "\n\n".join(parts)


def parse_official_solutions_from_blob(
    blob: str,
    *,
    variant_number: int,
) -> dict[int, str]:
    """Парсит сплошной текст варианта → ровно ключи 21..26 (без сдвигов)."""
    mapping: dict[int, str] = {}

    # 1) Уже есть явные маркеры 21–26 в начале строк.
    by_numbers = _split_by_task_number_markers(blob)
    if len(by_numbers) == PART2_OFFICIAL_TASK_COUNT:
        mapping = by_numbers
    else:
        # 2) Пометить упорядоченные «Возможное решение» как 21..26 и резать по номерам.
        annotated = _annotate_vozmozhnoe_as_task_numbers(blob)
        mapping = _split_by_task_number_markers(annotated)
        # 3) Добить пустые слоты прямым соответствием индекс→номер (без чужих ответов).
        if len(mapping) < PART2_OFFICIAL_TASK_COUNT:
            seq = _split_by_vozmozhnoe_sequence(blob)
            for offset, task_number in enumerate(PART2_OFFICIAL_TASK_NUMBERS):
                if task_number in mapping:
                    continue
                if offset < len(seq):
                    mapping[task_number] = seq[offset]

    result: dict[int, str] = {}
    for task_number in PART2_OFFICIAL_TASK_NUMBERS:
        chunk = (mapping.get(task_number) or "").strip()
        if not chunk:
            continue
        header = (
            f"Официальное решение (Демидова 2025, вариант {variant_number}, "
            f"задание №{task_number})\n\n"
        )
        result[task_number] = header + chunk
    return result


def extract_official_solutions_for_variant(variant_number: int) -> dict[int, str]:
    """OCR официальных решений №21–26 для одного варианта Демидовой 2025.

    1) Склеивает все страницы блока варианта в сплошной текст
       (от «Вариант X» до следующего варианта).
    2) Режет по маркерам номеров 21–26 в начале строк; иначе — по порядку
       «Возможное решение».
    3) Возвращает словарь ровно с ключами 21..26 (насколько хватило OCR).
    """
    if variant_number not in VARIANT_SOLUTION_PAGES:
        return {}
    blob = read_variant_solutions_blob(variant_number)
    if not blob.strip():
        return {}
    result = parse_official_solutions_from_blob(blob, variant_number=variant_number)
    if len(result) != PART2_OFFICIAL_TASK_COUNT:
        print(
            f"  WARN v{variant_number}: нарезано {len(result)}/"
            f"{PART2_OFFICIAL_TASK_COUNT} решений "
            f"(ожидаются строго {list(PART2_OFFICIAL_TASK_NUMBERS)})"
        )
    return result


def extract_all_official_solutions(
    *,
    variants: range | list[int] | None = None,
) -> dict[str, dict[str, str]]:
    variant_list = list(variants) if variants is not None else list(range(1, 31))
    result: dict[str, dict[str, str]] = {}
    for variant in variant_list:
        solutions = extract_official_solutions_for_variant(int(variant))
        if solutions:
            result[str(variant)] = {
                str(task_number): text for task_number, text in sorted(solutions.items())
            }
    return result


def write_official_solutions_cache(
    payload: dict[str, dict[str, str]] | None = None,
) -> Path:
    data = payload if payload is not None else extract_all_official_solutions()
    OFFICIAL_SOLUTIONS_CACHE.parent.mkdir(parents=True, exist_ok=True)
    OFFICIAL_SOLUTIONS_CACHE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return OFFICIAL_SOLUTIONS_CACHE


def load_official_solutions_cache(
    *,
    regenerate: bool = False,
) -> dict[int, dict[int, str]]:
    if regenerate or not OFFICIAL_SOLUTIONS_CACHE.exists():
        write_official_solutions_cache()
    raw = json.loads(OFFICIAL_SOLUTIONS_CACHE.read_text(encoding="utf-8"))
    parsed: dict[int, dict[int, str]] = {}
    for variant_str, tasks in raw.items():
        parsed[int(variant_str)] = {
            int(task_str): str(text) for task_str, text in tasks.items()
        }
    return parsed


def _ensure_solution_source_column(connection) -> None:
    rows = connection.exec_driver_sql(
        "PRAGMA table_info(book_task_solutions)"
    ).fetchall()
    columns = {row[1] for row in rows}
    if "solution_source" not in columns:
        connection.exec_driver_sql(
            "ALTER TABLE book_task_solutions ADD COLUMN solution_source "
            "VARCHAR(32) NOT NULL DEFAULT 'ai'"
        )


def _load_clean_cache() -> dict[str, str]:
    if not OFFICIAL_SOLUTIONS_CLEAN_CACHE.exists():
        return {}
    try:
        raw = json.loads(OFFICIAL_SOLUTIONS_CLEAN_CACHE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): str(v) for k, v in raw.items() if isinstance(v, str)}


def _save_clean_cache(cache: dict[str, str]) -> None:
    OFFICIAL_SOLUTIONS_CLEAN_CACHE.parent.mkdir(parents=True, exist_ok=True)
    OFFICIAL_SOLUTIONS_CLEAN_CACHE.write_text(
        json.dumps(cache, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _clean_cache_key(raw_text: str, *, variant: int, task_number: int) -> str:
    import hashlib

    digest = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()[:24]
    return f"v{variant}_t{task_number}_{digest}"


def polish_official_solution_text(
    raw_text: str,
    *,
    variant: int,
    task_number: int,
    clean_cache: dict[str, str] | None = None,
    force: bool = False,
) -> str:
    """LLM-нормализация OCR → Markdown; кэш по хэшу сырого текста."""
    from services.llm import (
        polish_official_ocr_solution,
        postprocess_polished_official_solution,
    )

    key = _clean_cache_key(raw_text, variant=variant, task_number=task_number)
    cache = clean_cache if clean_cache is not None else _load_clean_cache()
    if force:
        cache.pop(key, None)
    elif key in cache and cache[key].strip():
        # Повторно прогоняем постобработку — чинит старый кэш без LLM.
        return postprocess_polished_official_solution(
            cache[key],
            variant=variant,
            task_number=task_number,
        )

    polished = polish_official_ocr_solution(
        raw_text,
        variant=variant,
        task_number=task_number,
    )
    cache[key] = polished
    if clean_cache is None:
        _save_clean_cache(cache)
    return polished


def import_official_solutions_to_db(
    *,
    year: int = 2025,
    variants: list[int] | None = None,
    dry_run: bool = False,
    overwrite: bool = True,
    regenerate_cache: bool = False,
    polish_with_llm: bool = True,
    force_polish: bool = False,
    sleep_s: float = 0.4,
) -> dict[str, int]:
    """Сопоставляет OCR-решения с book_tasks и пишет их как official.

    При polish_with_llm=True сырой OCR перед записью нормализуется через LLM
    (читаемый Markdown + LaTeX), результат кэшируется в
    official_solutions_demidova_2025_clean.json.

    При force_polish=True clean-кэш выбранных вариантов игнорируется и
    перезаписывается заново через LLM.
    """
    import time

    from database import (  # локальный импорт: скрипт может грузиться без БД
        BookAuthor,
        BookTask,
        BookTaskSolution,
        SessionLocal,
        SolutionSource,
        sync_engine,
    )

    part2_task_numbers = frozenset(PART2_OFFICIAL_TASK_NUMBERS)

    with sync_engine.begin() as connection:
        _ensure_solution_source_column(connection)

    if regenerate_cache or not OFFICIAL_SOLUTIONS_CACHE.exists():
        cache_payload = extract_all_official_solutions(
            variants=variants if variants is not None else range(1, 31)
        )
        write_official_solutions_cache(cache_payload)
        solutions_map = {
            int(v): {int(t): s for t, s in tasks.items()}
            for v, tasks in cache_payload.items()
        }
    else:
        solutions_map = load_official_solutions_cache()
        if variants is not None:
            wanted = set(variants)
            solutions_map = {
                v: tasks for v, tasks in solutions_map.items() if v in wanted
            }

    stats = {
        "variants": 0,
        "tasks_found": 0,
        "created": 0,
        "updated": 0,
        "skipped": 0,
        "missing_book_task": 0,
        "polished": 0,
        "polish_errors": 0,
        "polish_cache_hits": 0,
        "id_mismatch": 0,
    }

    wanted_variants = set(solutions_map.keys())
    if polish_with_llm:
        if force_polish:
            # Игнор + перезапись: выкидываем ключи выбранных вариантов.
            existing = _load_clean_cache()
            clean_cache = {
                key: value
                for key, value in existing.items()
                if not any(
                    key.startswith(f"v{variant}_t") for variant in wanted_variants
                )
            }
            print(
                f"force-polish: сброшен clean-кэш для вариантов "
                f"{sorted(wanted_variants)} "
                f"(чужих ключей оставлено: {len(clean_cache)})"
            )
        else:
            clean_cache = _load_clean_cache()
    else:
        clean_cache = {}

    db = SessionLocal()
    try:
        for variant, tasks in sorted(solutions_map.items()):
            stats["variants"] += 1
            for task_number, raw_solution in sorted(tasks.items()):
                if task_number not in part2_task_numbers:
                    print(
                        f"  SKIP v{variant} t{task_number}: "
                        "ожидаются только задания 21–26"
                    )
                    stats["skipped"] += 1
                    continue

                stats["tasks_found"] += 1
                # Строго: author + year + variant + task_number (не по id/порядку строк).
                book_task = (
                    db.query(BookTask)
                    .filter(
                        BookTask.book_author == BookAuthor.DEMIDOVA,
                        BookTask.book_year == int(year),
                        BookTask.variant_number == int(variant),
                        BookTask.task_number == int(task_number),
                    )
                    .one_or_none()
                )
                if book_task is None:
                    stats["missing_book_task"] += 1
                    print(
                        f"  MISSING BookTask demidova/{year} "
                        f"v{variant} t{task_number}"
                    )
                    continue

                # Защита от ошибочной строки: сверяем поля объекта, не только WHERE.
                if (
                    int(book_task.variant_number) != int(variant)
                    or int(book_task.task_number) != int(task_number)
                    or book_task.book_author != BookAuthor.DEMIDOVA
                    or int(book_task.book_year) != int(year)
                ):
                    stats["id_mismatch"] += 1
                    print(
                        f"  ID MISMATCH: искали v{variant} t{task_number}, "
                        f"получили BookTask id={book_task.id} "
                        f"v{book_task.variant_number} t{book_task.task_number}"
                    )
                    continue

                target_book_task_id = int(book_task.id)

                # Задачи из AI-override списка не импортируем из книги.
                from services.demidova_ai_overrides import is_ai_override_task

                if is_ai_override_task(int(variant), int(task_number)):
                    stats["skipped"] += 1
                    print(
                        f"  SKIP official (AI override) "
                        f"v{variant} t{task_number}"
                    )
                    continue

                solution_text = raw_solution
                if polish_with_llm and not dry_run:
                    cache_key = _clean_cache_key(
                        raw_solution, variant=variant, task_number=task_number
                    )
                    had_cache = (
                        not force_polish
                        and cache_key in clean_cache
                        and bool(clean_cache[cache_key].strip())
                    )
                    try:
                        solution_text = polish_official_solution_text(
                            raw_solution,
                            variant=variant,
                            task_number=task_number,
                            clean_cache=clean_cache,
                            force=force_polish,
                        )
                        clean_cache[cache_key] = solution_text
                        if had_cache:
                            stats["polish_cache_hits"] += 1
                        else:
                            stats["polished"] += 1
                            if sleep_s > 0:
                                time.sleep(sleep_s)
                    except Exception as exc:  # noqa: BLE001
                        stats["polish_errors"] += 1
                        print(
                            f"  WARN polish v{variant} t{task_number}: "
                            f"{type(exc).__name__}: {exc} — сохраняю сырой OCR"
                        )
                        solution_text = raw_solution

                if dry_run:
                    stats["skipped"] += 1
                    continue

                row = (
                    db.query(BookTaskSolution)
                    .filter(BookTaskSolution.book_task_id == target_book_task_id)
                    .one_or_none()
                )
                if row is None:
                    db.add(
                        BookTaskSolution(
                            book_task_id=target_book_task_id,
                            solution_text=solution_text,
                            solution_source=SolutionSource.OFFICIAL.value,
                        )
                    )
                    stats["created"] += 1
                    print(
                        f"  CREATE official → BookTask id={target_book_task_id} "
                        f"v{variant} t{task_number}"
                    )
                    continue

                if (
                    not overwrite
                    and (row.solution_text or "").strip()
                    and getattr(row, "solution_source", "")
                    == SolutionSource.OFFICIAL.value
                ):
                    stats["skipped"] += 1
                    continue

                if int(row.book_task_id) != target_book_task_id:
                    stats["id_mismatch"] += 1
                    print(
                        f"  ID MISMATCH on update: solution row "
                        f"book_task_id={row.book_task_id} ≠ {target_book_task_id}"
                    )
                    continue

                row.solution_text = solution_text
                row.solution_source = SolutionSource.OFFICIAL.value
                stats["updated"] += 1
                print(
                    f"  UPDATE official → BookTask id={target_book_task_id} "
                    f"v{variant} t{task_number}"
                )

        if polish_with_llm:
            _save_clean_cache(clean_cache)
        if not dry_run:
            db.commit()
    finally:
        db.close()

    return stats
