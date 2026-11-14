"""BMD and SFD as vector drawings for the calc sheet (spec 06 step 2b).

The plot points and peak labels come from `analysis.diagram`, the same source as the calc
panel diagrams; this module only maps x and values to points on the page and prints the
engine's label text. Drawn as in the panel: BMD sagging below the beam line (tension side),
SFD positive above, the curve broken at each support. Black outline on a light grey fill, so
the diagrams read in black and white.
"""

from dataclasses import dataclass

from reportlab.graphics.shapes import Drawing, Line, Polygon, String
from reportlab.lib import colors
from reportlab.lib.units import mm

from engine.analysis import diagram
from engine.analysis.patterns import PatternResult
from engine.reports.fonts import SANS
from engine.reports.styles import MUTED

HEIGHT: float = 40 * mm
PAD_X: float = 4 * mm
AMPLITUDE: float = 12 * mm  # from the beam line to the largest value
LABEL_SIZE = 7  # pt
LINE_HEIGHT = 9  # pt, between the two label lines
LABEL_GAP = 2.5  # pt, between the curve and its label
EDGE_ZONE: float = 18 * mm  # labels this close to an end are anchored to the edge
SUPPORT_SIZE = 2.5  # pt, half-width of a support mark
FILL = colors.HexColor("#E2E5E9")  # border token (ui-context.md §2)


@dataclass(frozen=True)
class PlotPoint:
    x_m: float
    max: float
    min: float


@dataclass(frozen=True)
class Envelope:
    """One diagram: a list of points per span (so the curve breaks at supports) and the
    peaks to label."""

    segments: tuple[tuple[PlotPoint, ...], ...]
    labels: tuple[diagram.Peak, ...]


@dataclass(frozen=True)
class BeamDiagrams:
    moment: Envelope
    shear: Envelope


def beam_diagrams(result: PatternResult) -> BeamDiagrams:
    """BMD and SFD data for a pattern-loading result (span lengths from the stations)."""
    spans_mm = [env.x_mm[-1] for env in result.spans]
    starts = diagram.span_starts_mm(spans_mm)
    peaks = diagram.peaks(result, spans_mm)
    moment = tuple(
        tuple(
            PlotPoint(p.x_m, p.moment_max_kNm, p.moment_min_kNm)
            for p in diagram.moment_plot(env, start)
        )
        for env, start in zip(result.spans, starts, strict=True)
    )
    shear = tuple(
        tuple(
            PlotPoint(p.x_m, p.shear_max_kN, p.shear_min_kN) for p in diagram.shear_plot(env, start)
        )
        for env, start in zip(result.spans, starts, strict=True)
    )
    return BeamDiagrams(
        moment=Envelope(moment, tuple(p for p in peaks if p.kind == "moment")),
        shear=Envelope(shear, tuple(p for p in peaks if p.kind == "shear")),
    )


def split_label(text: str) -> tuple[str, str]:
    """ "168.5 kN·m @ 2.57 m" → ("168.5 kN·m", "@ 2.57 m")."""
    value, sep, at = text.partition(" @ ")
    return (value, f"@ {at}") if sep else (text, "")


def envelope_drawing(envelope: Envelope, drawing_width_pt: float, positive_down: bool) -> Drawing:
    """The diagram as a ReportLab drawing `drawing_width_pt` points wide. Page y grows up,
    so a value drawn "down" has a lower y than the beam line."""
    drawing = Drawing(drawing_width_pt, HEIGHT)
    points = [p for segment in envelope.segments for p in segment]
    if not points:
        return drawing
    x_start, x_end = points[0].x_m, points[-1].x_m
    length = (x_end - x_start) or 1.0
    values = [abs(v) for p in points for v in (p.max, p.min)]
    largest = max([*values, *(abs(p.value) for p in envelope.labels)]) or 1.0
    baseline = HEIGHT / 2
    sign = -1.0 if positive_down else 1.0

    def px(x_m: float) -> float:
        return PAD_X + (x_m - x_start) / length * (drawing_width_pt - 2 * PAD_X)

    def py(value: float) -> float:
        return baseline + sign * value / largest * AMPLITUDE

    for segment in envelope.segments:
        for key in ("max", "min"):
            curve = [c for p in segment for c in (px(p.x_m), py(getattr(p, key)))]
            outline = [px(segment[0].x_m), baseline, *curve, px(segment[-1].x_m), baseline]
            drawing.add(Polygon(outline, fillColor=FILL, strokeColor=colors.black, strokeWidth=0.6))
    drawing.add(Line(px(x_start), baseline, px(x_end), baseline, strokeWidth=1.2))
    for x_m in [segment[0].x_m for segment in envelope.segments if segment] + [x_end]:
        x = px(x_m)
        mark = [x, baseline, x - SUPPORT_SIZE, baseline - 4, x + SUPPORT_SIZE, baseline - 4]
        drawing.add(Polygon(mark, fillColor=MUTED, strokeColor=None))
    for peak in envelope.labels:
        _label(drawing, px(peak.x_m), py(peak.value), baseline, drawing_width_pt, peak.label)
    return drawing


def _label(
    drawing: Drawing, x: float, y: float, baseline: float, drawing_width_pt: float, text: str
) -> None:
    """Two lines (value, then "@ x m") beyond the curve, on the side of the value, kept
    inside the drawing; anchored to the edge near either end."""
    value, at = split_label(text)
    if y <= baseline:  # value drawn below the line: label under it
        top = max(y - LABEL_GAP - LABEL_SIZE, LINE_HEIGHT + 1)
    else:
        top = min(y + LABEL_GAP + LINE_HEIGHT, HEIGHT - LABEL_SIZE - 1)
    anchor = "start" if x < EDGE_ZONE else "end" if x > drawing_width_pt - EDGE_ZONE else "middle"
    font = {"fontName": SANS, "fontSize": LABEL_SIZE, "textAnchor": anchor}
    drawing.add(String(x, top, value, fillColor=colors.black, **font))
    if at:
        drawing.add(String(x, top - LINE_HEIGHT, at, fillColor=MUTED, **font))
