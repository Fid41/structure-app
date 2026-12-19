"""Bar runs of building beams for the bar bending schedule (spec 25 step 1c).

Every designed beam line is turned into runs of bars: bottom bars per span, top bars per
support, through-span top bars or hangers, and links per half span, each with its x extent
along the line (from the line's first node) and its BS 8666 shape (unrounded; rounding is
`shapes.scheduled`). Decisions (founder, spec 25 step 1c; VERIFY):
- the code's simplified curtailment (`DesignCode.simplified_curtailment`) applies where every
  span is approximately equal and the line carries no point loads; otherwise every bar runs the
  full length of its span (bottom) or over the full adjacent spans (top);
- top cut-offs are measured from the support face, bottom cut-offs from the centre-line;
- fractions are rounded up to whole bars, with at least the 2 corner bars continuing;
- bars continuing over an interior support lap there (half a tension lap each side, the
  larger bar's lap); through-span top bars and hangers lap onto the support bars;
- at an end support a bar runs to the outer face less the cover and is bent down or up when
  it does not reach the end anchorage beyond the centre-line (12φ); at a fixed end without a
  span beyond, top bars need the tension anchorage beyond the face;
- 12 m stock lengths: longer runs are cut into equal pieces lapped by a tension lap;
- links: closed links (shape 51) at each half span's design spacing, the first 50 mm from the
  face; more than 2 legs: inner closed links half as wide (odd legs rounded up);
- top bars are taken as in poor bond (conservative for both codes).
"""

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from engine.analysis.beam_lines import BeamLine, beam_lines
from engine.analysis.calc_steps import support_label
from engine.calc_trace import CalcStep, trace
from engine.codes.base import BondInput, CurtailmentRules, DesignCode
from engine.design.beam_designer import code_inputs
from engine.design.errors import DesignInputError
from engine.detailing.bars import BarArrangement, parse_bars
from engine.detailing.bs8666 import bend_data
from engine.detailing.shapes import BarShape, shape
from engine.model.elements import Beam, Column, Wall
from engine.model.project import Project

STOCK_LENGTH_mm = 12000.0  # founder
LINK_FIRST_FROM_FACE_mm = 50.0  # founder
HANGER_COUNT = 2  # founder: 2 hangers at the smallest main bar size
MIN_CONTINUING_BARS = 2  # the corner bars
GROUP = "bbs"
BAR_LETTERS = "RYHT"
_LINKS = re.compile(r"φ(\d+(?:\.\d+)?) (\d+) legs @ (\d+(?:\.\d+)?)")
_EPS = 1e-6

Role = Literal["bottom", "top", "through", "hanger", "link"]


@dataclass(frozen=True)
class BarRun:
    """`count` bars of one shape over `x_start_mm` … `x_end_mm` along the line."""

    beam_id: str
    location: str  # "span1", "supportB", "span1 links"
    role: Role
    count: int
    letter: str
    shape: BarShape
    x_start_mm: float
    x_end_mm: float
    rule: str


@dataclass(frozen=True)
class LineRuns:
    line_id: str
    storey_id: str
    simplified: bool
    runs: tuple[BarRun, ...]
    steps: tuple[CalcStep, ...]
    warnings: tuple[str, ...] = ()
    support_x_mm: tuple[float, ...] = ()  # along the line, for drawings (spec 26)
    support_width_mm: tuple[float, ...] = ()


def storey_bar_runs(project: Project, code: DesignCode, storey_id: str) -> tuple[LineRuns, ...]:
    lines = beam_lines(project, storey_id)
    by_id = {x.id: x for x in lines}
    return tuple(line_bar_runs(project, code, x, by_id) for x in lines)


def line_bar_runs(
    project: Project, code: DesignCode, line: BeamLine, lines: Mapping[str, BeamLine]
) -> LineRuns:
    return _Line(project, code, line, lines).build()


