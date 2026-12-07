"""Удаление векторных стрелок LaTeX: \\vec{...} → обычные буквы."""

from __future__ import annotations

import re

VEC_OVERRIGHTARROW = re.compile(r"\\overrightarrow\s*\{([^{}]+)\}")
VEC_BARE = re.compile(r"\\vec\s+([A-Za-z0-9]+)")
VEC_BRACED = re.compile(r"\\vec\s*\{([^{}]+)\}")
HTML_VECTOR_MARK = re.compile(
    r"<u>\s*([A-Za-zα-ωΑ-Ω])\s*</u>|<s>\s*([A-Za-zα-ωΑ-Ω])\s*</s>|<strike>\s*([A-Za-zα-ωΑ-Ω])\s*</strike>",
    re.IGNORECASE,
)


def strip_vectors_in_text(value: str | None) -> str | None:
    """Убрать \\vec, \\overrightarrow и HTML-подчёркивания; оставить буквы."""
    if value is None:
        return None
    text = str(value)
    if not text:
        return value

    def repl_u(match: re.Match[str]) -> str:
        letter = next(group for group in match.groups() if group)
        return letter

    text = HTML_VECTOR_MARK.sub(repl_u, text)
    text = VEC_OVERRIGHTARROW.sub(r"\1", text)
    text = VEC_BARE.sub(r"\1", text)
    text = VEC_BRACED.sub(lambda m: m.group(1).strip(), text)
    return text


# Обратная совместимость для book_parser
normalize_vectors_in_text = strip_vectors_in_text
