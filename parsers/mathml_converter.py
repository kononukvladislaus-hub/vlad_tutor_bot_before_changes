"""Convert FIPI Word MathML (<m:math>) embedded in HTML to inline LaTeX markers."""

from __future__ import annotations

import re
from typing import Iterable

from bs4 import BeautifulSoup, NavigableString, Tag

OPERATOR_MAP = {
    "×": r"\times",
    "·": r"\cdot",
    "⋅": r"\cdot",
    "−": "-",
    "–": "-",
    "—": "-",
    "→": r"\rightarrow",
    "↔": r"\leftrightarrow",
    "≤": r"\leq",
    "≥": r"\geq",
    "≠": r"\neq",
    "±": r"\pm",
    "∞": r"\infty",
    "°": r"^{\circ}",
    "∠": r"\angle",
    "π": r"\pi",
}

FUNCTION_NAMES = {
    "sin",
    "cos",
    "tan",
    "cot",
    "sec",
    "csc",
    "log",
    "ln",
    "lg",
    "arcsin",
    "arccos",
    "arctan",
    "arcctg",
    "ctg",
    "tg",
}


def _local_tag(tag: Tag | NavigableString | None) -> str:
    if not isinstance(tag, Tag):
        return ""
    return tag.name.split(":")[-1].lower()


def _text(tag: Tag) -> str:
    return (tag.get_text() or "").strip()


def _children(tag: Tag) -> list[Tag]:
    return [child for child in tag.children if isinstance(child, Tag)]


def _map_operator(value: str) -> str:
    trimmed = value.strip()
    if not trimmed:
        return ""
    return OPERATOR_MAP.get(trimmed, trimmed)


def _wrap_if_needed(value: str) -> str:
    trimmed = value.strip()
    if not trimmed:
        return "{}"
    if any(token in trimmed for token in ("\\frac", "\\sqrt", "^{", "_{")) or trimmed.startswith(("(", "{")):
        return f"{{{trimmed}}}"
    return trimmed


def _convert_node(tag: Tag) -> str:
    name = _local_tag(tag)

    if name in {"math", "mstyle", "semantics", "mrow"}:
        return "".join(
            _convert_node(child)
            for child in _children(tag)
            if _local_tag(child) != "annotation"
        )

    if name == "mi":
        value = _text(tag)
        if not value:
            return ""
        if value in FUNCTION_NAMES:
            # Trailing space so `\ln` + `x` → `\ln x`, not unknown `\lnx` in KaTeX.
            return f"\\{value} "
        return value

    if name == "mn":
        return _text(tag).replace(" ", "").replace(",", "{,}")

    if name == "mo":
        return _map_operator(_text(tag))

    if name == "mtext":
        return f"\\text{{{_text(tag)}}}"

    if name == "msup":
        kids = _children(tag)
        if len(kids) < 2:
            return "".join(_convert_node(child) for child in kids)
        base = _convert_node(kids[0])
        exp = _convert_node(kids[1])
        return f"{_wrap_if_needed(base)}^{{{exp}}}"

    if name == "msub":
        kids = _children(tag)
        if len(kids) < 2:
            return "".join(_convert_node(child) for child in kids)
        base = _convert_node(kids[0])
        sub = _convert_node(kids[1])
        base_text = _text(kids[0]).lower()
        if base_text in {"log", "ln", "lg"}:
            return f"{base}_{{{sub}}} "
        return f"{_wrap_if_needed(base)}_{{{sub}}}"

    if name == "msubsup":
        kids = _children(tag)
        if len(kids) < 3:
            return "".join(_convert_node(child) for child in kids)
        base = _convert_node(kids[0])
        sub = _convert_node(kids[1])
        sup = _convert_node(kids[2])
        return f"{_wrap_if_needed(base)}_{{{sub}}}^{{{sup}}}"

    if name == "mfrac":
        kids = _children(tag)
        if len(kids) < 2:
            return "".join(_convert_node(child) for child in kids)
        return f"\\frac{{{_convert_node(kids[0])}}}{{{_convert_node(kids[1])}}}"

    if name == "msqrt":
        body = "".join(_convert_node(child) for child in _children(tag))
        return f"\\sqrt{{{body}}}" if body else r"\sqrt{}"

    if name == "mroot":
        kids = _children(tag)
        if len(kids) < 2:
            return "".join(_convert_node(child) for child in kids)
        return f"\\sqrt[{_convert_node(kids[1])}]{{{_convert_node(kids[0])}}}"

    if name == "mover" and tag.get("accent") in {"true", "1"}:
        kids = _children(tag)
        if len(kids) >= 1:
            base = _convert_node(kids[0]).strip("{}")
            return base
        return ""

    if name in {"mover", "munder", "munderover", "mtable", "mtr", "mtd"}:
        return "".join(_convert_node(child) for child in _children(tag))

    return "".join(_convert_node(child) for child in _children(tag)) or _text(tag)


