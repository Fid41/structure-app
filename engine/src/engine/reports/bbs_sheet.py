"""Bar bending schedule output (spec 25 step 3): the table text shared by the API, the CSV and
the PDF, and the PDF itself (A4 landscape, ReportLab).

Every page: the BS 8666 header (project / site, schedule ref, drawing ref, sheet X of Y,
prepared by, checked by, date, revision), "Partial schedule: …" when filtered, "OUT OF DATE –
NOT FOR CUTTING" when any scheduled element is out of date, the rows and their page total.
The last page adds the totals by bar size and by storey, the wastage (mass only: cut lengths
are always net, founder) and the rounding rule.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from io import BytesIO
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Frame, KeepTogether, PageBreak, PageTemplate, Spacer, Table
from reportlab.platypus.doctemplate import BaseDocTemplate

from engine.detailing.bbs import Schedule, ScheduleRow
from engine.reports.calc_sheet import DISCLAIMER, header_cell
from engine.reports.fonts import SANS, SANS_BOLD, register_fonts
from engine.reports.styles import FAIL_RED, MARGIN, MUTED, RULE, para, table_style

NOT_FOR_CUTTING = "OUT OF DATE – NOT FOR CUTTING"
PROVISIONAL_MARKS = "PROVISIONAL MARKS – may change when all members are designed"
COLUMNS = (
    "Member", "Bar mark", "Type & size", "No. of mbrs", "No. in each", "Total no.",
    "Length of each (mm)", "Shape code", "A", "B", "C", "D", "E/R", "Mass (kg)",
)  # fmt: skip
DIMENSIONS = ("A", "B", "C", "D")
PAGE_WIDTH, PAGE_HEIGHT = landscape(A4)
CONTENT_WIDTH = PAGE_WIDTH - 2 * MARGIN
WIDTHS_MM = (62, 16, 16, 15, 15, 15, 22, 14, 15, 15, 15, 15, 15, 17)
HEADER_HEIGHT = 22 * mm
TOP_LINES = 13.5 * mm  # out-of-date, provisional and partial lines under the header
FOOTER_HEIGHT = 12 * mm
BODY_HEIGHT = PAGE_HEIGHT - 2 * MARGIN - HEADER_HEIGHT - TOP_LINES - FOOTER_HEIGHT


@dataclass(frozen=True)
class BbsHeader:
    project: str
    schedule_ref: str = ""
    drawing_ref: str = ""
    revision: str = ""
    date_text: str = ""
    prepared_by: str = ""
    checked_by: str = ""
    company: str = ""
    code_short: str = ""


def kg_text(kg: float) -> str:
    return f"{kg:.1f}"


def row_cells(r: ScheduleRow) -> list[str]:
    """One row's printed text, in `COLUMNS` order."""
    dims = r.shape.dims
    er = dims.get("E", dims.get("R"))
    return [
        r.member, r.mark, r.type_and_size, str(r.members), str(r.in_each), str(r.total),
        f"{r.length_mm:g}", r.shape.code,
        *(f"{dims[k]:g}" if k in dims else "" for k in DIMENSIONS),
        f"{er:g}" if er is not None else "", kg_text(r.mass_kg),
    ]  # fmt: skip


def totals_rows(s: Schedule) -> list[tuple[str, str]]:
    """(label, value) of the totals, as printed."""
    rows = [(f"Bar size {size:g} mm", f"{kg_text(kg)} kg") for size, kg in s.mass_by_size_kg]
    rows += [(f"Storey {name}", f"{kg_text(kg)} kg") for name, kg in s.mass_by_storey_kg]
    rows += [
        ("Total (net)", f"{kg_text(s.total_kg)} kg"),
        ("Wastage", f"{s.wastage_percent:g} % on the mass only (lengths are net)"),
        ("Total with wastage", f"{s.total_with_wastage_t:.3f} t"),
    ]
    return rows


def build_bbs_sheet(header: BbsHeader, s: Schedule, out_of_date: bool) -> bytes:
    register_fonts()
    buffer = BytesIO()
    frame = Frame(
        MARGIN, MARGIN + FOOTER_HEIGHT, CONTENT_WIDTH, BODY_HEIGHT,
        leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0,
    )  # fmt: skip
    doc = BaseDocTemplate(
        buffer, pagesize=(PAGE_WIDTH, PAGE_HEIGHT), invariant=1,
        title="Bar bending schedule", pageTemplates=[PageTemplate(id="page", frames=[frame])],
    )  # fmt: skip
    pages = _pages([row_cells(r) for r in s.rows], [r.mass_kg for r in s.rows])
    story: list[Any] = []
    for k, (cells, page_kg) in enumerate(pages):
        story += [_table(cells), Spacer(1, 2 * mm)]
        story.append(para(f"Page total: {kg_text(page_kg)} kg", SANS_BOLD, 8))
        if k < len(pages) - 1:
            story.append(PageBreak())
    totals = [para("Totals", SANS_BOLD, 9), _totals(totals_rows(s))]
    totals.append(para(s.rounding_rule, SANS, 7, MUTED))
    story += [Spacer(1, 5 * mm), KeepTogether(totals)]  # one block, never split
    story += [para(f"⚠ {w}", SANS, 7) for w in s.warnings]

    def canvas_maker(*args: Any, **kwargs: Any) -> Canvas:
        return _Canvas(*args, bbs=(header, s.partial, out_of_date, s.provisional), **kwargs)

    doc.build(story, canvasmaker=canvas_maker)
    return buffer.getvalue()


