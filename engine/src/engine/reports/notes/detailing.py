"""Detailing in the Structural Notes (spec 24 step 24c-2): part f (the element's member drawing
views, laid out again at the scale they print at here), part g (the bar schedule rows of the
element) and Module 8 (the bar bending schedule). Drawn by the drawing PDF's own renderer from
the spec 26 scenes; every row and total is the bar bending schedule's own."""

from collections.abc import Sequence
from dataclasses import dataclass

from reportlab.lib.units import mm
from reportlab.platypus import Flowable, KeepTogether, Spacer, Table

from engine.codes.base import DesignCode
from engine.design.errors import DesignInputError
from engine.detailing.bbs import (
    FOUNDATIONS,
    MemberType,
    Schedule,
    ScheduleRow,
    building_schedule,
)
from engine.drawings.catalog import DrawingCatalog
from engine.drawings.printing import shown
from engine.drawings.scene import Drawing, DrawingHead, View
from engine.drawings.sheet import sheet_title
from engine.model.elements import Beam, Column, Element, Foundation, Slab
from engine.model.project import Project
from engine.reports.bbs_sheet import COLUMNS, row_cells, totals_rows
from engine.reports.drawing_pdf import draw_item
from engine.reports.fonts import SANS, SANS_BOLD
from engine.reports.notes.basis import word_width
from engine.reports.notes.keep import lead_in
from engine.reports.notes.toc import heading
from engine.reports.sheet_body import key_values
from engine.reports.styles import CONTENT_WIDTH, FILL_HEAD, MUTED, RULE, para, table_style

# Print scales a drawing view may be reduced to (1:n), never larger than drawn.
PRINT_SCALES = (10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000)
VIEW_BOX_mm = (CONTENT_WIDTH / mm, 180.0)
TABLE_TEXT = 6.5


@dataclass
class ViewFlowable(Flowable):  # type: ignore[misc]  # ReportLab ships no type hints
    """One drawing view at the size it was laid out (`factor` 1), or reduced."""

    view: View
    factor: float = 1.0

    def __post_init__(self) -> None:
        Flowable.__init__(self)
        x0, y0, x1, y1 = self.view.bounds()
        self.origin = (x0, y0)
        self.size_mm = ((x1 - x0) * self.factor, (y1 - y0) * self.factor)

    def wrap(self, available_width: float, available_height: float) -> tuple[float, float]:
        return self.size_mm[0] * mm, self.size_mm[1] * mm

    def draw(self) -> None:
        c = self.canv
        c.saveState()
        c.scale(mm * self.factor, mm * self.factor)
        c.translate(-self.origin[0], -self.origin[1])
        for item in self.view.items:
            draw_item(c, item)
        c.restoreState()


def drawing_of(catalog: DrawingCatalog, element: Element) -> DrawingHead | None:
    """The member drawing that shows the element: a beam's line, a slab's floor, a column's or
    footing's group."""
    for head in catalog.heads:
        names = (
            {part for m in head.members for part in m.split("+")}
            if isinstance(element, Beam)
            else set(head.members)
        )
        if element.id in names:
            return head
    return None


def fit(view: View) -> float:
    """How much of its laid out size the view may keep on the page (1 or more: it fits)."""
    x0, y0, x1, y1 = view.bounds()
    return float(min(VIEW_BOX_mm[0] / (x1 - x0), VIEW_BOX_mm[1] / (y1 - y0)))


def book_drawing(catalog: DrawingCatalog, project: Project, drawn: Drawing) -> Drawing:
    """The drawing with each view too large for the page laid out again (labels placed afresh,
    texts at their normal height) at the largest standard scale at which it fits."""
    drawing = drawn
    scales = {v.id: v.scale for v in drawn.views}
    while True:
        smaller = {
            v.id: next(n for n in PRINT_SCALES if n > v.scale)
            for v in drawing.views
            if fit(v) < 1 and v.scale < PRINT_SCALES[-1]
        }
        if not smaller:
            return drawing
        scales |= smaller
        drawing, _, _ = shown(catalog, project, drawn.id, scales)