_STUCK_FUNCTION_RE = re.compile(
    r"\\(arcsin|arccos|arctan|arcctg|sinh|cosh|tanh|ln|log|lg|sin|cos|tan|cot|sec|csc|ctg|tg|exp)"
    r"(?=[A-Za-z])"
)


def separate_stuck_functions(latex: str) -> str:
    """`\\lnx` → `\\ln x` so KaTeX does not treat it as an unknown command."""
    if not latex:
        return latex
    return _STUCK_FUNCTION_RE.sub(r"\\\1 ", latex)


def fix_stuck_latex_commands(latex: str) -> str:
    """Fix FIPI/Word glue: ``\\cdotb`` → ``\\cdot b``, ``\\angleABC`` → ``\\angle ABC``."""
    if not latex:
        return latex
    result = re.sub(r"\\angel", r"\\angle", latex, flags=re.IGNORECASE)
    result = re.sub(r"\\anlge", r"\\angle", result, flags=re.IGNORECASE)
    result = re.sub(r"\\cdot(?=[A-Za-z])", r"\\cdot ", result)
    result = re.sub(r"\\angle(?=[A-Za-z])", r"\\angle ", result)
    result = re.sub(r"\\triangle(?=[A-Za-z])", r"\\triangle ", result)
    return result


def mathml_tag_to_latex(tag: Tag) -> str:
    latex = _convert_node(tag)
    latex = fix_stuck_latex_commands(latex)
    latex = separate_stuck_functions(latex)
    return re.sub(r"\s+", " ", latex).strip()


def _is_math_tag(tag: Tag) -> bool:
    return _local_tag(tag) == "math"


def _replace_math_tags(soup: BeautifulSoup) -> int:
    converted = 0
    math_tags = [tag for tag in soup.find_all(True) if _is_math_tag(tag)]
    for math_tag in math_tags:
        latex = mathml_tag_to_latex(math_tag)
        if not latex:
            math_tag.decompose()
            continue
        replacement = NavigableString(f"${latex}$")
        math_tag.replace_with(replacement)
        converted += 1
    return converted


def convert_fipi_html(html: str) -> tuple[str, int]:
    """Replace <m:math> blocks with inline ``$...$`` LaTeX markers."""
    if not html:
        return html, 0

    converted = 0
    if "<m:math" in html or "<math" in html.lower():
        soup = BeautifulSoup(html, "html.parser")
        converted = _replace_math_tags(soup)
        html = str(soup)

    # Fix already-converted or Word-exported `\lnx` / `\sinx` / `\cdotb` / `\angleABC`.
    fixed_html = fix_stuck_latex_commands(html)
    n_cmd = 0 if fixed_html == html else 1
    html = fixed_html
    fixed_html, n_fn = _STUCK_FUNCTION_RE.subn(r"\\\1 ", html)
    if n_fn:
        html = fixed_html
    return html, converted + n_cmd + n_fn


def iter_mathml_tasks(rows: Iterable[tuple[int, str]]) -> Iterable[tuple[int, str, int]]:
    for task_id, html in rows:
        new_html, count = convert_fipi_html(html or "")
        if count:
            yield task_id, new_html, count