class _Line:
    def __init__(
        self, project: Project, code: DesignCode, line: BeamLine, lines: Mapping[str, BeamLine]
    ) -> None:
        self.project, self.code, self.line, self.lines = project, code, line, lines
        self.rules: CurtailmentRules = code.simplified_curtailment("beam")
        self.elements = {e.id: e for e in project.elements}
        self.cover = project.settings.covers.beam_mm
        self.min_bar = project.settings.beam_detailing.min_main_bar_mm
        self.strengths = code_inputs(project, code).strengths_MPa
        self.labels = self._stored_labels()
        self.xs = [p.x_mm for p in line.supports]
        self.widths = [self._width(i) for i in range(len(self.xs))]
        self.free = [p.holder.kind == "free" for p in line.supports]
        self.runs: list[BarRun] = []
        self.steps: list[CalcStep] = []
        self.through_ends: dict[int, tuple[float, float]] = {}  # support → long top extents
        self.cover_ends: list[float] = []  # bar ends set by the cover (fit, rounded down)
        self.warnings: list[str] = []

    # --- inputs -------------------------------------------------------------------------

    def _stored_labels(self) -> dict[str, str]:
        labels: dict[str, str] = {}
        results = {r.element_id: r for r in self.project.results}
        for b in self.line.beams:
            r = results.get(b.beam_id)
            design = r.data.get("design") if r is not None else None
            sections = design.get("sections") if isinstance(design, dict) else None
            if not isinstance(sections, list):
                raise DesignInputError(f"{b.beam_id} has no stored design: run Design first")
            for x in sections:
                if isinstance(x, dict) and x.get("reinforcement"):
                    labels[str(x["location"])] = str(x["reinforcement"])
        return labels

    def _direction(self) -> tuple[float, float]:
        nodes = {n.id: n for n in self.project.nodes}
        ordered = sorted(self.line.node_x_mm.items(), key=lambda kv: kv[1])
        a, b = nodes[ordered[0][0]], nodes[ordered[-1][0]]
        length = math.hypot(b.x_mm - a.x_mm, b.y_mm - a.y_mm)
        return (b.x_mm - a.x_mm) / length, (b.y_mm - a.y_mm) / length

    def _width(self, i: int) -> float:
        holder = self.line.supports[i].holder
        element = self.elements.get(holder.element_id or "")
        if holder.kind == "column" and isinstance(element, Column):
            ux, uy = self._direction()
            a = math.radians(element.angle_deg)
            along_b = abs(ux * math.cos(a) + uy * math.sin(a))
            along_h = abs(-ux * math.sin(a) + uy * math.cos(a))
            return element.b_mm * along_b + element.h_mm * along_h
        if holder.kind == "wall" and isinstance(element, Wall):
            return element.thickness_mm
        if (
            holder.kind == "beam"
            and holder.element_id is not None
            and holder.element_id in self.lines
        ):
            carrier = self.lines[holder.element_id]
            at = holder.position_mm or 0.0
            for b in carrier.beams:
                if (
                    min(b.start_x_mm, b.end_x_mm) - _EPS
                    <= at
                    <= max(b.start_x_mm, b.end_x_mm) + _EPS
                ):
                    beam = self.elements[b.beam_id]
                    return beam.b_mm if isinstance(beam, Beam) else 0.0
        return 0.0

    def _beam_at(self, x_mm: float) -> Beam:
        best = self.line.beams[0]
        for b in self.line.beams:
            if min(b.start_x_mm, b.end_x_mm) - _EPS <= x_mm <= max(b.start_x_mm, b.end_x_mm) + _EPS:
                best = b
                break
            if x_mm > max(b.start_x_mm, b.end_x_mm):
                best = b
        beam = self.elements[best.beam_id]
        assert isinstance(beam, Beam)
        return beam

    def _kind(self, j: int) -> Literal["free", "end", "interior"]:
        if self.free[j]:
            return "free"
        return "end" if j in (0, len(self.xs) - 1) else "interior"

    def _cantilever(self, s: int) -> bool:
        return self.free[s] or self.free[s + 1]

    def _lap(self, bar_mm: float, top: bool, count: int) -> float:
        """Tension lap of `count` corner bars lapped side by side (cl. 3.12.8.13 from the
        actual cover, cover + link, and the clear distance between the laps)."""
        fc, fy = self.strengths
        link = self.project.settings.beam_detailing.link_diameter_mm
        cover = self.cover + link
        width = min(b.b_mm for b in self._beams()) - 2 * cover
        clear = (width - 2 * count * bar_mm) / (count - 1) if count > 1 else None
        bond = BondInput(
            self.line.id, "bbs", bar_mm, fc, fy, poor_bond=top, close_laps=True,
            cover_mm=cover, lap_clear_mm=clear,
        )  # fmt: skip
        return self.code.bond_lengths(bond).tension_lap_mm

    def _beams(self) -> list[Beam]:
        found = [self.elements[b.beam_id] for b in self.line.beams]
        return [b for b in found if isinstance(b, Beam)]

    def _anchorage(self, bar_mm: float) -> float:
        fc, fy = self.strengths
        bond = BondInput(self.line.id, "bbs", bar_mm, fc, fy, poor_bond=True)
        return self.code.bond_lengths(bond).tension_anchorage_mm

    # --- conditions ---------------------------------------------------------------------

    def _conditions(self) -> bool:
        spans = [
            self.xs[s + 1] - self.xs[s] for s in range(len(self.xs) - 1) if not self._cantilever(s)
        ]
        longest = max(spans, default=0.0)
        equal = all(x >= (1 - self.rules.equal_span_tolerance) * longest - _EPS for x in spans)
        points = self._point_loads()
        for key, ok, text in (
            ("spans", equal, f"spans within {self.rules.equal_span_tolerance:.0%} of the longest"),
            ("udl", not points, "no point loads" + (f" ({', '.join(points)})" if points else "")),
        ):
            self.steps.append(
                trace.step(
                    id=f"beam.{self.line.id}.bbs.condition.{key}",
                    group=GROUP,
                    title=f"Simplified curtailment condition: {text}: "
                    + ("met" if ok else "not met (bars run full length)"),
                    clause=self.rules.clause,
                    formula="",
                    template="",
                    values={},
                    value="met" if ok else "not met",
                    unit="",
                )
            )
        return equal and not points

    def _point_loads(self) -> list[str]:
        beams = {b.beam_id for b in self.line.beams}
        found = [
            load.id
            for load in self.project.loads.applied
            if load.kind == "point" and load.target_id in beams
        ]
        found += [
            other.id
            for other in self.lines.values()
            if other.id != self.line.id
            and any(
                p.holder.kind == "beam" and p.holder.element_id == self.line.id
                for p in other.supports
            )
        ]
        order = [s.id for s in self.project.storeys]
        above = order.index(self.line.storey_id) + 1
        supported = {p.node_id for p in self.line.supports}
        for e in self.project.elements:
            if isinstance(e, Column) and e.node in self.line.node_x_mm and e.node not in supported:
                low = min(order.index(e.storey_from), order.index(e.storey_to))
                if low == above:
                    found.append(e.id)
        return found

    # --- building -----------------------------------------------------------------------

    def build(self) -> LineRuns:
        simplified = self._conditions()
        for j in range(len(self.xs)):
            self._top(j, simplified)
        for s in range(len(self.xs) - 1):
            self._bottom(s, simplified)
            self._through(s, simplified)
            self._links(s)
        return LineRuns(
            self.line.id,
            self.line.storey_id,
            simplified,
            tuple(self.runs),
            tuple(self.steps),
            tuple(self.warnings),
            tuple(self.xs),
            tuple(self.widths),
        )

    def _label(self, location: str) -> tuple[str, BarArrangement]:
        text = self.labels.get(location)
        if text is None:
            raise DesignInputError(f"{self.line.id} {location} has no bars: fix the design first")
        letter = re.sub(r"^\d+", "", text)[:1]
        return letter, parse_bars(text, BAR_LETTERS)

    def _end(self, j: int, side: int, bar_mm: float, fixed: bool = False) -> tuple[float, float]:
        """Bar end at support j (side -1: the bar comes from the right, +1: from the left) and
        the leg needed, if any."""
        outer = self.xs[j] + side * (self.widths[j] / 2 - self.cover)
        if self.free[j]:
            self.cover_ends.append(self.xs[j] - side * self.cover)
            return self.xs[j] - side * self.cover, 0.0
        self.cover_ends.append(outer)
        if fixed:
            available, need = self.widths[j] - self.cover, self._anchorage(bar_mm)
        else:
            available = self.widths[j] / 2 - self.cover
            need = self.rules.end_anchorage_ratio * bar_mm
        if available >= need - _EPS:
            return outer, 0.0
        if not fixed:
            self._end_anchorage(j, bar_mm, available)
        return outer, max(bend_data(bar_mm).end_projection_mm, need - available)

    def _end_anchorage(self, j: int, bar_mm: float, room_mm: float) -> None:
        """cl. 3.12.9.4 a) with cl. 3.12.8.23: a bent bar's anchorage beyond the centre-line,
        straight to the start of the bend plus the bend's min(4r, 12φ); the bend must not start
        before the centre-line. A failure is a warning (founder)."""
        label = support_label(j)
        if any(f"end anchorage at {label}, φ{bar_mm:g}" in w for w in self.warnings):
            return
        check = end_anchorage(self.rules, bar_mm, room_mm)
        self.steps.append(
            trace.step(
                id=f"beam.{self.line.id}.bbs.anchorage.{label}.{bar_mm:g}",
                group=GROUP,
                title=f"End anchorage at {label}, φ{bar_mm:g}: {check.text}",
                clause=self.rules.clause,
                formula="anchorage = straight from the centre-line to the bend + min(4r, 12φ)",
                template="",
                values={},
                value=check.value,
                unit="mm",
                limit=check.limit,
                comparator=">=",
            )
        )
        if not check.ok:
            self.warnings.append(
                f"{self.line.id}: end anchorage at {label}, φ{bar_mm:g}: {check.text}"
            )

    def _top(self, j: int, simplified: bool) -> None:
        location = f"support{support_label(j)}"
        if location not in self.labels:
            return
        letter, arr = self._label(location)
        r = self.rules
        sides = [s for s in (j - 1, j) if 0 <= s < len(self.xs) - 1]
        cantilever = any(self._cantilever(s) for s in sides)
        fraction = (
            max(
                r.cantilever_tip_fraction if self._cantilever(s) else r.top_part_fraction
                for s in sides
            )
            if simplified
            else 1.0
        )
        long, short = _split(arr, fraction)
        for group, is_long in ((long, True), (short, False)):
            for count, bar in group:
                lap = self._lap(bar, True, count)
                ends: list[tuple[float, float]] = []
                for direction in (-1, 1):
                    span_index = j - 1 if direction == -1 else j
                    ends.append(
                        self._top_end(j, span_index, direction, bar, simplified, is_long, lap)
                    )
                (x0, leg0), (x1, leg1) = ends
                if is_long:
                    self.through_ends[j] = (x0, x1)
                rule = (
                    f"{'part' if is_long else '100 %'} of support bars"
                    if simplified
                    else "full length over the adjacent spans"
                ) + (" (cantilever)" if cantilever else "")
                self._add(location, "top", count, letter, bar, x0, x1, leg0, leg1, lap, rule)

    def _top_end(
        self,
        j: int,
        span_index: int,
        direction: int,
        bar: float,
        simplified: bool,
        long: bool,
        lap: float,
    ) -> tuple[float, float]:
        """Where a top bar over support j ends on one side."""
        r = self.rules
        if not 0 <= span_index < len(self.xs) - 1:  # line end: anchored into the support
            return self._end(j, direction, bar, fixed=True)
        far = span_index + 1 if direction == 1 else span_index
        length = abs(self.xs[far] - self.xs[j])
        face = self.xs[j] + direction * self.widths[j] / 2
        if self._cantilever(span_index):
            if not simplified or long:
                return self._end(far, direction, bar)
            return face + direction * max(
                r.cantilever_full_ratio * length, r.min_bar_ratio * bar
            ), 0.0
        back = any(self._cantilever(s) for s in (j - 1, j) if 0 <= s < len(self.xs) - 1)
        if not simplified or back:  # full span_index (cl. 3.12.10.1 beside a cantilever)
            if self._kind(far) == "end":
                return self._end(far, direction, bar)
            return self.xs[far], 0.0
        full = max(r.top_full_ratio * length, r.min_bar_ratio * bar)
        extent = max(r.top_part_ratio * length, full) if long else full
        return face + direction * extent, 0.0

    def _bottom(self, s: int, simplified: bool) -> None:
        location = f"span{s + 1}"
        letter, arr = self._label(location)
        r = self.rules
        length = self.xs[s + 1] - self.xs[s]
        cantilever = self._cantilever(s)
        simple = self._kind(s) == "end" and self._kind(s + 1) == "end"
        if not simplified or cantilever:
            fraction = 1.0
        else:
            fraction = r.simple_continue_fraction if simple else r.bottom_continue_fraction
        through, cut = _split(arr, fraction)
        for count, bar in through:
            lap = self._lap(bar, False, count)
            (x0, leg0), (x1, leg1) = (
                self._bottom_end(j, d, bar, lap) for j, d in ((s, -1), (s + 1, 1))
            )
            rule = "continuing into the supports" if simplified else "full length"
            self._add(location, "bottom", count, letter, bar, x0, x1, leg0, leg1, lap, rule)
        for count, bar in cut:
            a0, a1 = (
                (r.simple_cut_ratio, r.simple_cut_ratio)
                if simple
                else tuple(
                    r.bottom_cut_end_ratio
                    if self._kind(j) == "end"
                    else r.bottom_cut_interior_ratio
                    for j in (s, s + 1)
                )
            )
            x0, x1 = self.xs[s] + a0 * length, self.xs[s + 1] - a1 * length
            rule = f"stops {a0:g}l / {a1:g}l from the support centre-lines"
            self._add(location, "bottom", count, letter, bar, x0, x1, 0.0, 0.0, 0.0, rule)

    def _bottom_end(self, j: int, direction: int, bar: float, lap: float) -> tuple[float, float]:
        if self._kind(j) == "interior":
            return self.xs[j] + direction * lap / 2, 0.0
        return self._end(j, direction, bar)

    def _through(self, s: int, simplified: bool) -> None:
        if self._cantilever(s):
            return
        tops = [j for j in (s, s + 1) if f"support{support_label(j)}" in self.labels]
        beside_cantilever = any(
            self._cantilever(t) for j in (s, s + 1) for t in (j - 1, j) if 0 <= t < len(self.xs) - 1
        )
        if tops and (not simplified or beside_cantilever):
            return  # the support bars run the full span
        location = f"span{s + 1}"
        if tops and self.rules.top_through_fraction > 0:
            arrs = [self._label(f"support{support_label(j)}") for j in tops]
            letter, heavy = max(arrs, key=lambda la: la[1].area_mm2)
            bar = heavy.diameter_mm
            count = max(
                MIN_CONTINUING_BARS,
                math.ceil(self.rules.top_through_fraction * _count(heavy) - _EPS),
            )
            role: Role = "through"
        elif tops:
            return
        else:
            letter = re.sub(r"^\d+", "", self.labels.get(location, "Y"))[:1] or "Y"
            bar, count, role = self.min_bar, HANGER_COUNT, "hanger"
        lap = self._lap(bar, True, count)
        ends = []
        for j, d in ((s, -1), (s + 1, 1)):
            if j in tops:
                long_end = self.through_ends[j][1 if d == -1 else 0]
                ends.append((long_end + d * lap, 0.0))
            elif self._kind(j) == "end":
                ends.append(self._end(j, d, bar))
            else:
                ends.append((self.xs[j] + d * lap / 2, 0.0))
        (x0, leg0), (x1, leg1) = ends
        what = "through-span top bars" if role == "through" else "hangers"
        rule = f"{what}, lapped onto the support bars"
        self._add(location, role, count, letter, bar, x0, x1, leg0, leg1, lap, rule)

    def _links(self, s: int) -> None:
        beam = self._beam_at((self.xs[s] + self.xs[s + 1]) / 2)
        a, b = beam.b_mm - 2 * self.cover, beam.h_mm - 2 * self.cover
        f0, f1 = self.xs[s] + self.widths[s] / 2, self.xs[s + 1] - self.widths[s + 1] / 2
        zones: list[tuple[str, float, float, bool]] = []  # end, from, to, from the low end
        if self.free[s + 1]:
            zones.append(("left", f0, self.xs[s + 1] - self.cover, True))
        elif self.free[s]:
            zones.append(("right", self.xs[s] + self.cover, f1, False))
        else:
            mid = (f0 + f1) / 2
            zones += [("left", f0, mid, True), ("right", mid, f1, False)]
        for end, z0, z1, low in zones:
            location = f"span{s + 1}-{end}"
            text = self.labels.get(location, "")
            m = _LINKS.search(text)
            if m is None:
                raise DesignInputError(
                    f"{self.line.id} {location} has no links: fix the design first"
                )
            bar, legs, spacing = float(m.group(1)), int(m.group(2)), float(m.group(3))
            first = LINK_FIRST_FROM_FACE_mm
            if low:
                n = math.floor((z1 - z0 - first) / spacing + _EPS) + 1
            else:
                n = math.ceil((z1 - z0 - first) / spacing - _EPS)
            if n <= 0:
                continue
            closed = math.ceil(legs / 2)
            widths = [a] + [a / 2] * (closed - 1)
            for k, width in enumerate(widths):
                link = shape("51", bar, ("A", "B"), A=width, B=b)
                rule = f"φ{bar:g} @ {spacing:g}, first {first:g} mm from the face" + (
                    " (inner link)" if k else ""
                )
                letter = self.project.settings.link_prefix()
                self._record(f"{location} links", "link", n, letter, link, z0, z1, rule)

    # --- output -------------------------------------------------------------------------

    def _add(
        self,
        location: str,
        role: Role,
        count: int,
        letter: str,
        bar: float,
        x0: float,
        x1: float,
        leg0: float,
        leg1: float,
        lap: float,
        rule: str,
    ) -> None:
        for p0, p1, l0, l1 in stock_pieces(x0, x1, leg0, leg1, lap):
            extent = p1 - p0
            # down only cover to cover; a free end takes the rounding (founder)
            fit = all(any(abs(x - c) < _EPS for c in self.cover_ends) for x in (p0, p1))
            if l0 and l1:
                bent = shape("21", bar, ("B",) if fit else (), A=l0, B=extent, C=l1)
            elif l0 or l1:
                bent = shape("11", bar, ("A",) if fit else (), A=extent, B=l0 or l1)
            else:
                bent = shape("00", bar, ("A",) if fit else (), A=extent)
            self._record(location, role, count, letter, bent, p0, p1, rule)

    def _record(
        self,
        location: str,
        role: Role,
        count: int,
        letter: str,
        bent: BarShape,
        x0: float,
        x1: float,
        rule: str,
    ) -> None:
        k = len(self.runs) + 1
        beam = self._beam_at((x0 + x1) / 2)
        self.runs.append(BarRun(beam.id, location, role, count, letter, bent, x0, x1, rule))
        self.steps.append(
            trace.step(
                id=f"beam.{self.line.id}.bbs.run{k}",
                group=GROUP,
                title=f"{location}: {count}{letter}{bent.bar_mm:g} {role}, shape {bent.code}",
                clause=self.rules.clause,
                formula=rule,
                template="",
                values={},
                value=bent.length_mm,
                unit="mm",
            )
        )


