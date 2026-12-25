"""Keep-with-next in the Structural Notes (spec 24): a heading never ends a page. Before each
run of headings a marker measures them with the start of what follows (a table's header and
first real row, else the whole flowable) and moves to the next page when they do not fit."""

from collections.abc import Sequence

from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import CondPageBreak, Flowable, KeepTogether, Paragraph, Spacer, Table
from reportlab.platypus.doctemplate import ActionFlowable
from reportlab.platypus.flowables import UseUpSpace

from engine.reports.fonts import SANS_BOLD

_ANY_HEIGHT = 1e6  # room enough to measure a flowable whole


def lead_in(p: Paragraph) -> Paragraph:
    """A line that introduces what follows, kept with it as a heading is."""
    p.lead_in = True
    return p


def is_heading(f: Flowable) -> bool:
    """Every title in the book is a bold paragraph."""
    return isinstance(f, Paragraph) and (f.style.fontName == SANS_BOLD or hasattr(f, "lead_in"))


class KeepNext(CondPageBreak):  # type: ignore[misc]  # ReportLab ships no type hints
    """Breaks the page when `following` (headings, then the first content) does not fit."""

    def __init__(self, following: Sequence[Flowable]) -> None:
        super().__init__(0)
        self.following = following

    def wrap(self, available_width: float, available_height: float) -> tuple[float, float]:
        if self._doctemplateAttr("frame")._atTop:  # a new page gives no more room
            return 0, 0
        self.height = sum(start_height(f, self.canv, available_width) for f in self.following)
        super().wrap(available_width, available_height)
        return 0, 0


def start_height(f: Flowable, canvas: Canvas, room: float) -> float:
    """The height of the first piece of `f` that may stand at the foot of a page."""
    if isinstance(f, KeepTogether):
        return sum(start_height(x, canvas, room) for x in f._content)
    height = float(f.wrapOn(canvas, room, _ANY_HEIGHT)[1])
    if not isinstance(f, Table):
        return height
    rows = f._cellvalues
    first = int(f.repeatRows)
    while first < len(rows) - 1 and not any(rows[first][1:]):  # a group title row in the table
        first += 1
    return float(sum(f._rowHeights[: first + 1]))


def keep_with_next(story: Sequence[Flowable]) -> list[Flowable]:
    """`story` with a marker before each run of headings."""
    out: list[Flowable] = []
    run_end = 0
    for i, f in enumerate(story):
        if i >= run_end and is_heading(f):
            run_end = i
            while run_end < len(story) and (
                is_heading(story[run_end]) or isinstance(story[run_end], Spacer)
            ):
                run_end += 1
            content = story[run_end : run_end + 1]
            if content and not isinstance(content[0], ActionFlowable | UseUpSpace):
                out.append(KeepNext([*story[i:run_end], *content]))
        out.append(f)
    return out
