#!/usr/bin/env python3
"""Безопасная нарезка страниц PDF (PyMuPDF) для OCR."""

from __future__ import annotations

from typing import Sequence

import fitz


def clip_rect_from_fractions(
    page: fitz.Page,
    bbox: Sequence[float],
) -> fitz.Rect:
    """Нормализованный bbox (x0, y0, x1, y1) в координаты страницы."""
    rect = page.rect
    x0, y0, x1, y1 = bbox
    return fitz.Rect(
        rect.width * x0,
        rect.height * y0,
        rect.width * x1,
        rect.height * y1,
    )


def render_page(
    page: fitz.Page,
    *,
    scale: float = 2.0,
    clip: fitz.Rect | None = None,
) -> fitz.Pixmap:
    """Рендер страницы или её фрагмента. clip задаётся через page.rect, не pix."""
    matrix = fitz.Matrix(scale, scale)
    return page.get_pixmap(matrix=matrix, clip=clip)


def render_page_fraction(
    page: fitz.Page,
    bbox: Sequence[float],
    *,
    scale: float = 2.0,
) -> fitz.Pixmap:
    """Рендер фрагмента страницы по нормализованным долям."""
    return render_page(page, scale=scale, clip=clip_rect_from_fractions(page, bbox))
