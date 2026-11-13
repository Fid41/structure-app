"""PDF calc sheet for one element (spec 06), built with ReportLab.

A4 portrait, 20 mm margins. Every page carries the header (logo placeholder, Job No., Project,
Element, Sheet X of Y / Made by, Checked by, Date, Rev.) and the footer disclaimer. The body
prints the steps in three columns: Reference (clause) · Calculation (formula → substituted →
result) · Output (✓ OK / ✗ FAILS).

Every number is the engine's display text (`value_text`, `unit_text`, `relation_text` from
`calc_trace.schemas`), exactly what the calc panel shows: nothing is rounded here.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from io import BytesIO
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Frame, PageTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.platypus.doctemplate import BaseDocTemplate
from reportlab.platypus.flowables import Flowable

from engine.calc_trace.schemas import CalcStepModel, DesignResultModel
from engine.calc_trace.types import CheckStatus, DesignResult
from engine.reports.fonts import MONO, SANS, SANS_BOLD, has_glyph, markup, register_fonts
from engine.reports.grouping import group_label, group_steps, step_location

DISCLAIMER = "Results must be checked by a qualified engineer."

PAGE_WIDTH, PAGE_HEIGHT = A4
MARGIN = 20 * mm
CONTENT_WIDTH = PAGE_WIDTH - 2 * MARGIN
LOGO_WIDTH = 30 * mm
HEADER_GAP = 5 * mm
FOOTER_HEIGHT = 9 * mm
STEP_COLUMNS = (35 * mm, CONTENT_WIDTH - 35 * mm - 23 * mm, 23 * mm)
HEADER_ROW_1 = (("Job No.", 25 * mm), ("Project", 65 * mm), ("Element", 25 * mm))
HEADER_ROW_2 = (("Made by", 40 * mm), ("Checked by", 40 * mm), ("Date", 35 * mm))
HEADER_LAST_WIDTH = CONTENT_WIDTH - LOGO_WIDTH - 115 * mm  # "Sheet X of Y" and "Rev."

# Print colours. Failures are red AND carry "✗ FAILS" text, so they read in black and white.
FAIL_RED = colors.HexColor("#D23C3C")  # status "fail" colour (ui-context.md §2)
MUTED = colors.HexColor("#5C6670")  # text-muted (ui-context.md §2)
RULE = colors.HexColor("#A0A8B0")
FILL_HEAD = colors.HexColor("#E2E5E9")  # border token (ui-context.md §2)
FILL_GROUP = colors.HexColor("#F0F2F4")


@dataclass(frozen=True)
class SheetHeader:
    """Header fields printed on every page. Empty "Made by" / "Checked by" print as blank
    lines to sign on; `company` fills the logo placeholder."""

    job_number: str
    project: str
    element_id: str
    code_label: str
    made_by: str = ""
    checked_by: str = ""
    date_text: str = ""
    revision: str = ""
    company: str = ""


def _style(font: str, size: float, color: colors.Color = colors.black) -> ParagraphStyle:
    return ParagraphStyle(
        font + str(size), fontName=font, fontSize=size, leading=size * 1.25, textColor=color
    )


def _table_style(commands: list[tuple[Any, ...]]) -> TableStyle:
    """Table style with Inter as the cell font, so ReportLab never falls back to its
    default Helvetica (not embedded) for plain-string cells."""
    return TableStyle([("FONTNAME", (0, 0), (-1, -1), SANS), *commands])


def _para(text: str, font: str, size: float, color: colors.Color = colors.black) -> Paragraph:
    return Paragraph(markup(text, font), _style(font, size, color))


def status_label(status: CheckStatus) -> str:
    """ "✓ OK" / "✗ FAILS" (the word alone if the font has no glyph for the symbol); "" for
    an info check."""
    if status == "info":
        return ""
    symbol, word = ("✓", "OK") if status == "pass" else ("✗", "FAILS")
    return f"{symbol} {word}" if has_glyph(SANS_BOLD, symbol) else word


def build_calc_sheet(
    header: SheetHeader,
    result: DesignResult,
    element_summary: Sequence[tuple[str, str]] = (),
    reinforcement_summary: Sequence[tuple[str, str]] = (),
) -> bytes:
    """The calc sheet as PDF bytes (byte-identical for identical inputs).

    Raises ReportError if a font file is missing or a character cannot be printed."""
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
        pagesize=A4,
        invariant=1,
        initialFontName=SANS,
        title=f"Calc sheet {header.element_id}",
        pageTemplates=[PageTemplate(id="sheet", frames=[frame])],
    )
    story = _body(header, model, element_summary, reinforcement_summary)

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
            _draw_footer(self)
            super().showPage()
        super().save()


def _header_cell(label: str, value: str, signature: bool = False) -> list[Any]:
    cell: list[Any] = [_para(label, SANS, 6, MUTED)]
    if value:
        cell.append(_para(value, SANS, 8.5))
    elif signature:
        line = Table([[""]], colWidths=["100%"], rowHeights=[4 * mm])
        line.setStyle(_table_style([("LINEBELOW", (0, 0), (-1, -1), 0.5, colors.black)]))
        cell.append(line)
    return cell


def _header_table(header: SheetHeader, number: int, total: int) -> Table:
    h = header
    row_1 = [
        *(
            _header_cell(lbl, v)
            for (lbl, _), v in zip(
                HEADER_ROW_1, (h.job_number, h.project, h.element_id), strict=True
            )
        ),
        _header_cell("Sheet", f"{number} of {total}"),
    ]
    row_2 = [
        _header_cell("Made by", h.made_by, signature=True),
        _header_cell("Checked by", h.checked_by, signature=True),
        _header_cell("Date", h.date_text),
        _header_cell("Rev.", h.revision),
    ]
    # Each row has its own column widths, so the rows are two grids stacked in a frame.
    grids = [
        Table([cells], colWidths=[*(w for _, w in spec), HEADER_LAST_WIDTH])
        for cells, spec in ((row_1, HEADER_ROW_1), (row_2, HEADER_ROW_2))
    ]
    for grid in grids:
        grid.setStyle(
            _table_style(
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
        _table_style(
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
    logo = _para(
        header.company or "Company logo",
        SANS_BOLD if header.company else SANS,
        7,
        colors.black if header.company else MUTED,
    )
    _, logo_h = logo.wrap(LOGO_WIDTH - 4 * mm, height)
    logo.drawOn(canvas, MARGIN + 2 * mm, top - height / 2 - logo_h / 2)
    table.drawOn(canvas, MARGIN + LOGO_WIDTH, top - height)
    canvas.restoreState()


def _draw_footer(canvas: Canvas) -> None:
    canvas.saveState()
    canvas.setStrokeColor(RULE)
    canvas.setLineWidth(0.5)
    canvas.line(MARGIN, MARGIN + 6 * mm, PAGE_WIDTH - MARGIN, MARGIN + 6 * mm)
    canvas.setFont(SANS, 7.5)
    canvas.drawString(MARGIN, MARGIN + 2 * mm, DISCLAIMER)
    canvas.restoreState()


def _body(
    header: SheetHeader,
    model: DesignResultModel,
    element_summary: Sequence[tuple[str, str]],
    reinforcement_summary: Sequence[tuple[str, str]],
) -> list[Flowable]:
    story: list[Flowable] = [
        _para(f"Calculation sheet: {header.element_id}", SANS_BOLD, 12),
        _para(f"Design code: {header.code_label}", SANS, 9),
        Spacer(0, 4 * mm),
    ]
    if element_summary:
        story += [_para("Element summary", SANS_BOLD, 10), _key_values(element_summary)]
        story.append(Spacer(0, 4 * mm))
    story += [_steps_table(model), Spacer(0, 4 * mm), _para("Summary", SANS_BOLD, 10)]
    if reinforcement_summary:
        story.append(_key_values(reinforcement_summary))
    story += [Spacer(0, 2 * mm), *_overall(model)]
    return story


def _key_values(rows: Sequence[tuple[str, str]]) -> Table:
    table = Table(
        [[_para(k, SANS, 8.5, MUTED), _para(v, SANS, 8.5)] for k, v in rows],
        colWidths=[50 * mm, CONTENT_WIDTH - 50 * mm],
        hAlign="LEFT",
    )
    table.setStyle(
        _table_style(
            [("LINEBELOW", (0, 0), (-1, -1), 0.25, RULE), ("VALIGN", (0, 0), (-1, -1), "TOP")]
        )
    )
    return table


def _steps_table(model: DesignResultModel) -> Table:
    rows: list[list[Any]] = [
        [_para(t, SANS_BOLD, 8) for t in ("Reference", "Calculation", "Output")]
    ]
    cmds: list[tuple[Any, ...]] = [
        ("GRID", (0, 0), (-1, -1), 0.25, RULE),
        ("BACKGROUND", (0, 0), (-1, 0), FILL_HEAD),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]
    for name, steps in group_steps(model.steps):
        cmds += [
            ("SPAN", (0, len(rows)), (-1, len(rows))),
            ("BACKGROUND", (0, len(rows)), (-1, len(rows)), FILL_GROUP),
        ]
        rows.append([_para(group_label(name), SANS_BOLD, 9), "", ""])
        location: str | None = None
        for step in steps:
            here = step_location(step)
            if here is not None and here != location:
                cmds.append(("SPAN", (0, len(rows)), (-1, len(rows))))
                rows.append([_para(here, SANS_BOLD, 8), "", ""])
            location = here
            if step.check is not None and step.check.status == "fail":
                cmds.append(("LINEBEFORE", (0, len(rows)), (0, len(rows)), 2, FAIL_RED))
            rows.append(_step_row(step))
    return Table(rows, colWidths=STEP_COLUMNS, repeatRows=1, style=_table_style(cmds))


def _step_row(step: CalcStepModel) -> list[Any]:
    check = step.check
    failing = check is not None and check.status == "fail"
    colour = FAIL_RED if failing else colors.black
    calc: list[Any] = [_para(step.title, SANS_BOLD, 8.5, colour)]
    calc += [_para(t, MONO, 8) for t in (step.formula, step.substituted) if t]
    value = f"{step.value_text} {step.unit_text}" if step.unit_text else step.value_text
    calc.append(_para(f"= {value}", MONO, 8))
    output: Any = ""
    if check is not None and check.status != "info":
        calc.append(_para(check.relation_text, MONO, 8, colour))
        output = _para(status_label(check.status), SANS_BOLD, 8.5, colour)
    return [_para(step.clause, SANS, 7.5, MUTED), calc, output]


def _overall(model: DesignResultModel) -> list[Flowable]:
    checks = [s for s in model.steps if s.check is not None and s.check.status != "info"]
    failing = [s for s in checks if s.check is not None and s.check.status == "fail"]
    detail = f"{len(failing)} of {len(checks)} checks fail" if failing else "all checks pass"
    colour = FAIL_RED if failing else colors.black
    lines: list[Flowable] = [
        _para(f"Overall: {status_label(model.status)} ({detail})", SANS_BOLD, 10, colour)
    ]
    governing = next((s for s in model.steps if s.id == model.governing_step_id), None)
    if governing is not None:
        where = step_location(governing)
        name = f"{governing.title}, {where}" if where else governing.title
        lines.append(_para(f"Maximum utilisation: {model.max_utilisation_text} ({name})", SANS, 9))
    return lines