def _groups(arr: BarArrangement) -> list[tuple[int, float]]:
    out = [(arr.count, arr.diameter_mm)]
    if arr.extra_count:
        out.append((arr.extra_count, arr.extra_mm))
    if arr.layer2 is not None:
        out += _groups(arr.layer2)
    return out


def _count(arr: BarArrangement) -> int:
    return sum(n for n, _ in _groups(arr))


def _split(
    arr: BarArrangement, fraction: float
) -> tuple[list[tuple[int, float]], list[tuple[int, float]]]:
    """Continuing bars (the corner bars first, at least 2) and the bars cut off."""
    total = _count(arr)
    left = min(total, max(MIN_CONTINUING_BARS, math.ceil(fraction * total - _EPS)))
    keep: list[tuple[int, float]] = []
    cut: list[tuple[int, float]] = []
    for n, bar in _groups(arr):
        take = min(n, left)
        left -= take
        if take:
            keep.append((take, bar))
        if n - take:
            cut.append((n - take, bar))
    return keep, cut


def stock_pieces(
    x0: float, x1: float, leg0: float, leg1: float, lap: float
) -> Sequence[tuple[float, float, float, float]]:
    """Cut a run longer than the stock length into equal pieces lapped by `lap`."""
    extent = x1 - x0
    if extent + leg0 + leg1 <= STOCK_LENGTH_mm + _EPS:
        return [(x0, x1, leg0, leg1)]
    for k in range(2, 100):
        piece = (extent + (k - 1) * lap) / k
        if piece + max(leg0, leg1) <= STOCK_LENGTH_mm + _EPS:
            starts = [x0 + i * (piece - lap) for i in range(k)]
            return [
                (a, a + piece, leg0 if i == 0 else 0.0, leg1 if i == k - 1 else 0.0)
                for i, a in enumerate(starts)
            ]
    raise DesignInputError(f"a bar run of {extent:.0f} mm cannot be cut into stock lengths")


@dataclass(frozen=True)
class EndAnchorage:
    ok: bool
    value: float  # anchorage beyond the centre-line, or the bend start when before it
    limit: float
    text: str


def end_anchorage(rules: CurtailmentRules, bar_mm: float, room_mm: float) -> EndAnchorage:
    """A bar ending `room_mm` past a simple support's centre-line with a 90° bend there
    (cl. 3.12.9.4 a), cl. 3.12.8.23 b): the bend starts r + φ inside the bar's end; its
    effective anchorage is min(4r, 12φ) (founder); 12φ beyond the centre-line in all."""
    r = bend_data(bar_mm).radius_mm
    need = rules.end_anchorage_ratio * bar_mm
    start = room_mm - bar_mm - r
    if start < -_EPS:
        text = f"bend starts {-start:g} mm before the centre-line"
        return EndAnchorage(False, start, 0.0, text)
    total = start + min(4 * r, need)
    ok = total >= need - _EPS
    sign = ">=" if ok else "<"
    text = f"{start:g} + min(4 × {r:g}, {need:g}) = {total:g} {sign} 12φ = {need:g}"
    return EndAnchorage(ok, total, need, text)
