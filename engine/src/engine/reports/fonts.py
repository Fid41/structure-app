"""Embedded fonts for PDF reports: Inter (text) and JetBrains Mono (calculations), both OFL.

The TTF files ship inside the package (`reports/fonts/`, licences in `OFL.txt`), so a PDF is
built fully offline. ReportLab embeds a subset of each font in every PDF it writes.
"""

from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from engine.reports.errors import ReportError

FONT_DIR = Path(__file__).parent / "fonts"

SANS = "Inter"
SANS_BOLD = "Inter-Bold"
MONO = "JetBrainsMono"
MONO_BOLD = "JetBrainsMono-Bold"

FONT_FILES: dict[str, str] = {
    SANS: "Inter-Regular.ttf",
    SANS_BOLD: "Inter-Bold.ttf",
    MONO: "JetBrainsMono-Regular.ttf",
    MONO_BOLD: "JetBrainsMono-Bold.ttf",
}

# Where a character is missing from a font, it is printed in this one instead.
# JetBrains Mono has no superscript minus (× 10⁻⁶) or ⅓ ⅔; Inter has both.
FALLBACK: dict[str, str] = {MONO: SANS, MONO_BOLD: SANS_BOLD, SANS: MONO, SANS_BOLD: MONO_BOLD}


def register_fonts(font_dir: Path = FONT_DIR) -> None:
    """Register the four fonts with ReportLab (once). Raises ReportError if a file is missing."""
    for name, file_name in FONT_FILES.items():
        path = font_dir / file_name
        if not path.is_file():
            raise ReportError(f"Report font file not found: {path}")
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(path)))


def has_glyph(font_name: str, char: str) -> bool:
    """True if the font has a glyph for the character (fonts registered here if not yet)."""
    if font_name not in pdfmetrics.getRegisteredFontNames():
        register_fonts()
    font = pdfmetrics.getFont(font_name)
    return ord(char) in font.face.charToGlyph


def markup(text: str, font_name: str) -> str:
    """Paragraph markup for `text` in `font_name`, XML-escaped. A character the font lacks is
    printed in its fallback font; one that neither font has raises ReportError, so the PDF
    never shows an empty box."""
    parts: list[str] = []
    fallback = FALLBACK[font_name]
    for char in text:
        if char.isspace() or has_glyph(font_name, char):
            parts.append(escape(char))
        elif has_glyph(fallback, char):
            parts.append(f'<font name="{fallback}">{escape(char)}</font>')
        else:
            raise ReportError(
                f"Character {char!r} (U+{ord(char):04X}) cannot be printed: "
                f"no glyph in {font_name} or {fallback}"
            )
    return "".join(parts)
