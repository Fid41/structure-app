"""Structural Notes (spec 24), step 24a: the book as PDF bytes.

A4 portrait: the cover page, then the contents (page numbers from a two-pass build), the
engineer overrides page (when there are any) and Module 1, the design basis. Every page after
the cover carries the header (company, project, report number, page X of Y / drawn by, checked
by, date and revision, status) and every page the footer disclaimer. The same inputs give
identical bytes. Nothing is calculated here.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from io import BytesIO
from typing import Any, Literal, get_args

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    Flowable,
    Frame,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Spacer,
    Table,
)
from reportlab.platypus.doctemplate import BaseDocTemplate
from reportlab.platypus.tableofcontents import TableOfContents

from engine.calc_trace.schemas import CalcStepModel, DesignResultModel
from engine.codes import get_code
from engine.detailing.bbs import Schedule
from engine.drawings.catalog import DrawingCatalog
from engine.io.traces import StoredTrace
from engine.model.elements import Column
from engine.model.project import Project
from engine.reports.bbs_sheet import PROVISIONAL_MARKS
from engine.reports.calc_sheet import DISCLAIMER, header_cell
from engine.reports.fonts import SANS, SANS_BOLD, register_fonts
from engine.reports.notes.basis import design_basis
from engine.reports.notes.coverage import (
    ELEMENT_MODULES,
    Entry,
    Stored,
    book_order,
    stored,
    summary_rows,
)
from engine.reports.notes.detailing import (
    book_schedule,
    detailing_part,
    schedule_module,
    schedule_part,
)
from engine.reports.notes.explain import MODULE_TEXT
from engine.reports.notes.keep import keep_with_next
from engine.reports.notes.layout import LANDSCAPE, key_plan, layout_module, module_plans
from engine.reports.notes.load_path import load_path_module, slab_rows
from engine.reports.notes.overrides import overrides_page
from engine.reports.notes.sections import element_section
from engine.reports.notes.summary import summary_module
from engine.reports.notes.toc import heading
from engine.reports.sheet_body import key_values
from engine.reports.sheet_content import Detail
from engine.reports.styles import (
    CONTENT_WIDTH,
    MARGIN,
    PAGE_HEIGHT,
    PAGE_WIDTH,
    RULE,
    para,
    table_style,
)

Module = Literal[
    "overrides",
    "basis",
    "structural_layout",
    "load_path",
    "slabs",
    "beams",
    "columns",
    "foundations",
    "bar_schedule",
    "summary",
]
MODULES: tuple[Module, ...] = get_args(Module)
# (elements laid out so far, counted over every layout pass; the element's heading)
Progress = Callable[[int, str], None]
HEADER_GAP = 5 * mm
FOOTER_HEIGHT = 9 * mm


@dataclass(frozen=True)
class NotesHeader:
    """Cover and page header fields (request only in 24a; saved with the project in 24e)."""

    project: str
    client: str = ""
    engineer: str = ""
    checker: str = ""
    company: str = ""
    report_number: str = ""
    revision: str = ""
    date_text: str = ""
    status: str = ""
    model_revision: int | None = None  # the model snapshot the book was built from


class _Book(BaseDocTemplate):  # type: ignore[misc]  # ReportLab ships no type hints
    progress: Progress | None = None
    laid_out = 0

    def afterFlowable(self, flowable: Flowable) -> None:  # noqa: N802 (ReportLab API name)
        level = getattr(flowable, "toc_level", None)
        if level is not None:
            key = flowable.toc_key
            self.canv.bookmarkPage(key)
            self.notify("TOCEntry", (level, flowable.toc_text, self.page, key))
            # an element laid out (each pass); Module 2 sub-headings are not elements
            if key.startswith("element-") and self.progress is not None:
                self.laid_out += 1
                self.progress(self.laid_out, flowable.toc_text)


class _BookCanvas(Canvas):  # type: ignore[misc]
    """Holds each page until the end so the header can print "Page X of Y" (cover excluded
    from the header, counted in the pages)."""

    def __init__(
        self, *args: Any, notes_header: NotesHeader, banner: str = "", **kwargs: Any
    ) -> None:
        super().__init__(*args, **kwargs)
        self._notes_header = notes_header
        self._banner = banner  # printed under the header on every page (provisional marks)
        self._held: list[dict[str, Any]] = []

    def showPage(self) -> None:  # noqa: N802
        self._held.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total = len(self._held)
        for number, state in enumerate(self._held, start=1):
            self.__dict__.update(state)
            width, height = self._pagesize  # portrait, or a landscape plan page
            if number > 1:
                _draw_header(self, self._notes_header, number, total, width, height)
                if self._banner:
                    self.saveState()
                    self.setFont(SANS_BOLD, 7)
                    gap = _header_height(self._notes_header) + 3.5 * mm
                    self.drawString(MARGIN, height - MARGIN - gap, self._banner)
                    self.restoreState()
            _draw_footer(self, width)
            super().showPage()
        super().save()


def _report_text(notes: NotesHeader) -> str:
    revision = None if notes.model_revision is None else f"Model revision {notes.model_revision}"
    return " · ".join(x for x in (notes.report_number, revision) if x)


def _header_table(
    notes: NotesHeader, number: int, total: int, content_width: float = CONTENT_WIDTH
) -> Table:
    width = content_width / 4
    rows = [
        [
            header_cell("Company", notes.company),
            header_cell("Project", notes.project),
            header_cell("Report no.", _report_text(notes)),
            header_cell("Page", f"{number} of {total}"),
        ],
        [
            header_cell("Drawn by", notes.engineer, signature=True),
            header_cell("Checked by", notes.checker, signature=True),
            header_cell(
                "Date / Rev.", " · ".join(x for x in (notes.date_text, notes.revision) if x)
            ),
            header_cell("Status", notes.status),
        ],
    ]
    table = Table(rows, colWidths=[width] * 4)
    table.setStyle(
        table_style(
            [("GRID", (0, 0), (-1, -1), 0.5, colors.black), ("VALIGN", (0, 0), (-1, -1), "TOP")]
        )
    )
    return table


def _header_height(notes: NotesHeader) -> float:
    _, height = _header_table(notes, 999, 999).wrap(CONTENT_WIDTH, PAGE_HEIGHT)
    return float(height)


def _draw_header(
    canvas: Canvas, notes: NotesHeader, number: int, total: int, page_w: float, page_h: float
) -> None:
    table = _header_table(notes, number, total, page_w - 2 * MARGIN)
    _, height = table.wrap(page_w - 2 * MARGIN, page_h)
    canvas.saveState()
    table.drawOn(canvas, MARGIN, page_h - MARGIN - height)
    canvas.restoreState()


def _draw_footer(canvas: Canvas, page_w: float) -> None:
    canvas.saveState()
    canvas.setStrokeColor(RULE)
    canvas.setLineWidth(0.5)
    canvas.line(MARGIN, MARGIN + 6 * mm, page_w - MARGIN, MARGIN + 6 * mm)
    canvas.setFont(SANS, 7.5)
    canvas.drawString(MARGIN, MARGIN + 2 * mm, DISCLAIMER)
    canvas.restoreState()


def _cover(project: Project, notes: NotesHeader) -> list[Flowable]:
    rows = [
        ("Project", notes.project),
        ("Client", notes.client),
        ("Engineer", notes.engineer),
        ("Checker", notes.checker),
        ("Company", notes.company),
        ("Report no.", notes.report_number),
        ("Revision", notes.revision),
        ("Date", notes.date_text),
        ("Status", notes.status),
        ("Design code", project.settings.code_edition_text()),
    ]
    return [
        Spacer(0, 50 * mm),
        para("Structural Notes", SANS_BOLD, 26),
        Spacer(0, 6 * mm),
        para(notes.project, SANS_BOLD, 15),
        Spacer(0, 20 * mm),
        key_values([(k, v) for k, v in rows if v]),
    ]


def _contents() -> list[Flowable]:
    toc = TableOfContents()
    toc.levelStyles = [
        ParagraphStyle("toc0", fontName=SANS_BOLD, fontSize=10, leading=14),
        ParagraphStyle("toc1", fontName=SANS, fontSize=9, leading=12, leftIndent=8 * mm),
    ]
    return [para("Contents", SANS_BOLD, 13), Spacer(0, 4 * mm), toc, PageBreak()]


def _load_path(
    project: Project,
    entries: Sequence[Entry],
    designs: Mapping[str, Stored],
    traces: Mapping[str, StoredTrace],
    printed: Sequence[Entry],
) -> list[Flowable]:
    """Module 2: every slab of the building marked with what the book does with it, the
    take-down of the printed columns, and the excluded columns named."""
    elements = {e.id: e for e in project.elements}
    marks = {
        e.element_id: (
            f"excluded – {e.excluded}"
            if e.excluded
            else f"typical of {e.typical_of}"
            if e.typical_of
            else "printed"
        )
        for e in entries
    }
    columns = [
        (e.element_id, DesignResultModel.from_domain(designs[e.element_id][0]).steps)
        for e in printed
        if isinstance(elements[e.element_id], Column)
    ]
    left_out = [
        e.element_id
        for e in entries
        if e.excluded is not None and isinstance(elements[e.element_id], Column)
    ]

    def steps_of(element_id: str) -> Sequence[CalcStepModel] | None:
        if element_id not in traces:
            return None
        return DesignResultModel.from_domain(stored(project, traces, element_id)[0]).steps

    return load_path_module(project, slab_rows(project, steps_of, marks), columns, left_out)


def _intro(module: str) -> list[Flowable]:
    return [Spacer(0, 2 * mm), para(MODULE_TEXT[module], SANS, 9), Spacer(0, 3 * mm)]


def _introduced(module: str, story: list[Flowable], explanations: bool) -> list[Flowable]:
    """`story` with the module's paragraph under its title."""
    return [story[0], *_intro(module), *story[1:]] if explanations else story


