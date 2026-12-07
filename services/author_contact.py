"""Ссылки для связи с автором."""

from __future__ import annotations

import os
import re

_DEFAULT_AUTHOR_USERNAME = "Vlad_tutor"


def author_telegram_username() -> str:
    raw = os.getenv("AUTHOR_TELEGRAM_USERNAME", "").strip().lstrip("@")
    if raw:
        match = re.search(r"^([A-Za-z0-9_]{4,})", raw)
        if match:
            return match.group(1)
    return _DEFAULT_AUTHOR_USERNAME


def author_telegram_url() -> str:
    explicit = os.getenv("AUTHOR_TELEGRAM_URL", "").strip()
    if explicit:
        return explicit.rstrip("/")
    return f"https://t.me/{author_telegram_username()}"
