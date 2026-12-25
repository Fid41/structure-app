"""Member drawings to PDF (spec 26 step 3, unit 6.5c-1): laid-out sheets drawn with ReportLab.

Every sheet is a page of its paper size (landscape A3 or A4). The page is drawn in paper mm, so
a view drawn at 1:n prints at 1:n: a dimension line's printed length times n is its figure.
Black ink only (black-and-white safe): lines by weight and dash, solid fills for marks. Texts
use the embedded Inter the engine measured them with. A part of a cut view is clipped to its
window; its texts are drawn whole when anchored in the window. Clash and move highlights are
on-screen only and never printed.
"""

from collections.abc import Sequence
from io import BytesIO

from reportlab.pdfgen.canvas import Canvas

from engine.drawings.scene import (
    Circle,
    Dimension,
    Drawing,
    Item,
    Leader,
    Polyline,
    Text,
    text_ascent_descent_mm,
)
from engine.drawings.sheet import PAPERS, Sheet
from engine.reports.fonts import SANS, register_fonts

MM = 72 / 25.4  # PDF points per mm
# Line weights on paper (mm) and dash patterns: drafting practice, black-and-white safe.
WEIGHT_mm = {"concrete": 0.35, "bar": 0.5, "outline": 0.25, "link": 0.25}
THIN_mm = 0.18  # grids, dimensions, leaders
DASH_mm = (1.5, 0.8)
GRID_DASH_mm = (4.0, 1.0, 0.5, 1.0)
ANCHOR = {"start": 0.0, "middle": 0.5, "end": 1.0}


def build_drawings_pdf(pages: Sequence[tuple[Drawing, Sheet]], title: str) -> bytes:
    """One page per sheet, in order; identical inputs give identical bytes."""
    register_fonts()
    out = BytesIO()
    c = Canvas(out, invariant=1, initialFontName=SANS, initialFontSize=3.5)  # no Helvetica
    c.setTitle(title)
    for drawing, sheet in pages:
        spec = PAPERS[sheet.paper]
        c.setPageSize((spec.width_mm * MM, spec.height_mm * MM))
        c.saveState()
        c.scale(MM, MM)  # draw in paper mm
        for item in sheet.items:
            draw_item(c, item)
        for placed in sheet.views:
            view = drawing.view(placed.view_id)
            c.saveState()
            c.translate(*placed.offset)
            if placed.window is not None:
                x0, y0, x1, y1 = placed.window
                path = c.beginPath()
                path.rect(x0, y0, x1 - x0, y1 - y0)
                c.clipPath(path, stroke=0, fill=0)
            for item in view.items:
                if not isinstance(item, Text):
                    draw_item(c, item)
            c.restoreState()
            c.saveState()  # texts whole, not clipped: those anchored in the window
            c.translate(*placed.offset)
            for text in view.texts():
                if placed.window is None or _inside(text.at, placed.window):
                    draw_item(c, text)
            c.restoreState()
        c.restoreState()
        c.showPage()
    c.save()
    return out.getvalue()


def _inside(p: tuple[float, float], box: tuple[float, float, float, float]) -> bool:
    return box[0] <= p[0] <= box[2] and box[1] <= p[1] <= box[3]


def draw_item(c: Canvas, item: Item) -> None:
    c.setStrokeGray(0)
    c.setFillGray(0)
    c.setDash()
    if isinstance(item, Polyline):
        c.setLineWidth(WEIGHT_mm.get(item.layer, THIN_mm))
        if item.layer == "grid":
            c.setDash(list(GRID_DASH_mm))
        elif item.dashed:
            c.setDash(list(DASH_mm))
        path = c.beginPath()
        path.moveTo(*item.points[0])
        for p in item.points[1:]:
            path.lineTo(*p)
        if item.closed:
            path.close()
        c.drawPath(path, stroke=1, fill=1 if item.solid else 0)
    elif isinstance(item, Circle):
        c.setLineWidth(THIN_mm)
        c.circle(*item.centre, item.radius_mm, stroke=1, fill=1 if item.filled else 0)
    elif isinstance(item, Leader):
        c.setLineWidth(THIN_mm)
        path = c.beginPath()
        path.moveTo(*item.points[0])
        for p in item.points[1:]:
            path.lineTo(*p)
        c.drawPath(path, stroke=1, fill=0)
    elif isinstance(item, Dimension):
        c.setLineWidth(THIN_mm)
        (a, b) = item.line()
        c.line(*a, *b)
        for ta, tb in item.ticks():
            c.line(*ta, *tb)
        ascent, descent = text_ascent_descent_mm(item.height_mm)
        centre, angle = item.text_centre(), item.text_angle_deg()
        _text(c, item.text, item.height_mm, centre, angle, "middle", -(ascent - descent) / 2)
    elif isinstance(item, Text):
        _text(c, item.text, item.height_mm, item.at, item.angle_deg, item.anchor, 0.0)


def _text(
    c: Canvas,
    text: str,
    size_mm: float,
    at: tuple[float, float],
    angle_deg: float,
    anchor: str,
    baseline_mm: float,
) -> None:
    """`text` with its anchor at `at` (baseline `baseline_mm` above it), turned `angle_deg`."""
    c.saveState()
    c.translate(*at)
    if angle_deg:
        c.rotate(angle_deg)
    c.setFont(SANS, size_mm)
    width = c.stringWidth(text, SANS, size_mm)
    c.drawString(-ANCHOR[anchor] * width, baseline_mm, text)
    c.restoreState()