def detailing_part(project: Project, catalog: DrawingCatalog, element: Element) -> list[Flowable]:
    """Part f: each view of the element's member drawing, the true scale on the page first,
    then the drawing reference ("Elevation – 1:100 (1:50 on drawing S-B-01)"), and its bar key."""
    head = drawing_of(catalog, element)
    if head is None:
        return [para("No member drawing shows this element.", SANS, 8.5, MUTED)]
    if head.reason:
        return [para(f"Not drawn: {head.reason}", SANS, 8.5, MUTED)]
    drawn, edit, _ = shown(catalog, project, head.id)
    drawing = book_drawing(catalog, project, drawn)
    number = sheet_title(project, drawn, edit, catalog.default_number(head.id)).number
    title = para(f"Drawing {number}: {drawing.title}", SANS, 8.5, MUTED)
    story: list[Flowable] = [lead_in(title)]
    for view in drawing.views:
        on_drawing = drawn.view(view.id)
        printed, scale = ViewFlowable(view), f"1:{view.scale}"
        if fit(view) < 1:  # no standard scale fits: the drawing's own view, reduced
            printed, scale = ViewFlowable(on_drawing, fit(on_drawing)), "reduced, not to scale"
        caption = f"{view.title} – {scale} (1:{on_drawing.scale} on drawing {number})"
        story.append(KeepTogether([para(caption, SANS_BOLD, 8.5), printed]))
        story.append(Spacer(0, 3 * mm))
    if drawing.bar_key:
        story += [para("Bar key", SANS_BOLD, 8.5), key_values(list(drawing.bar_key))]
    return story


def column_widths(texts: Sequence[Sequence[str]]) -> list[float]:
    """Each column wide enough for its longest word, header or cell, so text wraps at spaces
    only (as Module 1's tables); the rest of the page width goes to the members column."""
    widths = [
        max(
            word_width(header, SANS_BOLD, TABLE_TEXT),
            *(word_width(row[i], SANS, TABLE_TEXT) for row in texts),
        )
        for i, header in enumerate(COLUMNS)
    ]
    return [CONTENT_WIDTH - sum(widths[1:]), *widths[1:]]


def _schedule_table(rows: Sequence[ScheduleRow]) -> Table:
    texts = [row_cells(r) for r in rows]
    cells = [[para(c, SANS_BOLD, TABLE_TEXT) for c in COLUMNS]]
    cells += [[para(c, SANS, TABLE_TEXT) for c in row] for row in texts]
    out = Table(cells, colWidths=column_widths(texts), hAlign="LEFT", repeatRows=1)
    out.setStyle(
        table_style(
            [
                ("BACKGROUND", (0, 0), (-1, 0), FILL_HEAD),
                ("LINEBELOW", (0, 0), (-1, -1), 0.25, RULE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return out


def schedule_part(schedule: Schedule | str, element: Element) -> list[Flowable]:
    """Part g: the bar schedule rows naming the element (its group's rows), as scheduled."""
    if isinstance(schedule, str):
        return [para(f"Bar schedule not available: {schedule}", SANS, 8.5, MUTED)]
    rows = [r for r in schedule.rows if element.id in r.member_ids]
    if not rows:
        return [para("No scheduled bars.", SANS, 8.5, MUTED)]
    return [_schedule_table(rows)]


def schedule_module(schedule: Schedule | str) -> list[Flowable]:
    """Module 8: the schedule's rows and totals (by size, by storey, the total with wastage),
    with its partial line and warnings."""
    story: list[Flowable] = [heading("Module 8 – Bar bending schedule", 0, "module-bar_schedule")]
    if isinstance(schedule, str):
        return [*story, para(f"Bar schedule not available: {schedule}", SANS, 9, MUTED)]
    if schedule.partial:
        story.append(para(schedule.partial, SANS_BOLD, 9))
    story += [Spacer(0, 2 * mm), _schedule_table(schedule.rows), Spacer(0, 3 * mm)]
    story += [para("Totals", SANS_BOLD, 9), key_values(totals_rows(schedule))]
    story += [Spacer(0, 2 * mm), para(schedule.rounding_rule, SANS, 8, MUTED)]
    story += [para(w, SANS, 8, MUTED) for w in schedule.warnings]
    return story


def book_schedule(
    project: Project, code: DesignCode, selected: Sequence[Element] | None
) -> Schedule | str:
    """The book's schedule: the whole building, or (selected coverage) the storeys and member
    types of the selected elements, the schedule's own partial filter; or why it cannot be
    made."""
    storeys: list[str] | None = None
    types: list[MemberType] | None = None
    if selected is not None:
        storeys = sorted({s for e in selected for s in _storeys(project, e)})
        types = sorted({MEMBER_TYPES[type(e)] for e in selected if type(e) in MEMBER_TYPES})
    try:
        wastage = project.settings.bbs_wastage_percent
        return building_schedule(project, code, wastage, storeys, types)
    except DesignInputError as error:
        return str(error)


MEMBER_TYPES: dict[type, MemberType] = {
    Beam: "beam",
    Slab: "slab",
    Column: "column",
    Foundation: "foundation",
}


def _storeys(project: Project, element: Element) -> list[str]:
    if isinstance(element, Foundation):
        return [FOUNDATIONS]
    if isinstance(element, Column):
        ids = [s.id for s in project.storeys]
        return ids[ids.index(element.storey_from) : ids.index(element.storey_to) + 1]
    return [element.storey_id] if isinstance(element, Beam | Slab) else []