def build_notes(
    project: Project,
    header: NotesHeader,
    modules: Sequence[Module] = MODULES,
    entries: Sequence[Entry] = (),
    traces: Mapping[str, StoredTrace] | None = None,
    detail: Detail = "full",
    progress: Progress | None = None,
    selected: Sequence[str] | None = None,
    explanations: bool = False,
) -> bytes:
    """The book as PDF bytes (identical for identical inputs). `entries` are the coverage:
    printed and typical elements need a stored design and trace in `traces`. `selected`: the
    element ids of a selected coverage (the bar schedule then covers their storeys and member
    types only). `explanations`: the plain-language paragraphs under the modules' titles and
    the results and checks (spec 24 step 24d)."""
    register_fonts()
    code = get_code(project.settings.code, project.settings.code_settings())
    story: list[Flowable] = [
        *_cover(project, header),
        NextPageTemplate("body"),
        PageBreak(),
        *_contents(),
    ]
    parts: list[list[Flowable]] = []  # each starts on a new page
    landscape_body = PAGE_WIDTH - 2 * MARGIN - FOOTER_HEIGHT - _header_height(header) - HEADER_GAP
    if "overrides" in modules and project.overrides:
        parts.append(overrides_page(project))
    if "basis" in modules:
        parts.append(_introduced("basis", design_basis(project, code), explanations))
    if "structural_layout" in modules:
        parts.append(layout_module(project))
    elements_by_id = {e.id: e for e in project.elements}
    chosen = None if selected is None else [elements_by_id[i] for i in selected]
    schedule = book_schedule(project, code, chosen) if entries else ""
    catalog = DrawingCatalog(project)
    banner = PROVISIONAL_MARKS if isinstance(schedule, Schedule) and schedule.provisional else ""
    designs = {
        e.element_id: stored(project, traces or {}, e.element_id)
        for e in entries
        if e.excluded is None
    }
    elements = {e.id: e for e in project.elements}
    order = book_order(project)
    printed = sorted((e for e in entries if e.printed), key=lambda e: order[e.element_id])
    if "load_path" in modules and entries:
        path = _load_path(project, entries, designs, traces or {}, printed)
        parts.append(_introduced("load_path", path, explanations))
    for module, number, title, kind in ELEMENT_MODULES:
        mine = [e for e in printed if isinstance(elements[e.element_id], kind)]
        if module not in modules or not mine:
            continue
        in_book = [
            elements[e.element_id]
            for e in entries
            if e.excluded is None and isinstance(elements[e.element_id], kind)
        ]
        for i, e in enumerate(mine):
            typical = [x.element_id for x in entries if x.typical_of == e.element_id]
            result, design = designs[e.element_id]
            element = elements[e.element_id]
            key = key_plan(project, element, typical)
            after = [
                Spacer(0, 3 * mm),
                *detailing_part(project, catalog, element, landscape_body / mm),
                para("g. Bar schedule extract", SANS_BOLD, 10),
                *schedule_part(schedule, element),
            ]
            section = element_section(
                project, element, result, design, detail, typical, key, after, explanations
            )
            first: list[Flowable] = []
            if i == 0:  # the module's plans open it; their page template goes first
                template, *plans = module_plans(project, module, in_book)
                first = [template, heading(f"Module {number} – {title}", 0, f"module-{module}")]
                first += plans
                if explanations:  # under the title, or after landscape plans (they fill the page)
                    at = len(first) if template.action[1] == LANDSCAPE else 2
                    first[at:at] = _intro(module)
            parts.append([*first, *section])
    if "bar_schedule" in modules and entries:
        parts.append(_introduced("bar_schedule", schedule_module(schedule), explanations))
    if "summary" in modules and entries:
        table = summary_module(*summary_rows(project, entries, designs))
        parts.append(_introduced("summary", table, explanations))
    for i, part in enumerate(parts):
        # a part opening on a plan page of its own orientation sets the template first
        lead = [part[0]] if part and isinstance(part[0], NextPageTemplate) else []
        rest = keep_with_next(part[len(lead) :])
        story += [*lead, PageBreak(), *rest] if i else [*lead, *rest]
    usable = PAGE_HEIGHT - 2 * MARGIN - FOOTER_HEIGHT
    frames = {
        "cover": Frame(MARGIN, MARGIN + FOOTER_HEIGHT, CONTENT_WIDTH, usable, 0, 0, 0, 0),
        "body": Frame(
            MARGIN,
            MARGIN + FOOTER_HEIGHT,
            CONTENT_WIDTH,
            usable - _header_height(header) - HEADER_GAP,
            0,
            0,
            0,
            0,
        ),
    }
    landscape = Frame(
        MARGIN, MARGIN + FOOTER_HEIGHT, PAGE_HEIGHT - 2 * MARGIN, landscape_body, 0, 0, 0, 0
    )
    buffer = BytesIO()
    doc = _Book(
        buffer,
        pagesize=(PAGE_WIDTH, PAGE_HEIGHT),
        invariant=1,
        initialFontName=SANS,
        title=f"Structural Notes – {header.project}",
        pageTemplates=[
            *(PageTemplate(id=k, frames=[f]) for k, f in frames.items()),
            PageTemplate(id=LANDSCAPE, frames=[landscape], pagesize=(PAGE_HEIGHT, PAGE_WIDTH)),
        ],
    )

    def canvas_maker(*args: Any, **kwargs: Any) -> Canvas:
        return _BookCanvas(*args, notes_header=header, banner=banner, **kwargs)

    doc.progress = progress
    doc.multiBuild(story, canvasmaker=canvas_maker)
    return buffer.getvalue()
