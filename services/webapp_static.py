"""Путь и версия собранного WebApp (web_app/dist) для FastAPI и кнопок бота."""

from __future__ import annotations

import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
WEBAPP_DIST_DIR = BASE_DIR / "web_app" / "dist"

NO_STORE_HEADERS = {
    "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
    "Pragma": "no-cache",
    "Expires": "0",
}


def webapp_index_path() -> Path | None:
    index = WEBAPP_DIST_DIR / "index.html"
    return index if index.is_file() else None


def webapp_build_version() -> str:
    """Хеш бандла из index.html — для ?v= в URL WebApp (сброс кэша Telegram)."""
    index = webapp_index_path()
    if index is None:
        return "0"
    try:
        text = index.read_text(encoding="utf-8")
    except OSError:
        return "0"
    match = re.search(r"/assets/index-([A-Za-z0-9_-]+)\.js", text)
    if match:
        return match.group(1)
    try:
        return str(int(index.stat().st_mtime))
    except OSError:
        return "0"


def is_webapp_static_path(path: str) -> bool:
    """index / hashed assets / spa shell — не кэшировать в Telegram WebView."""
    if path in {"/", "/index.html", "/vite.svg"}:
        return True
    if path.startswith("/assets/"):
        return True
    lower = path.lower()
    return lower.endswith((".html", ".js", ".css", ".map", ".svg", ".woff", ".woff2", ".ttf"))
