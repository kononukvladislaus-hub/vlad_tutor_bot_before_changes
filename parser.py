#!/usr/bin/env python3
from __future__ import annotations

import argparse
import math
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from sqlalchemy import func
from sqlalchemy.orm import Session

from database import Base, SessionLocal, Task, TaskSubject, Topic, kes_code_to_sort_order, sync_engine

load_dotenv()

QUESTIONS_URL = "https://ege.fipi.ru/bank/questions.php"
INDEX_URL = "https://ege.fipi.ru/bank/index.php"
BASE_SITE_URL = "https://ege.fipi.ru/"
MEDIA_DIR = Path(__file__).resolve().parent / "static" / "media"
LEGACY_MEDIA_DIR = Path(__file__).resolve().parent / "web_app" / "public" / "fipi_media"
MEDIA_PUBLIC_PREFIX = "/media"
LEGACY_MEDIA_PUBLIC_PREFIX = "/fipi_media"

DEFAULT_PROJ_PHYSICS = "BA1F39653304A5B041B656915DC36B38"  # Физика ЕГЭ
DEFAULT_PROJ_MATH_BASIC = "E040A72A1A3DABA14C90C97E0B6EE7DC"  # Математика. Базовый уровень
DEFAULT_PROJ_MATH = "AC437B34557F88EA4115D2F374B0A07B"  # Математика. Профильный уровень
BANK_ROOT_URL = "https://ege.fipi.ru/bank/"
DEFAULT_PROJ = DEFAULT_PROJ_PHYSICS

PROFILE_MATH_NAV_MARKER = "Профильный уровень"
BASIC_MATH_NAV_MARKER = "Базовый уровень"
PROFILE_MATH_QKIND_MARKERS = frozenset({"ILI_STD_SELECTONE", "ILI_STD_FULL"})
BASIC_MATH_QKIND_MARKERS = frozenset({"ILI_STD_SELECTN", "ILI_EXT_ACCORD"})

PROJ_TO_SUBJECT: dict[str, TaskSubject] = {
    DEFAULT_PROJ_PHYSICS: TaskSubject.PHYSICS,
    DEFAULT_PROJ_MATH: TaskSubject.MATH,
    DEFAULT_PROJ_MATH_BASIC: TaskSubject.MATH,
    "E040A72A1A3DABA14C90C97E0B6EE7DC8": TaskSubject.MATH,
    "AC437B10283C30B342813589B958B12A": TaskSubject.MATH,
}
REQUEST_DELAY = 0.3
DEFAULT_PAGE_SIZE = 10

SHOW_PICTURE_PATTERNS = (
    re.compile(r"ShowPictureQ\s*\(\s*['\"]([^'\"]+)['\"]"),
    re.compile(r"ShowPictureQ2WH\s*\(\s*['\"]([^'\"]+)['\"]\s*,\s*['\"]([^'\"]+)['\"]"),
    re.compile(r"ShowPictureQ3WH\s*\(\s*['\"]([^'\"]+)['\"]\s*,\s*['\"]([^'\"]+)['\"]"),
    re.compile(r"ShowPictureQ2\s*\(\s*['\"]([^'\"]+)['\"]\s*,\s*['\"]([^'\"]+)['\"]"),
    re.compile(r"ShowPictureQ3\s*\(\s*['\"]([^'\"]+)['\"]\s*,\s*['\"]([^'\"]+)['\"]"),
)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:153.0) "
        "Gecko/20100101 Firefox/153.0"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br, zstd",
    "Content-Type": "application/x-www-form-urlencoded",
    "Origin": "https://ege.fipi.ru",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "iframe",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "same-origin",
    "Priority": "u=4",
}


@dataclass
class ParsedQuestion:
    task_id: int
    topic_id: int | None
    content_html: str
    answer: str | None


@dataclass
class ThemeItem:
    code: str
    name: str


