"""PDF calc sheet for one element (spec 06), built with ReportLab.

A4 portrait, 20 mm margins. Every page carries the header (logo placeholder, Job No., Project,
Element, Sheet X of Y / Made by, Checked by, Date, Rev.) and the footer disclaimer. The body
(`sheet_body`) prints at the chosen detail level: "standard" (default: governing sections and
every failure) or "full" (every step). `diagrams` (BMD/SFD) print under the analysis summary.

Every number is the engine's display text (`value_text`, `unit_text`, `relation_text` from
`calc_trace.schemas`), exactly what the calc panel shows: nothing is rounded here.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from io import BytesIO
from typing import Any

from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Frame, PageTemplate, Table
from reportlab.platypus.doctemplate import BaseDocTemplate

from engine.calc_trace.schemas import DesignResultModel
from engine.calc_trace.types import DesignResult
from engine.reports.beam_sheet import SectionRow
from engine.reports.diagrams import BeamDiagrams
from engine.reports.fonts import SANS, SANS_BOLD, register_fonts
from engine.reports.grouping import LOCATION_NAMES
from engine.reports.sheet_body import DEFAULT_ACTION_HEADING, DEFAULT_REQUIRED_HEADING, body
from engine.reports.sheet_content import Detail
from engine.reports.styles import (
    CONTENT_WIDTH,
    FAIL_RED,
    MARGIN,
    MUTED,
    PAGE_HEIGHT,
    PAGE_WIDTH,
    RULE,
    para,
    status_label,
    table_style,
)

__all__ = ["DISCLAIMER", "SheetHeader", "build_calc_sheet", "header_cell", "status_label"]

DISCLAIMER = "Results must be checked by a qualified engineer."
OUT_OF_DATE_BANNER = "OUT OF DATE: inputs changed since this design. Re-run before issuing."

LOGO_WIDTH = 30 * mm
HEADER_GAP = 5 * mm
FOOTER_HEIGHT = 9 * mm
HEADER_ROW_1 = (("Job No.", 25 * mm), ("Project", 55 * mm), ("Element", 35 * mm))
HEADER_ROW_2 = (("Made by", 40 * mm), ("Checked by", 40 * mm), ("Date", 35 * mm))
HEADER_LAST_WIDTH = CONTENT_WIDTH - LOGO_WIDTH - 115 * mm  # "Sheet X of Y" and "Rev."


@dataclass(frozen=True)
class SheetHeader:
    """Header fields printed on every page. Empty "Made by" / "Checked by" print as blank
    lines to sign on; `company` fills the logo placeholder."""

    job_number: str
    project: str
    element_id: str
    code_label: str
    code_short: str = ""
    made_by: str = ""
    checked_by: str = ""
    date_text: str = ""
    revision: str = ""
    company: str = ""
    # inputs changed since the design: a banner on every page (founder, spec 18 step 2)
    out_of_date: bool = False


def _build_sheet(
    header: SheetHeader,
    result: DesignResult,
    element_summary: Sequence[tuple[str, str]] = (),
    reinforcement_summary: Sequence[tuple[str, str]] = (),
    *,
    detail: Detail = "standard",
    sections: Sequence[SectionRow] = (),
    diagrams: BeamDiagrams | None = None,
    required_heading: str = DEFAULT_REQUIRED_HEADING,
    action_heading: str = DEFAULT_ACTION_HEADING,
) -> bytes:
    register_fonts()
    model = DesignResultModel.from_domain(result)
    header_height = _header_height(header)
    frame_top = PAGE_HEIGHT - MARGIN - header_height - HEADER_GAP
    frame_bottom = MARGIN + FOOTER_HEIGHT
    frame = Frame(
        MARGIN,
        frame_bottom,
        CONTENT_WIDTH,
        frame_top - frame_bottom,
        leftPadding=0,
        rightPadding=0,
        topPadding=0,
        bottomPadding=0,
    )
    buffer = BytesIO()
    doc = BaseDocTemplate(
        buffer,
        pagesize=(PAGE_WIDTH, PAGE_HEIGHT),
        invariant=1,
        initialFontName=SANS,
        title=f"Calc sheet {header.element_id}",
        pageTemplates=[PageTemplate(id="sheet", frames=[frame])],
    )
    title = [
        para(f"Calculation sheet: {header.element_id}", SANS_BOLD, 12),
        para(f"Design code: {header.code_label}", SANS, 9),
    ]
    story = body(
        title,
        model,
        detail,
        sections,
        element_summary,
        reinforcement_summary,
        diagrams,
        required_heading,
        action_heading,
    )

    def canvas_maker(*args: Any, **kwargs: Any) -> Canvas:
        return _SheetCanvas(*args, sheet_header=header, **kwargs)

    doc.build(story, canvasmaker=canvas_maker)
    return buffer.getvalue()


class _SheetCanvas(Canvas):  # type: ignore[misc]  # ReportLab ships no type hints
    """Holds each page until the end so the header can print "Sheet X of Y"."""

    def __init__(self, *args: Any, sheet_header: SheetHeader, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._sheet_header = sheet_header
        self._held_pages: list[dict[str, Any]] = []

    def showPage(self) -> None:  # noqa: N802 (ReportLab API name)
        self._held_pages.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total = len(self._held_pages)
        for number, state in enumerate(self._held_pages, start=1):
            self.__dict__.update(state)
            _draw_header(self, self._sheet_header, number, total)
            _draw_footer(self, self._sheet_header.out_of_date)
            super().showPage()
        super().save()


def header_cell(label: str, value: str, signature: bool = False, note: str = "") -> list[Any]:
    """`note` prints on the label line after a dot ("Element · BS 8110 Amd 3"), so it adds
    no height to the header."""
    cell: list[Any] = [para(f"{label} · {note}" if note else label, SANS, 6, MUTED)]
    if value:
        cell.append(para(value, SANS, 8.5))
    elif signature:
        line = Table([[""]], colWidths=["100%"], rowHeights=[4 * mm])
        line.setStyle(table_style([("LINEBELOW", (0, 0), (-1, -1), 0.5, colors.black)]))
        cell.append(line)
    return cell


def _header_table(header: SheetHeader, number: int, total: int) -> Table:
    h = header
    row_1 = [
        header_cell("Job No.", h.job_number),
        header_cell("Project", h.project),
        header_cell("Element", h.element_id, note=h.code_short),
        header_cell("Sheet", f"{number} of {total}"),
    ]
    row_2 = [
        header_cell("Made by", h.made_by, signature=True),
        header_cell("Checked by", h.checked_by, signature=True),
        header_cell("Date", h.date_text),
        header_cell("Rev.", h.revision),
    ]
    # Each row has its own column widths, so the rows are two grids stacked in a frame.
    grids = [
        Table([cells], colWidths=[*(w for _, w in spec), HEADER_LAST_WIDTH])
        for cells, spec in ((row_1, HEADER_ROW_1), (row_2, HEADER_ROW_2))
    ]
    for grid in grids:
        grid.setStyle(
            table_style(
                [
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 1.5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                ]
            )
        )
    frame = Table([[grids[0]], [grids[1]]], colWidths=[CONTENT_WIDTH - LOGO_WIDTH])
    frame.setStyle(
        table_style(
            [
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return frame


def _header_height(header: SheetHeader) -> float:
    _, height = _header_table(header, 999, 999).wrap(CONTENT_WIDTH - LOGO_WIDTH, PAGE_HEIGHT)
    return float(height)


def _draw_header(canvas: Canvas, header: SheetHeader, number: int, total: int) -> None:
    table = _header_table(header, number, total)
    _, height = table.wrap(CONTENT_WIDTH - LOGO_WIDTH, PAGE_HEIGHT)
    top = PAGE_HEIGHT - MARGIN
    canvas.saveState()
    canvas.setLineWidth(0.5)
    canvas.rect(MARGIN, top - height, LOGO_WIDTH, height)
    logo = para(
        header.company or "Company logo",
        SANS_BOLD if header.company else SANS,
        7,
        colors.black if header.company else MUTED,
    )
    _, logo_h = logo.wrap(LOGO_WIDTH - 4 * mm, height)
    logo.drawOn(canvas, MARGIN + 2 * mm, top - height / 2 - logo_h / 2)
    table.drawOn(canvas, MARGIN + LOGO_WIDTH, top - height)
    canvas.restoreState()


def _draw_footer(canvas: Canvas, out_of_date: bool) -> None:
    canvas.saveState()
    if out_of_date:  # red and in words: black-and-white safe
        canvas.setFont(SANS_BOLD, 9)
        canvas.setFillColor(FAIL_RED)
        canvas.drawString(MARGIN, MARGIN + 8 * mm, OUT_OF_DATE_BANNER)
        canvas.setFillColor(colors.black)
    canvas.setStrokeColor(RULE)
    canvas.setLineWidth(0.5)
    canvas.line(MARGIN, MARGIN + 6 * mm, PAGE_WIDTH - MARGIN, MARGIN + 6 * mm)
    canvas.setFont(SANS, 7.5)
    canvas.drawString(MARGIN, MARGIN + 2 * mm, DISCLAIMER)
    canvas.restoreState()


def build_calc_sheet(
    header: SheetHeader,
    result: DesignResult,
    element_summary: Sequence[tuple[str, str]] = (),
    reinforcement_summary: Sequence[tuple[str, str]] = (),
    *,
    detail: Detail = "standard",
    sections: Sequence[SectionRow] = (),
    diagrams: BeamDiagrams | None = None,
    required_heading: str = DEFAULT_REQUIRED_HEADING,
    location_names: Mapping[str, str] | None = None,
    action_heading: str = DEFAULT_ACTION_HEADING,
) -> bytes:
    """The calc sheet as PDF bytes (byte-identical for identical inputs). `location_names`
    names step locations, e.g. storey id → storey name for a column.

    Raises ReportError if a font file is missing or a character cannot be printed."""
    token = LOCATION_NAMES.set(location_names or {})
    try:
        return _build_sheet(
            header,
            result,
            element_summary,
            reinforcement_summary,
            detail=detail,
            sections=sections,
            diagrams=diagrams,
            required_heading=required_heading,
            action_heading=action_heading,
        )
    finally:
        LOCATION_NAMES.reset(token)