def _pages(cells: list[list[str]], kgs: list[float]) -> list[tuple[list[list[str]], float]]:
    """Rows packed into pages by their printed height, with each page's mass."""
    pages: list[tuple[list[list[str]], float]] = []
    rows: list[list[str]] = []
    used, kg = _table([]).wrap(CONTENT_WIDTH, BODY_HEIGHT)[1], 0.0
    budget = BODY_HEIGHT - 20 * mm  # page total and spacing
    for row, row_kg in zip(cells, kgs, strict=True):
        height = _table([row], heading=False).wrap(CONTENT_WIDTH, BODY_HEIGHT)[1]
        if rows and used + height > budget:
            pages.append((rows, kg))
            rows, kg = [], 0.0
            used = _table([]).wrap(CONTENT_WIDTH, BODY_HEIGHT)[1]
        rows.append(row)
        used, kg = used + height, kg + row_kg
    pages.append((rows, kg))
    return pages


def _table(rows: Sequence[list[str]], heading: bool = True) -> Table:
    body = [[para(c, SANS, 7) for c in row] for row in rows]
    data = ([[para(c, SANS_BOLD, 6.5) for c in COLUMNS]] if heading else []) + body
    table = Table(data or [[""] * len(COLUMNS)], colWidths=[w * mm for w in WIDTHS_MM])
    table.setStyle(table_style([("GRID", (0, 0), (-1, -1), 0.4, RULE)]))
    return table


def _totals(rows: list[tuple[str, str]]) -> Table:
    table = Table([[para(a, SANS, 8), para(b, SANS, 8)] for a, b in rows], [60 * mm, 80 * mm])
    table.setStyle(table_style([("LINEBELOW", (0, 0), (-1, -1), 0.3, RULE)]))
    return table


class _Canvas(Canvas):  # type: ignore[misc]  # ReportLab ships no type hints
    """Holds each page until the end so the header can print "Sheet X of Y"."""

    def __init__(self, *args: Any, bbs: tuple[BbsHeader, str, bool, bool], **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._bbs = bbs
        self._held: list[dict[str, Any]] = []

    def showPage(self) -> None:  # noqa: N802 (ReportLab API name)
        self._held.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total = len(self._held)
        for number, state in enumerate(self._held, start=1):
            self.__dict__.update(state)
            _decorate(self, *self._bbs, number, total)
            super().showPage()
        super().save()


def _decorate(
    canvas: Canvas,
    header: BbsHeader,
    partial: str,
    stale: bool,
    provisional: bool,
    number: int,
    total: int,
) -> None:
    top = PAGE_HEIGHT - MARGIN
    rows = [
        [
            header_cell("Project / site", header.project, note=header.code_short),
            header_cell("Schedule ref", header.schedule_ref),
            header_cell("Drawing ref", header.drawing_ref),
            header_cell("Sheet", f"{number} of {total}"),
        ],
        [
            header_cell("Prepared by", header.prepared_by, signature=True),
            header_cell("Checked by", header.checked_by, signature=True),
            header_cell("Date", header.date_text),
            header_cell("Rev.", header.revision),
        ],
    ]
    logo_w = 40 * mm
    table = Table(rows, colWidths=[(CONTENT_WIDTH - logo_w) / 4] * 4)
    table.setStyle(table_style([("GRID", (0, 0), (-1, -1), 0.5, colors.black)]))
    _, height = table.wrap(CONTENT_WIDTH - logo_w, HEADER_HEIGHT)
    canvas.saveState()
    canvas.setLineWidth(0.5)
    canvas.rect(MARGIN, top - height, logo_w, height)
    canvas.setFont(SANS_BOLD, 10)
    canvas.drawString(MARGIN + 2 * mm, top - height / 2 - 1 * mm, header.company or "Bar schedule")
    table.drawOn(canvas, MARGIN + logo_w, top - height)
    line = top - HEADER_HEIGHT - 3 * mm
    if stale:  # red and in words: black-and-white safe
        canvas.setFont(SANS_BOLD, 10)
        canvas.setFillColor(FAIL_RED)
        canvas.drawString(MARGIN, line, NOT_FOR_CUTTING)
        canvas.setFillColor(colors.black)
        line -= 4.5 * mm
    if provisional:  # in words, on every page, as the stale line
        canvas.setFont(SANS_BOLD, 10)
        canvas.drawString(MARGIN, line, PROVISIONAL_MARKS)
        line -= 4.5 * mm
    if partial:
        canvas.setFont(SANS_BOLD, 8.5)
        canvas.drawString(MARGIN, line, partial)
    canvas.setStrokeColor(RULE)
    canvas.line(MARGIN, MARGIN + 6 * mm, PAGE_WIDTH - MARGIN, MARGIN + 6 * mm)
    canvas.setFont(SANS, 7.5)
    canvas.drawString(MARGIN, MARGIN + 2 * mm, f"BS 8666:2020 shape codes. {DISCLAIMER}")
    canvas.restoreState()