class FipiParser:
    def __init__(
        self,
        proj: str = DEFAULT_PROJ,
        subject: TaskSubject | None = None,
        page_size: int = DEFAULT_PAGE_SIZE,
        verify_ssl: bool = True,
        cookie: str | None = None,
    ) -> None:
        self.proj = proj
        self.subject = subject or PROJ_TO_SUBJECT.get(proj, TaskSubject.PHYSICS)
        self.page_size = page_size
        self.verify_ssl = verify_ssl
        self.session = requests.Session()
        self.session.headers.update(HEADERS)
        self.session.headers["Referer"] = f"{INDEX_URL}?proj={self.proj}"

        if cookie:
            self.session.headers["Cookie"] = cookie
        elif os.getenv("FIPI_COOKIE"):
            self.session.headers["Cookie"] = os.getenv("FIPI_COOKIE", "")

        self.theme_registry: dict[str, int] = {}
        MEDIA_DIR.mkdir(parents=True, exist_ok=True)
        LEGACY_MEDIA_DIR.mkdir(parents=True, exist_ok=True)

        if self.subject == TaskSubject.MATH and self.proj in {
            DEFAULT_PROJ_MATH_BASIC,
            "E040A72A1A3DABA14C90C97E0B6EE7DC8",
            "AC437B10283C30B342813589B958B12A",
        }:
            resolved_profile_proj = self.resolve_profile_math_proj()
            if resolved_profile_proj:
                print(
                    f"[WARN] proj {self.proj} относится к базовой/устаревшей "
                    f"математике, переключаюсь на профильную: {resolved_profile_proj}"
                )
                self.proj = resolved_profile_proj
                self.session.headers["Referer"] = f"{INDEX_URL}?proj={self.proj}"

    @classmethod
    def resolve_profile_math_proj(cls, verify_ssl: bool = True) -> str | None:
        session = requests.Session()
        session.headers.update(HEADERS)
        session.verify = verify_ssl
        try:
            response = session.get(BANK_ROOT_URL, timeout=30)
            response.raise_for_status()
        except requests.RequestException as exc:
            print(f"[WARN] Не удалось загрузить список предметов FIPI: {exc}")
            return DEFAULT_PROJ_MATH

        html = cls._decode_html(response.content)
        match = re.search(
            r'selectProject\("([A-F0-9]+)"\)"[^>]*>\s*Математика\.\s*Профильный уровень',
            html,
            flags=re.IGNORECASE,
        )
        if match:
            return match.group(1)

        soup = BeautifulSoup(html, "html.parser")
        for item in soup.select("li[onclick*='selectProject']"):
            text = item.get_text(" ", strip=True)
            if "Математика" in text and "Профильный" in text:
                onclick = item.get("onclick", "")
                proj_match = re.search(r'selectProject\("([A-F0-9]+)"\)', onclick)
                if proj_match:
                    return proj_match.group(1)

        return DEFAULT_PROJ_MATH

    @staticmethod
    def _extract_qkind_values(html: str) -> set[str]:
        soup = BeautifulSoup(html, "html.parser")
        return {
            (checkbox.get("value") or "").strip()
            for checkbox in soup.find_all("input", attrs={"name": "qkind", "type": "checkbox"})
            if (checkbox.get("value") or "").strip()
        }

    @classmethod
    def validate_profile_math_bank(cls, html: str, proj: str) -> None:
        if "Ошибка:" in html:
            raise ValueError(f"FIPI вернул ошибку для proj={proj}")

        soup = BeautifulSoup(html, "html.parser")
        nav = soup.select_one(".proj-nav-panel")
        nav_text = nav.get_text(" ", strip=True) if nav else ""

        if BASIC_MATH_NAV_MARKER in nav_text:
            raise ValueError(
                "Выбран банк базовой математики, нужен профильный уровень. "
                f"proj={proj}, nav='{nav_text}'"
            )

        if PROFILE_MATH_NAV_MARKER not in nav_text:
            raise ValueError(
                "Не удалось подтвердить профильную математику по заголовку банка. "
                f"proj={proj}, nav='{nav_text}'"
            )

        qkind_values = cls._extract_qkind_values(html)
        if not PROFILE_MATH_QKIND_MARKERS.issubset(qkind_values):
            raise ValueError(
                "Фильтры типов заданий не соответствуют профильной математике "
                f"(ожидались {sorted(PROFILE_MATH_QKIND_MARKERS)}, получено "
                f"{sorted(qkind_values)})."
            )

        if BASIC_MATH_QKIND_MARKERS.intersection(qkind_values):
            raise ValueError(
                "Обнаружены фильтры базовой математики "
                f"{sorted(BASIC_MATH_QKIND_MARKERS.intersection(qkind_values))}."
            )

        theme_count = len(
            soup.find_all("input", attrs={"name": "theme", "type": "checkbox"})
        )
        if theme_count == 0:
            raise ValueError("На странице профильной математики не найдены темы КЭС.")

        print(
            f"[INFO] Проверка профильной математики пройдена: "
            f"{nav_text}, тем КЭС: {theme_count}, "
            f"типы заданий: {', '.join(sorted(qkind_values))}"
        )

    def init_session(self) -> None:
        try:
            response = self.session.get(
                INDEX_URL,
                params={"proj": self.proj},
                timeout=30,
                verify=self.verify_ssl,
            )
            response.raise_for_status()
            html = self._decode_html(response.content)
            resolved_proj = self._extract_proj_from_index(html)
            if resolved_proj and resolved_proj != self.proj:
                print(
                    f"[INFO] proj уточнён с {self.proj} на {resolved_proj} "
                    f"(значение из index.php)"
                )
                self.proj = resolved_proj
                self.session.headers["Referer"] = f"{INDEX_URL}?proj={self.proj}"

            self._init_questions_frame()
            print(
                f"[INFO] Сессия инициализирована для proj={self.proj} "
                f"({self.subject.value})"
            )
        except requests.RequestException as exc:
            print(f"[WARN] Не удалось инициализировать сессию: {exc}")

    def _extract_proj_from_index(self, html: str) -> str | None:
        soup = BeautifulSoup(html, "html.parser")
        proj_input = soup.find("input", attrs={"name": "proj"})
        if proj_input is None:
            return None

        value = (proj_input.get("value") or "").strip()
        return value or None

    def _init_questions_frame(self) -> None:
        try:
            response = self.session.get(
                QUESTIONS_URL,
                params={
                    "proj": self.proj,
                    "init_filter_themes": "1",
                },
                timeout=30,
                verify=self.verify_ssl,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            print(f"[WARN] Не удалось инициализировать questions.php: {exc}")

    def _log_prefix(self) -> str:
        return f"[PARSING {self.subject.value.upper()}]"

    def fetch_index_html(self) -> str | None:
        try:
            response = self.session.get(
                INDEX_URL,
                params={"proj": self.proj},
                timeout=30,
                verify=self.verify_ssl,
            )
            response.raise_for_status()
            return self._decode_html(response.content)
        except requests.RequestException as exc:
            print(f"[ERROR] Не удалось загрузить index.php: {exc}")
            return None

    def parse_themes(self, html: str) -> list[ThemeItem]:
        soup = BeautifulSoup(html, "html.parser")
        themes: list[ThemeItem] = []

        for checkbox in soup.find_all("input", attrs={"name": "theme", "type": "checkbox"}):
            code = (checkbox.get("value") or "").strip()
            if not code:
                continue

            label = checkbox.find_parent("label")
            label_text = label.get_text(" ", strip=True) if label else code
            name = label_text if label_text else code
            themes.append(ThemeItem(code=code, name=name))

        themes.sort(key=lambda item: [int(part) for part in item.code.split(".") if part.isdigit()])
        return themes

    def upsert_topics(self, db: Session, themes: list[ThemeItem]) -> None:
        next_id = (db.query(func.max(Topic.id)).scalar() or 0) + 1

        for theme in themes:
            parent_code = theme.code.rpartition(".")[0]
            parent_id = self.theme_registry.get(parent_code)

            topic = (
                db.query(Topic)
                .filter(Topic.name == theme.name, Topic.subject == self.subject)
                .first()
            )
            sort_order = kes_code_to_sort_order(theme.code)
            if topic is None:
                topic = Topic(
                    id=next_id,
                    name=theme.name,
                    subject=self.subject,
                    code=theme.code,
                    sort_order=sort_order,
                    parent_id=parent_id,
                )
                db.add(topic)
                print(
                    f"[TOPIC] Создана тема [{self.subject.value}]: "
                    f"{theme.name} (id={next_id}, code={theme.code})"
                )
                next_id += 1
            else:
                topic.parent_id = parent_id
                topic.code = theme.code
                topic.sort_order = sort_order

            self.theme_registry[theme.code] = topic.id

        db.commit()

    def build_form_data(
        self,
        theme_codes: list[str] | None,
        page: int,
    ) -> dict[str, str]:
        if theme_codes:
            theme_value = ",".join(theme_codes)
        else:
            theme_value = ",".join(self.theme_registry.keys())

        return {
            "search": "1",
            "pagesize": str(self.page_size),
            "page": str(page),
            "proj": self.proj,
            "theme": theme_value,
            "qlevel": "",
            "qkind": "",
            "qsstruct": "",
            "qpos": "",
            "qid": "",
            "zid": "",
            "solved": "",
            "favorite": "",
            "blind": "",
        }

    def fetch_questions_html(self, form_data: dict[str, str]) -> str | None:
        try:
            response = self.session.post(
                QUESTIONS_URL,
                data=form_data,
                timeout=30,
                verify=self.verify_ssl,
            )
            response.raise_for_status()
            html = self._decode_html(response.content)
            error_message = self._extract_error_message(html)
            if error_message:
                theme = form_data.get("theme", "")
                print(
                    f"{self._log_prefix()} Ошибка FIPI для theme={theme}: "
                    f"{error_message}"
                )
                return None
            return html
        except requests.RequestException as exc:
            print(f"[ERROR] POST questions.php failed: {exc}")
            return None

    @staticmethod
    def _extract_error_message(html: str) -> str | None:
        if "Ошибка:" not in html and "ошибка:" not in html.lower():
            return None

        match = re.search(r"Ошибка:\s*(.+?)(?:</|$)", html, flags=re.IGNORECASE | re.DOTALL)
        if match:
            return re.sub(r"\s+", " ", match.group(1)).strip()

        text = BeautifulSoup(html, "html.parser").get_text(" ", strip=True)
        if "Ошибка:" in text:
            return text.split("Ошибка:", 1)[1].strip()
        return "Неизвестная ошибка FIPI"

    def parse_pagination(self, html: str) -> tuple[int, int, int]:
        match = re.search(r"setQCount\s*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", html)
        if not match:
            return 0, 0, self.page_size
        total, current_page, page_size = map(int, match.groups())
        return total, current_page, page_size

    def parse_questions(
        self,
        html: str,
        db: Session,
        default_topic_id: int | None = None,
    ) -> list[ParsedQuestion]:
        soup = BeautifulSoup(html, "html.parser")
        parsed: list[ParsedQuestion] = []

        for qblock in soup.select("div.qblock"):
            task_id = self._extract_task_id(qblock)
            if task_id is None:
                continue

            topic_id = self._extract_topic_id(qblock, db) or default_topic_id
            content_node = qblock.select_one("td.cell_0")
            if content_node is None:
                continue

            content_html = self._extract_question_html(qblock, task_id)
            parsed.append(
                ParsedQuestion(
                    task_id=task_id,
                    topic_id=topic_id,
                    content_html=content_html,
                    answer=None,
                )
            )

        return parsed

    def save_questions(
        self,
        db: Session,
        questions: list[ParsedQuestion],
        update_existing: bool = False,
    ) -> int:
        saved = 0
        for question in questions:
            existing = db.get(Task, question.task_id)
            if existing is not None:
                if existing.subject != self.subject:
                    print(
                        f"[WARN] Задача {question.task_id} уже есть для предмета "
                        f"{existing.subject.value}, пропуск"
                    )
                    continue
                if update_existing:
                    existing.content_html = question.content_html
                    if question.answer is not None:
                        existing.answer = question.answer
                    saved += 1
                continue
            if question.topic_id is None:
                print(f"[WARN] Пропуск задачи {question.task_id}: тема не определена")
                continue

            db.add(
                Task(
                    id=question.task_id,
                    topic_id=question.topic_id,
                    subject=self.subject,
                    content_html=question.content_html,
                    answer=question.answer,
                )
            )
            saved += 1

        try:
            db.commit()
        except Exception as exc:
            db.rollback()
            print(f"[WARN] Ошибка сохранения пачки задач: {exc}")
            return 0

        return saved

    def parse_theme_group(
        self,
        db: Session,
        theme_label: str,
        theme_codes: list[str],
        default_topic_id: int | None = None,
        update_existing: bool = False,
    ) -> int:
        total_saved = 0
        page = 0
        total_count = 0
        theme_param = ",".join(theme_codes)

        print(
            f"{self._log_prefix()} Тема {theme_label}: запрос proj={self.proj}, "
            f"theme={theme_param}"
        )

        while True:
            form_data = self.build_form_data(theme_codes, page)
            html = self.fetch_questions_html(form_data)
            if not html:
                break

            questions = self.parse_questions(
                html,
                db,
                default_topic_id=default_topic_id,
            )
            saved = self.save_questions(db, questions, update_existing=update_existing)
            total_saved += saved

            total_count, current_page, page_size = self.parse_pagination(html)
            print(
                f"{self._log_prefix()} Тема {theme_label}: страница {page + 1}, "
                f"найдено {len(questions)} задач, сохранено {saved}, "
                f"всего по теме {total_count}"
            )

            if not questions:
                break

            max_page = math.ceil(total_count / page_size) if total_count and page_size else 1
            if page + 1 >= max_page:
                break

            page += 1
            time.sleep(REQUEST_DELAY)

        print(
            f"{self._log_prefix()} Тема {theme_label}: итого сохранено "
            f"{total_saved} новых задач"
        )
        return total_saved

    def run(self, themes_filter: list[str] | None = None, update_existing: bool = False) -> None:
        Base.metadata.create_all(sync_engine)
        from database import _migrate_subject_columns

        with sync_engine.begin() as connection:
            _migrate_subject_columns(connection)

        self.init_session()

        db = SessionLocal()
        try:
            index_html = self.fetch_index_html()
            if not index_html:
                return

            if self.subject == TaskSubject.MATH:
                try:
                    self.validate_profile_math_bank(index_html, self.proj)
                except ValueError as exc:
                    print(f"[ERROR] {exc}")
                    return

            themes = self.parse_themes(index_html)
            if not themes:
                print("[ERROR] Не удалось извлечь темы из index.php")
                return

            if themes_filter:
                themes = [theme for theme in themes if theme.code in themes_filter]

            self.upsert_topics(db, themes)
            print(
                f"{self._log_prefix()} Тем в базе: {len(self.theme_registry)} "
                f"(proj={self.proj})"
            )

            total_saved = 0
            groups = self._build_theme_groups(themes, themes_filter)

            for index, (theme_label, theme_codes) in enumerate(groups, start=1):
                default_topic_id = self.theme_registry.get(theme_codes[0])
                print(
                    f"{self._log_prefix()} [{index}/{len(groups)}] "
                    f"Старт темы {theme_label}"
                )
                total_saved += self.parse_theme_group(
                    db,
                    theme_label,
                    theme_codes,
                    default_topic_id=default_topic_id,
                    update_existing=update_existing,
                )
                time.sleep(REQUEST_DELAY)

            print(
                f"{self._log_prefix()} [DONE] Всего новых задач сохранено: "
                f"{total_saved}"
            )
        finally:
            db.close()

    def _build_theme_groups(
        self,
        themes: list[ThemeItem],
        themes_filter: list[str] | None,
    ) -> list[tuple[str, list[str]]]:
        if themes_filter:
            selected = [theme for theme in themes if theme.code in themes_filter]
            return [(theme.code, [theme.code]) for theme in selected]

        return [(theme.code, [theme.code]) for theme in themes]

    def _extract_task_id(self, qblock: BeautifulSoup) -> int | None:
        qblock_id = qblock.get("id", "")
        if qblock_id.startswith("q") and len(qblock_id) > 1:
            return self._hex_to_int(qblock_id[1:])

        id_text = qblock.select_one("div.id-text span.canselect")
        if id_text:
            return self._hex_to_int(id_text.get_text(strip=True))

        form = qblock.find("form", id=re.compile(r"^checkform"))
        if form and form.get("id", "").startswith("checkform"):
            return self._hex_to_int(form["id"].replace("checkform", "", 1))

        return None

    def _extract_topic_id(self, qblock: BeautifulSoup, db: Session) -> int | None:
        info_block = qblock.find_next("div", class_="task-info-panel")
        if info_block is None:
            return None

        for row in info_block.select("tr"):
            name_cell = row.find("td", class_="param-name")
            value_cell = row.find("td", class_="param-row")
            if not name_cell or not value_cell:
                continue

            label = name_cell.get_text(" ", strip=True).replace("\xa0", " ")
            if not label.startswith("КЭС"):
                continue

            kes_text = value_cell.get_text(" ", strip=True)
            code = kes_text.split()[0] if kes_text else ""
            if code in self.theme_registry:
                return self.theme_registry[code]

            topic = (
                db.query(Topic)
                .filter(Topic.name.contains(code), Topic.subject == self.subject)
                .first()
            )
            if topic:
                return topic.id

        return None

    def _extract_question_html(self, qblock: BeautifulSoup, task_id: int) -> str:
        parts: list[str] = []

        content_node = qblock.select_one("td.cell_0")
        if content_node is not None:
            parts.append(self._prepare_question_html(content_node, task_id))

        variants_html = self._extract_variants_html(qblock)
        if variants_html:
            parts.append(variants_html)

        return "\n".join(part for part in parts if part.strip())

    def _extract_variants_html(self, qblock: BeautifulSoup) -> str:
        variants_block = qblock.select_one("td.varinats-block")
        if variants_block is None:
            return ""

        node = BeautifulSoup(str(variants_block), "html.parser")
        block = node.select_one("td.varinats-block") or node

        for tag in block.find_all(["input", "script", "a"]):
            tag.decompose()

        for tag in block.find_all(True):
            for attr in ("onclick", "onchange", "style"):
                if attr in tag.attrs:
                    del tag[attr]

        cleaned = block.decode_contents().strip()
        if not cleaned:
            return ""

        return f'<div class="fipi-variants">{cleaned}</div>'

    def _prepare_question_html(self, content_node: BeautifulSoup, task_id: int) -> str:
        node = BeautifulSoup(str(content_node), "html.parser")
        root = node.select_one("td") or node
        self._replace_picture_scripts(root, task_id)
        self._download_existing_images(root, task_id)
        self._sanitize_display_attributes(root)
        html = root.decode_contents()
        from parsers.mathml_converter import convert_fipi_html

        html, _ = convert_fipi_html(html)
        return html

    def _sanitize_display_attributes(self, node: BeautifulSoup) -> None:
        for tag in node.find_all(True):
            for attr in ("bgcolor", "background", "style"):
                if attr in tag.attrs:
                    del tag[attr]

    def _replace_picture_scripts(self, node: BeautifulSoup, task_id: int) -> None:
        image_index = 1

        for script in list(node.find_all("script")):
            script_code = script.get_text(" ", strip=True)
            image_paths: list[str] = []

            for pattern in SHOW_PICTURE_PATTERNS:
                for match in pattern.finditer(script_code):
                    image_paths.append(match.group(1))

            if not image_paths:
                continue

            for image_path in image_paths:
                public_path = self._store_image(image_path, task_id, image_index)
                img_tag = node.new_tag(
                    "img",
                    src=public_path,
                    alt=f"FIPI image {image_index}",
                    loading="lazy",
                )
                script.insert_before(img_tag)
                image_index += 1

            script.decompose()

    def _download_existing_images(self, node: BeautifulSoup, task_id: int) -> None:
        image_index = 100
        for img in node.find_all("img"):
            src = (img.get("src") or "").strip()
            if not src:
                continue
            if src.startswith(f"{MEDIA_PUBLIC_PREFIX}/") or src.startswith(
                f"{LEGACY_MEDIA_PUBLIC_PREFIX}/"
            ):
                continue
            public_path = self._store_image(src, task_id, image_index)
            img["src"] = public_path
            img["loading"] = "lazy"
            image_index += 1

    def _resolve_image_url(self, raw_path: str) -> str:
        raw_path = raw_path.strip()
        if raw_path.startswith(("http://", "https://")):
            return raw_path
        if raw_path.startswith("//"):
            return f"https:{raw_path}"
        return urljoin(BASE_SITE_URL, raw_path.lstrip("/"))

    def _store_image(self, raw_path: str, task_id: int, image_index: int) -> str:
        absolute_url = self._resolve_image_url(raw_path)
        extension = self._guess_extension(absolute_url)
        filename = f"task_{task_id}_{image_index}{extension}"
        destination = MEDIA_DIR / filename
        public_path = f"{MEDIA_PUBLIC_PREFIX}/{filename}"

        if destination.exists():
            return public_path

        self.download_image(absolute_url, destination)
        return public_path

    def download_image(self, image_url: str, destination: Path) -> bool:
        try:
            response = self.session.get(
                image_url,
                timeout=30,
                verify=self.verify_ssl,
                stream=True,
            )
            response.raise_for_status()
            destination.write_bytes(response.content)
            return True
        except requests.RequestException as exc:
            print(f"[WARN] Не удалось скачать {image_url}: {exc}")
            return False

    @staticmethod
    def _decode_html(content: bytes) -> str:
        for encoding in ("cp1251", "utf-8"):
            try:
                return content.decode(encoding)
            except UnicodeDecodeError:
                continue
        return content.decode("utf-8", errors="replace")

    @staticmethod
    def _hex_to_int(value: str) -> int | None:
        value = value.strip()
        if not value:
            return None
        try:
            return int(value, 16)
        except ValueError:
            return None

    @staticmethod
    def _guess_extension(url: str) -> str:
        path = urlparse(url).path.lower()
        for ext in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"):
            if path.endswith(ext):
                return ext
        return ".png"


def main() -> None:
    parser = argparse.ArgumentParser(description="Парсер открытого банка ФИПИ")
    parser.add_argument(
        "--proj",
        default=os.getenv("FIPI_PROJ", DEFAULT_PROJ),
        help="ID проекта предмета на ege.fipi.ru "
        f"(физика: {DEFAULT_PROJ_PHYSICS}, "
        f"проф. математика: {DEFAULT_PROJ_MATH}, "
        f"баз. математика: {DEFAULT_PROJ_MATH_BASIC})",
    )
    parser.add_argument(
        "--subject",
        choices=[item.value for item in TaskSubject],
        default=None,
        help="Предмет для импорта (по умолчанию определяется по --proj)",
    )
    parser.add_argument(
        "--page-size",
        type=int,
        default=int(os.getenv("FIPI_PAGE_SIZE", DEFAULT_PAGE_SIZE)),
        help="Размер страницы (pagesize)",
    )
    parser.add_argument(
        "--theme",
        action="append",
        dest="themes",
        help="Код темы КЭС, например 1.1.1. Можно указать несколько раз.",
    )
    parser.add_argument(
        "--cookie",
        default=os.getenv("FIPI_COOKIE"),
        help="Cookie строкой, если ФИПИ требует активную сессию",
    )
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="Отключить проверку SSL-сертификата",
    )
    parser.add_argument(
        "--update-existing",
        action="store_true",
        help="Обновить content_html у задач, которые уже есть в базе",
    )
    args = parser.parse_args()

    subject = TaskSubject(args.subject) if args.subject else None

    FipiParser(
        proj=args.proj,
        subject=subject,
        page_size=args.page_size,
        verify_ssl=not args.insecure,
        cookie=args.cookie,
    ).run(themes_filter=args.themes, update_existing=args.update_existing)


if __name__ == "__main__":
    main()
