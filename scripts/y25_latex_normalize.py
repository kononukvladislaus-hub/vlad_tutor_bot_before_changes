"""Нормализация LaTeX для сборника Ященко 2025."""

from __future__ import annotations

import re

from parsers.vector_latex import strip_vectors_in_text

TASK7_EXPR = re.compile(
    r"^(?P<prefix>.*?)(?P<label>Найдите значение выражения)\s+"
    r"(?P<math>\$\$?[^$]+?\$\$?)"
    r"(?P<suffix>(?:\s+при\s+\$[^$]+\$)?)\s*\.?\s*$",
    re.DOTALL,
)


def _task7_needs_display(expr: str) -> bool:
    body = expr.strip("$")
    if "\\dfrac" in body or "\\frac" in body:
        return True
    if body.count("\\sqrt") >= 2:
        return True
    if "\\sqrt" in body and any(token in body for token in ("\\sin", "\\cos", "\\tan", "\\cdot")):
        return True
    return False


def normalize_task7_text(text: str) -> str:
    match = TASK7_EXPR.match(text.strip())
    if not match:
        return text
    prefix = match.group("prefix")
    label = match.group("label")
    suffix = match.group("suffix") or ""
    math = match.group("math").strip()
    body = math.strip("$").replace("\\frac", "\\dfrac")
    if not _task7_needs_display(f"${body}$"):
        return f"{prefix}{label} ${body}${suffix}."
    return f"{prefix}{label} $${body}$${suffix}."


def normalize_frac_in_text(text: str) -> str:
    """\\frac → \\dfrac внутри math-сегментов."""
    parts: list[str] = []
    last = 0
    for match in re.finditer(r"\$\$?[^$]+?\$\$?", text):
        parts.append(text[last : match.start()])
        segment = match.group(0)
        inner = segment.strip("$")
        inner = inner.replace("\\frac", "\\dfrac")
        if segment.startswith("$$"):
            parts.append(f"$${inner}$$")
        else:
            parts.append(f"${inner}$")
        last = match.end()
    parts.append(text[last:])
    return "".join(parts)


def normalize_y25_task_text(task_number: int, text: str) -> str:
    cleaned = strip_vectors_in_text(text) or ""
    cleaned = normalize_frac_in_text(cleaned)
    if task_number == 7:
        cleaned = normalize_task7_text(cleaned)
    return cleaned
