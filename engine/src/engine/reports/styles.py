"""Page geometry, print colours and text primitives shared by the calc sheet modules."""

from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, TableStyle

from engine.calc_trace.types import CheckStatus
from engine.reports.fonts import SANS, SANS_BOLD, has_glyph, markup

PAGE_WIDTH, PAGE_HEIGHT = A4
MARGIN = 20 * mm
CONTENT_WIDTH = PAGE_WIDTH - 2 * MARGIN

# Print colours. Failures are red AND carry "✗ FAILS" text, so they read in black and white.
FAIL_RED = colors.HexColor("#D23C3C")  # status "fail" colour (ui-context.md §2)
MUTED = colors.HexColor("#5C6670")  # text-muted (ui-context.md §2)
RULE = colors.HexColor("#A0A8B0")
FILL_HEAD = colors.HexColor("#E2E5E9")  # border token (ui-context.md §2)
FILL_GROUP = colors.HexColor("#F0F2F4")

LEADING = 1.2  # line height / font size


def style(font: str, size: float, color: colors.Color = colors.black) -> ParagraphStyle:
    return ParagraphStyle(
        font + str(size), fontName=font, fontSize=size, leading=size * LEADING, textColor=color
    )


def table_style(commands: list[tuple[Any, ...]]) -> TableStyle:
    """Table style with Inter as the cell font, so ReportLab never falls back to its
    default Helvetica (not embedded) for plain-string cells."""
    return TableStyle([("FONTNAME", (0, 0), (-1, -1), SANS), *commands])


def para(text: str, font: str, size: float, color: colors.Color = colors.black) -> Paragraph:
    return Paragraph(markup(text, font), style(font, size, color))


def status_label(status: CheckStatus) -> str:
    """ "✓ OK" / "✗ FAILS" (the word alone if the font has no glyph for the symbol); "" for
    an info check."""
    if status == "info":
        return ""
    symbol, word = ("✓", "OK") if status == "pass" else ("✗", "FAILS")
    return f"{symbol} {word}" if has_glyph(SANS_BOLD, symbol) else word
