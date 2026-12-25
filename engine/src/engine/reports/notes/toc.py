"""Headings the Structural Notes contents page lists (spec 24 step 24a)."""

from reportlab.platypus import Paragraph

from engine.reports.fonts import SANS_BOLD
from engine.reports.styles import para


def heading(text: str, level: int, key: str) -> Paragraph:
    """A heading listed on the contents page (level 0 modules, 1 elements); the book's
    `afterFlowable` reads the toc_* attributes."""
    p = para(text, SANS_BOLD, 13 if level == 0 else 11)
    p.toc_level, p.toc_text, p.toc_key = level, text, key
    return p
