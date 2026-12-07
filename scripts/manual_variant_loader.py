"""Загрузка ручных вариантов из готового JSON без OCR/PDF-кропа."""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]

CANONICAL_VARIANT_FILES: list[tuple[frozenset[int], Path]] = [
    (frozenset({1, 2}), ROOT_DIR / "books" / "demidova_2026_v1_v2.json"),
    (frozenset({3, 4, 5, 6}), ROOT_DIR / "books" / "demidova_2026_v3_v6.json"),
    (frozenset(range(7, 29)) | {30}, ROOT_DIR / "books" / "demidova_2026_v7_v30.json"),
    (frozenset({29}), ROOT_DIR / "books" / "demidova_2026_v29.json"),
]


def canonical_json_for_variant(variant_number: int) -> Path | None:
    # Приоритет: одиночный файл (как у v7–v30), затем пакеты.
    single = ROOT_DIR / "books" / f"demidova_2026_v{variant_number}.json"
    if single.exists():
        return single
    for variants, path in CANONICAL_VARIANT_FILES:
        if variant_number in variants and path.exists():
            return path
    return None

_WATERMARK_RE = re.compile(
    r"(?:^|\n)\s*(?:АНТ|АХТ|UJnmr|sbor\d+\.me)\s*\d*\s*(?:\n\s*\d+\s*)?",
    re.I,
)
_MERGE_MARKERS: dict[int, tuple[str, ...]] = {
    6: ("\n\nАНТ", "\nАНТ", "\n219\n", "\nПри температуре"),
    11: ("\n\nОпределите энергию", "\nОпределите энергию магнитного"),
    16: ("\nЯдро платины", "\nМонохроматический свет"),
    19: ("\n\nЧтобы узнать диаметр", "\nЧтобы узнать диаметр"),
}


def sanitize_manual_task_text(text: str, task_number: int) -> str:
    """Убирает водяные знаки и хвосты следующих задач из ручного источника."""
    cleaned = _WATERMARK_RE.sub("\n", text)
    for marker in _MERGE_MARKERS.get(task_number, ()):
        if marker in cleaned:
            cleaned = cleaned.split(marker, 1)[0]
    return cleaned.strip()


def manual_source_json(
    variant_number: int,
    book_key: str = "demidova_2026",
) -> Path | None:
    try:
        from scripts.task_block_detector import load_book_config
    except ImportError:
        return None
    try:
        config = load_book_config().get(book_key, {})
    except Exception:
        return None
    sources = config.get("manual_sources", {})
    rel_path = sources.get(str(variant_number))
    if not rel_path:
        return None
    path = Path(rel_path)
    if not path.is_absolute():
        path = ROOT_DIR / path
    return path if path.exists() else None


def load_manual_variant_tasks(
    variant_number: int,
    *,
    source_json: Path | None = None,
    book_key: str = "demidova_2026",
) -> list[dict]:
    """Тексты задач из manual_sources или канонического JSON."""
    path = source_json or manual_source_json(variant_number, book_key=book_key)
    if path is None:
        path = canonical_json_for_variant(variant_number)
    if path is None:
        raise FileNotFoundError(
            f"JSON для v{variant_number} не найден "
            f"(manual_sources или books/demidova_2026_v*.json)"
        )

    payload = json.loads(path.read_text(encoding="utf-8"))
    for variant in payload.get("variants", []):
        if int(variant.get("variant_number", 0)) == variant_number:
            tasks = variant.get("tasks", [])
            loaded = sorted(
                [
                    {
                        "task_number": int(task["task_number"]),
                        "text": sanitize_manual_task_text(
                            str(task.get("text", "")),
                            int(task["task_number"]),
                        ),
                    }
                    for task in tasks
                ],
                key=lambda item: item["task_number"],
            )
            cache_tasks = load_clean_cache_tasks(variant_number)
            if len(loaded) < 26 and cache_tasks:
                print(f"[CACHE] v{variant_number}: тексты из .clean_cache")
                return merge_task_texts(cache_tasks, cache_tasks)
            if cache_tasks:
                return merge_task_texts(loaded, cache_tasks)
            return loaded

    cache_tasks = load_clean_cache_tasks(variant_number)
    if cache_tasks:
        print(f"[CACHE] v{variant_number}: тексты из .clean_cache (вариант не в {path.name})")
        return merge_task_texts(cache_tasks, cache_tasks)

    raise ValueError(f"Вариант {variant_number} не найден в {path}")


def load_clean_cache_tasks(variant_number: int) -> list[dict]:
    cache_path = ROOT_DIR / "data" / "books" / ".clean_cache" / f"v{variant_number}_all_tasks.json"
    if not cache_path.exists():
        return []
    data = json.loads(cache_path.read_text(encoding="utf-8"))
    return sorted(
        [
            {
                "task_number": int(item["task_number"]),
                "text": str(item.get("text", "")),
            }
            for item in data
        ],
        key=lambda item: item["task_number"],
    )


def merge_task_texts(primary: list[dict], fallback: list[dict]) -> list[dict]:
    fb = {int(item["task_number"]): item["text"] for item in fallback}
    merged: list[dict] = []
    by_num = {int(item["task_number"]): item for item in primary}
    for task_number in range(1, 27):
        item = by_num.get(task_number)
        text = str(item.get("text", "")) if item else ""
        if not text.strip():
            text = fb.get(task_number, text)
        merged.append({"task_number": task_number, "text": text})
    return merged


def _json_image_to_root_rel(path_str: str) -> str:
    """../static/... → static/... для image_paths."""
    path = Path(path_str)
    if path.parts and path.parts[0] == "..":
        return str(Path(*path.parts[1:]))
    return path_str.lstrip("./")


def load_manual_variant_image_paths(
    variant_number: int,
    *,
    source_json: Path | None = None,
    book_key: str = "demidova_2026",
) -> dict[int, list[str]]:
    """Картинки задач из ручного JSON (пути относительно ROOT_DIR)."""
    path = source_json or manual_source_json(variant_number, book_key=book_key)
    if path is None:
        path = canonical_json_for_variant(variant_number)
    if path is None:
        return {}

    payload = json.loads(path.read_text(encoding="utf-8"))
    for variant in payload.get("variants", []):
        if int(variant.get("variant_number", 0)) != variant_number:
            continue
        result: dict[int, list[str]] = {}
        for task in variant.get("tasks", []):
            images = task.get("images") or []
            if not images:
                continue
            task_number = int(task["task_number"])
            result[task_number] = [_json_image_to_root_rel(str(img)) for img in images]
        return result

    return {}
