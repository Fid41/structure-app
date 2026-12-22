"""Bar runs of building slabs for the bar bending schedule (spec 25 step 1d).

Every designed slab is turned into runs of bars from its stored design (sections, and the
nominal top, distribution and torsion steel with their extents). A run's x is measured along
its bars from the centre-line of the support it is set out from, positive into the slab.
Decisions (founder, spec 25 step 1d; VERIFY):
- counts per run: (clear width - 2 × 50 mm) / s + 1, rounded up; the clear width runs between
  the faces of the supports at the ends of the bars' row;
- bottom bars run the full bay (two-way: both ways) with 12φ past each support centre-line;
  at a discontinuous edge they stop at the outer face less the cover and are bent up when that
  is short of 12φ (a 90° leg of max(P, the shortfall));
- two-way top bars at a continuous edge: 100 % to max(0.15l, 45φ) and 50 % to 0.3l from the
  face on both sides, l the span perpendicular to the edge (the longer of the two panels');
- one-way strips: Figure 3.25 (`DesignCode.simplified_curtailment("slab")`) where the spans of
  the strip are approximately equal, else every bar over the full spans;
- nominal top bars from the outer face less the cover to their extent from the face;
- corner torsion steel: four layers (top and bottom, both ways) over the extent from the faces;
- cantilever slabs: Figure 3.25 c) top bars, back into the back slab by the larger of its top
  steel length and the tension anchorage beyond the face; a nominal top bar where a
  cantilever's top bars already lie is not scheduled;
- top bars are taken as in poor bond; runs over 12 m are cut into lapped stock lengths.
"""

import math
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal

from pydantic import JsonValue

from engine.calc_trace import CalcStep, trace
from engine.codes.base import BondInput, DesignCode
from engine.design.beam_designer import code_inputs
from engine.design.errors import DesignInputError
from engine.design.slab_edges import SlabEdge, storey_slab_edges
from engine.detailing.bars import bar_area_mm2
from engine.detailing.beam_runs import end_anchorage, stock_pieces
from engine.detailing.bs8666 import bend_data
from engine.detailing.shapes import BarShape, shape
from engine.model.elements import Beam, Slab, Wall
from engine.model.grid_geometry import Point
from engine.model.project import Project

FIRST_BAR_FROM_FACE_mm = 50.0  # founder
GROUP = "bbs"
_LABEL = re.compile(r"([A-Z])(\d+(?:\.\d+)?) @ (\d+(?:\.\d+)?)")
_EPS = 1e-6

Role = Literal["bottom", "top", "distribution", "torsion"]
XY = tuple[float, float]


@dataclass(frozen=True)
class SlabBarRun:
    """`count` bars of one shape over `x_start_mm` … `x_end_mm` along them."""

    slab_id: str
    location: str  # "x_span", "edge_B4", "supportB", "corner_B1_B12", "distribution"
    role: Role
    count: int
    letter: str
    shape: BarShape
    x_start_mm: float
    x_end_mm: float
    rule: str
    # where the bars lie in plan, for drawings (spec 26; None only on runs made elsewhere):
    direction: tuple[float, float] | None = None  # unit vector along the bars
    band: tuple[XY, XY] | None = None  # first and last bar on the set-out line (x = 0)
    spacing_mm: float | None = None
    layer: str = ""  # "B1"/"B2" (outer/inner bottom), "T1"/"T2", "T1+B1" (torsion mats)
    face_mm: float | None = None  # set-out line to the support face (top bar zones)


@dataclass(frozen=True)
class _At:
    """Where a run's bars lie in plan (`SlabBarRun` fields)."""

    direction: tuple[float, float]
    band: tuple["XY", "XY"]
    layer: str
    face_mm: float | None = None


@dataclass(frozen=True)
class SlabRuns:
    slab_id: str
    runs: tuple[SlabBarRun, ...]
    steps: tuple[CalcStep, ...]
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Bars:
    letter: str
    bar_mm: float
    spacing_mm: float

    @property
    def area(self) -> float:
        return bar_area_mm2(self.bar_mm) * 1000.0 / self.spacing_mm


def bar_count(clear_mm: float, spacing_mm: float) -> int:
    """Bars in a row: (clear width - 2 × 50) / s + 1, rounded up (founder)."""
    gaps = (clear_mm - 2 * FIRST_BAR_FROM_FACE_mm) / spacing_mm
    return max(math.ceil(gaps - _EPS), 0) + 1


def storey_slab_runs(project: Project, code: DesignCode, storey_id: str) -> tuple[SlabRuns, ...]:
    storey = _Storey(project, code, storey_id)
    slabs = [e for e in project.elements if isinstance(e, Slab) and e.storey_id == storey_id]
    return tuple(storey.slab(s) for s in sorted(slabs, key=lambda e: e.id))


class _Storey:
    def __init__(self, project: Project, code: DesignCode, storey_id: str) -> None:
        self.project, self.code = project, code
        self.rules = code.simplified_curtailment("slab")
        self.cover = project.settings.covers.slab_mm
        self.strengths = code_inputs(project, code).strengths_MPa
        self.edges = storey_slab_edges(project, storey_id)
        self.elements = {e.id: e for e in project.elements}
        self.designs = {
            r.element_id: d
            for r in project.results
            if isinstance(d := r.data.get("design"), dict) and "extra_steel" in d
        }
        self.runs: list[SlabBarRun] = []
        self.steps: list[CalcStep] = []
        self.warnings: list[str] = []

    # --- inputs -------------------------------------------------------------------------

    def _design(self, slab_id: str) -> Mapping[str, JsonValue]:
        design = self.designs.get(slab_id)
        if design is None:
            raise DesignInputError(f"{slab_id} has no stored design for the schedule: run Design")
        return design

    def _section(self, slab_id: str, location: str) -> _Bars | None:
        sections = self._design(slab_id).get("sections")
        for s in sections if isinstance(sections, list) else []:
            if isinstance(s, dict) and s.get("location") == location:
                return _parse(s.get("bars"))
        return None

    def _first(self, slab_id: str, face: str) -> "_Bars | None":
        """The bars of the slab's first designed section on a face ("sagging", "hogging")."""
        for location in _faced(self._design(slab_id), face):
            if (bars := self._section(slab_id, location)) is not None:
                return bars
        return None

    def _top_bars(self, slab_id: str, location: str) -> _Bars | None:
        """Top bars over an edge: its hogging section, else (a panel on the Table 3.13
        fallback) its nominal top steel there (founder: the continuous-top rule applies)."""
        return self._section(slab_id, location) or self._extra(slab_id, f"{location}_top")[0]

    def _extra(self, slab_id: str, location: str) -> tuple[_Bars | None, float | None]:
        extra = self._design(slab_id).get("extra_steel")
        for x in extra if isinstance(extra, list) else []:
            if isinstance(x, dict) and x.get("location") == location:
                extent = x.get("extent_mm")
                return _parse(x.get("bars")), float(extent) if isinstance(
                    extent, int | float
                ) else None
        return None, None

    def _locations(self, slab_id: str) -> dict[str, str]:
        found = self._design(slab_id).get("edge_locations")
        return {str(k): str(v) for k, v in found.items()} if isinstance(found, dict) else {}

    def _width(self, edge: SlabEdge) -> float:
        widths = [0.0]
        for m in edge.members:
            e = self.elements.get(m)
            widths.append(
                e.b_mm if isinstance(e, Beam) else e.thickness_mm if isinstance(e, Wall) else 0.0
            )
        return max(widths)

    def _bond(self, bar_mm: float, top: bool, spacing_mm: float) -> tuple[float, float]:
        """Tension lap and tension anchorage of a bar; laps from the slab cover and the clear
        distance between adjacent laps (every bar lapped at one place: s - 2φ), cl. 3.12.8.13."""
        fc, fy = self.strengths
        bond = BondInput(
            "slab", "bbs", bar_mm, fc, fy, "slab", poor_bond=top,
            cover_mm=self.cover, lap_clear_mm=spacing_mm - 2 * bar_mm,
        )  # fmt: skip
        b = self.code.bond_lengths(bond)
        return b.tension_lap_mm, b.tension_anchorage_mm

    # --- slabs --------------------------------------------------------------------------

    def slab(self, slab: Slab) -> SlabRuns:
        start = len(self.runs), len(self.steps), len(self.warnings)
        if slab.cantilever is not None:
            self._cantilever(slab)
        elif slab.id in self.edges:
            method = self._design(slab.id).get("method")
            if isinstance(method, str) and method.startswith("two-way"):
                self._two_way(slab)
            else:
                self._one_way(slab, method if isinstance(method, str) else "")
        return SlabRuns(
            slab.id,
            tuple(self.runs[start[0] :]),
            tuple(self.steps[start[1] :]),
            tuple(self.warnings[start[2] :]),
        )

    def _two_way(self, slab: Slab) -> None:
        edges = self.edges[slab.id]
        for direction, short in (("x", False), ("y", True)):
            a = next(k for k, e in enumerate(edges) if e.is_short == short)
            bars = self._section(slab.id, f"{direction}_span")
            if bars:
                self._span_bars(slab, f"{direction}_span", "bottom", bars, edges, a)
        for k, e in enumerate(edges):
            key = "+".join(e.members) or "side"
            if e.condition == "continuous" and e.across:
                self._continuous_top(slab, edges, k, f"edge_{key}")
            else:
                self._nominal_top(slab, edges, k, f"edge_{key}_top", key)
            nxt = edges[(k + 1) % 4]
            corner = f"corner_{key}_{'+'.join(nxt.members) or 'side'}"
            self._torsion(slab, edges, k, corner)

    def _one_way(self, slab: Slab, method: str) -> None:
        edges = self.edges[slab.id]
        a = next(k for k, e in enumerate(edges) if not e.is_short)
        chain = method.rsplit(" ", 1)[-1].split("+") if "+" in method else [slab.id]
        spans = [min(e.length_mm for e in self.edges[s]) for s in chain if s in self.edges]
        equal = min(spans) >= (1 - self.rules.equal_span_tolerance) * max(spans)
        single = self._design(slab.id).get("single_load_case") is True
        tolerance = f"{self.rules.equal_span_tolerance:.0%}"
        for key, title, ok in (
            ("conditions.equal", f"Spans of the strip within {tolerance} of the longest", equal),
            (
                "conditions.load_case",
                "Strip designed for the single load case (all spans loaded)",
                single or len(chain) == 1,
            ),
        ):
            value = "met" if ok else "not met: every bar over the full spans"
            self.steps.append(_info(slab.id, key, title, self.rules.clause, value))
        simplified = equal and (single or len(chain) == 1)
        span = self._first(slab.id, "sagging")
        locations = self._locations(slab.id)
        if span:
            self._span_bars(slab, "span", "bottom", span, edges, a, simplified, len(chain) == 1)
        for k in (a, (a + 2) % 4):
            location = locations.get("+".join(edges[k].members) or "side", "")
            if edges[k].condition == "continuous" and edges[k].across:
                self._continuous_top(slab, edges, k, location, simplified)
            else:
                key = "+".join(edges[k].members) or "side"
                self._nominal_top(slab, edges, k, f"{location}_top", key)
        bars, _ = self._extra(slab.id, "distribution")
        if bars:
            self._span_bars(slab, "distribution", "distribution", bars, edges, (a + 1) % 4)

    # --- bars ---------------------------------------------------------------------------

    def _end(self, slab: Slab, edge: SlabEdge, bar: float) -> tuple[float, float, str]:
        """How far a bottom bar runs past an edge's centre-line, its leg, and the rule."""
        need = self.rules.end_anchorage_ratio * bar
        if edge.condition == "continuous" and edge.across:
            return need, 0.0, f"{need:g} past the centre-line"
        room = self._width(edge) / 2 - self.cover
        if room >= need - _EPS:
            return need, 0.0, f"{need:g} past the centre-line"
        leg = max(bend_data(bar).end_projection_mm, need - room)
        check = end_anchorage(self.rules, bar, room)
        key = "+".join(edge.members) or "side"
        title = f"End anchorage at {key}, φ{bar:g}: {check.text}"
        if not any(s.title == title for s in self.steps):
            self.steps.append(
                trace.step(
                    id=f"slab.{slab.id}.{GROUP}.anchorage.{key}.{bar:g}",
                    group=GROUP,
                    title=title,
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
                self.warnings.append(f"{slab.id}: end anchorage at {key}, φ{bar:g}: {check.text}")
        return room, leg, f"to the face less cover, leg {leg:g}"

    def _span_bars(
        self,
        slab: Slab,
        location: str,
        role: Role,
        bars: _Bars,
        edges: tuple[SlabEdge, ...],
        a: int,
        simplified: bool = False,
        single: bool = False,
    ) -> None:
        """Bars from edge a across to its opposite edge, spaced along edge a."""
        start, end, side = edges[a], edges[(a + 2) % 4], edges[(a + 1) % 4]
        length = side.length_mm
        clear = start.length_mm - (self._width(side) + self._width(edges[(a + 3) % 4])) / 2
        n = bar_count(clear, bars.spacing_mm)
        b0, l0, r0 = self._end(slab, start, bars.bar_mm)
        b1, l1, r1 = self._end(slab, end, bars.bar_mm)
        lap, _ = self._bond(bars.bar_mm, role == "top", bars.spacing_mm)
        rule = f"full bay {length:g}: {r0}; {r1}"
        at = _across(edges, a, self._width, "B" if role != "top" else "T")
        if role != "bottom" or not simplified:
            self._add(slab, location, role, n, bars, -b0, length + b1, l0, l1, lap, rule, at=at)
            return
        fraction = (
            self.rules.simple_continue_fraction if single else self.rules.bottom_continue_fraction
        )
        keep = min(n, math.ceil(fraction * n - _EPS))
        self._add(slab, location, role, keep, bars, -b0, length + b1, l0, l1, lap, rule, at=at)

        def cut(edge: SlabEdge) -> float:
            if single:
                return self.rules.simple_cut_ratio * length
            continuous = edge.condition == "continuous" and bool(edge.across)
            ratio = (
                self.rules.bottom_cut_interior_ratio
                if continuous
                else self.rules.bottom_cut_end_ratio
            )
            return ratio * length

        c0, c1 = cut(start), length - cut(end)
        rule = f"cut {c0:g} and {length - c1:g} from the centre-lines (Figure 3.25)"
        self._add(slab, location, role, n - keep, bars, c0, c1, 0.0, 0.0, lap, rule, at=at)

    def _continuous_top(
        self,
        slab: Slab,
        edges: tuple[SlabEdge, ...],
        k: int,
        location: str,
        simplified: bool = True,
    ) -> None:
        e = edges[k]
        other = max(e.across, key=lambda x: x[1])[0]
        bars = self._top_bars(slab.id, location)
        theirs = self._facing(other, slab.id)
        if theirs is not None:
            if other < slab.id and theirs[0] is not None:
                return  # scheduled with the other slab (it has top bars here too)
            mine = bars
            bars = max(
                (b for b in (mine, theirs[0]) if b), key=lambda found: found.area, default=None
            )
        if bars is None:
            return
        here = edges[(k + 1) % 4].length_mm
        there = theirs[1] if theirs else here
        l_mm, w = max(here, there), self._width(e)
        clear = e.length_mm - (self._width(edges[k - 1]) + self._width(edges[(k + 1) % 4])) / 2
        n = bar_count(clear, bars.spacing_mm)
        lap, _ = self._bond(bars.bar_mm, True, bars.spacing_mm)
        at = _across(edges, k, self._width, "T", face_mm=w / 2)
        if not simplified:
            rule = "over the full spans either side"
            self._add(slab, location, "top", n, bars, -there, here, 0.0, 0.0, lap, rule, at=at)
            return
        full = max(self.rules.top_full_ratio * l_mm, self.rules.min_bar_ratio * bars.bar_mm)
        part = max(self.rules.top_part_ratio * l_mm, full)
        long = min(n, math.ceil(self.rules.top_part_fraction * n - _EPS))
        rule = f"{part:g} from the faces, l = {l_mm:g}"
        x0, x1 = -w / 2 - part, w / 2 + part
        self._add(slab, location, "top", long, bars, x0, x1, 0, 0, lap, rule, at=at)
        rule = f"max(0.15l, 45φ) = {full:g} from the faces, l = {l_mm:g}"
        x0, x1 = -w / 2 - full, w / 2 + full
        self._add(slab, location, "top", n - long, bars, x0, x1, 0, 0, lap, rule, at=at)

    def _facing(self, other: str, slab_id: str) -> tuple[_Bars | None, float] | None:
        """The other slab's top bars over the edge it shares with `slab_id`, and its span
        perpendicular to that edge."""
        edges = self.edges.get(other)
        if not edges or other not in self.designs:
            return None
        facing = [(c, k) for k, e in enumerate(edges) for s, c in e.across if s == slab_id]
        if not facing:
            return None
        k = max(facing)[1]
        key = "+".join(edges[k].members) or "side"
        location = self._locations(other).get(key, f"edge_{key}")
        return self._top_bars(other, location), edges[(k + 1) % 4].length_mm

    def _nominal_top(
        self, slab: Slab, edges: tuple[SlabEdge, ...], k: int, location: str, key: str
    ) -> None:
        bars, extent = self._extra(slab.id, location)
        if bars is None or extent is None or self._section(slab.id, f"edge_{key}_cantilever"):
            return  # none, or the cantilever's top bars lie here
        e, w = edges[k], self._width(edges[k])
        clear = e.length_mm - (self._width(edges[k - 1]) + self._width(edges[(k + 1) % 4])) / 2
        n = bar_count(clear, bars.spacing_mm)
        lap, anchorage = self._bond(bars.bar_mm, True, bars.spacing_mm)
        straight = w - self.cover  # inner face to the outer face less cover
        leg = 0.0
        rule = f"from the outer face less cover to {extent:g} from the face"
        if straight < anchorage - _EPS:  # cl. 3.12.10.3.2: fully anchored (founder)
            leg = max(bend_data(bars.bar_mm).end_projection_mm, anchorage - straight)
            rule += f"; {straight:g} < anchorage {anchorage:.0f}: leg {leg:.0f} down into the beam"
        x0 = -(w / 2 - self.cover)
        at = _across(edges, k, self._width, "T", face_mm=w / 2)
        self._add(slab, location, "top", n, bars, x0, w / 2 + extent, leg, 0, lap, rule, at=at)

    def _torsion(self, slab: Slab, edges: tuple[SlabEdge, ...], k: int, corner: str) -> None:
        bars, extent = self._extra(slab.id, corner)
        if bars is None or extent is None:
            return
        lap, _ = self._bond(bars.bar_mm, True, bars.spacing_mm)
        for j, other, at_end in ((k, (k + 1) % 4, True), ((k + 1) % 4, k, False)):
            e = edges[j]
            w = self._width(e)
            x0 = 0.0 if e.condition == "continuous" and e.across else -(w / 2 - self.cover)
            n = 2 * bar_count(extent, bars.spacing_mm)
            rule = f"top and bottom, {extent:g} from the face of {'+'.join(e.members)}"
            near = self._width(edges[other]) / 2 + FIRST_BAR_FROM_FACE_mm
            far = self._width(edges[other]) / 2 + extent - FIRST_BAR_FROM_FACE_mm
            at = _torsion_at(e, near, far, at_end)
            self._add(slab, corner, "torsion", n, bars, x0, w / 2 + extent, 0, 0, lap, rule, at=at)

    def _cantilever(self, slab: Slab) -> None:
        assert slab.cantilever is not None
        beam = self.elements.get(slab.boundary[0])
        if not isinstance(beam, Beam):
            return
        nodes = {n.id: n for n in self.project.nodes}
        a, b = nodes[beam.start_node], nodes[beam.end_node]
        along = math.hypot(b.x_mm - a.x_mm, b.y_mm - a.y_mm)
        w, projection = beam.b_mm, slab.cantilever.projection_mm
        u = ((b.x_mm - a.x_mm) / along, (b.y_mm - a.y_mm) / along)
        sign = 1.0 if slab.cantilever.side == "left" else -1.0
        out = (-u[1] * sign, u[0] * sign)  # towards the free edge
        first = FIRST_BAR_FROM_FACE_mm
        band = (_at((a.x_mm, a.y_mm), u, first), _at((b.x_mm, b.y_mm), u, -first))
        over = _At(out, band, "T1", w / 2)
        tip = w / 2 + projection - self.cover
        back = next(
            (
                s
                for s, d in self.designs.items()
                if s != slab.id and self._section(s, f"edge_{beam.id}_cantilever")
            ),
            None,
        )
        root = self._first(slab.id, "hogging")
        theirs = self._section(back, f"edge_{beam.id}_cantilever") if back else None
        top = max((x for x in (root, theirs) if x), key=lambda x: x.area, default=None)
        if top:
            lap, anchorage = self._bond(top.bar_mm, True, top.spacing_mm)
            x_back = self._extra(back, f"edge_{beam.id}_uplift")[1] if back else None
            x0 = -max(x_back or 0.0, w / 2 + anchorage)
            n = bar_count(along, top.spacing_mm)
            long = min(n, math.ceil(self.rules.cantilever_tip_fraction * n - _EPS))
            full = max(
                self.rules.cantilever_full_ratio * projection, self.rules.min_bar_ratio * top.bar_mm
            )
            rule = f"to the free edge less cover, back {-x0:g} into {back or 'the support'}"
            self._add(slab, "root", "top", long, top, x0, tip, 0, 0, lap, rule, at=over)
            rule = f"max(l/2, 45φ) = {full:g} from the face (Figure 3.25 c)"
            self._add(
                slab,
                "root",
                "top",
                n - long,
                top,
                x0,
                min(w / 2 + full, tip),
                0,
                0,
                lap,
                rule,
                at=over,
            )
        span = self._first(slab.id, "sagging")
        if span:
            past = self.rules.end_anchorage_ratio * span.bar_mm
            lap, _ = self._bond(span.bar_mm, False, span.spacing_mm)
            n = bar_count(along, span.spacing_mm)
            rule = f"{past:g} past the beam centre-line to the free edge less cover"
            at = _At(out, band, "B1")
            self._add(slab, "span", "bottom", n, span, -past, tip, 0, 0, lap, rule, at=at)
        bars, _ = self._extra(slab.id, "distribution")
        if bars:
            lap, _ = self._bond(bars.bar_mm, False, bars.spacing_mm)
            n = bar_count(projection, bars.spacing_mm)
            rule = "along the beam, the free ends less cover"
            self._add(
                slab,
                "distribution",
                "distribution",
                n,
                bars,
                self.cover,
                along - self.cover,
                0,
                0,
                lap,
                rule,
                True,
                at=_At(
                    u,
                    (
                        _at((a.x_mm, a.y_mm), out, w / 2 + first),
                        _at((a.x_mm, a.y_mm), out, w / 2 + projection - first),
                    ),
                    "T2",
                ),
            )

    # --- output -------------------------------------------------------------------------

    def _add(
        self,
        slab: Slab,
        location: str,
        role: Role,
        count: int,
        bars: _Bars,
        x0: float,
        x1: float,
        leg0: float,
        leg1: float,
        lap: float,
        rule: str,
        fit: bool = False,
        *,
        at: _At,
    ) -> None:
        """`fit`: both ends are set by the cover (also when both have a leg); the length then
        rounds down, else up at the free end (founder)."""
        if count <= 0 or x1 - x0 <= _EPS:
            return
        bar = bars.bar_mm
        for p0, p1, g0, g1 in stock_pieces(x0, x1, leg0, leg1, lap):
            extent = p1 - p0
            ends = (fit or (leg0 > 0 and leg1 > 0)) and p0 == x0 and p1 == x1
            if g0 and g1:
                bent = shape("21", bar, ("B",) if ends else (), A=g0, B=extent, C=g1)
            elif g0 or g1:
                bent = shape("11", bar, ("A",) if ends else (), A=extent, B=g0 or g1)
            else:
                bent = shape("00", bar, ("A",) if ends else (), A=extent)
            self.runs.append(
                SlabBarRun(
                    slab.id,
                    location,
                    role,
                    count,
                    bars.letter,
                    bent,
                    p0,
                    p1,
                    rule,
                    at.direction,
                    at.band,
                    bars.spacing_mm,
                    at.layer,
                    at.face_mm,
                )
            )
            self.steps.append(
                trace.step(
                    id=f"slab.{slab.id}.bbs.run{len(self.runs)}",
                    group=GROUP,
                    title=f"{location}: {count}{bars.letter}{bar:g} {role}, shape {bent.code}",
                    clause=self.rules.clause,
                    formula=rule,
                    template="",
                    values={},
                    value=bent.length_mm,
                    unit="mm",
                )
            )


def _parse(label: JsonValue) -> _Bars | None:
    m = _LABEL.fullmatch(label) if isinstance(label, str) else None
    return _Bars(m.group(1), float(m.group(2)), float(m.group(3))) if m else None


def _faced(design: Mapping[str, JsonValue], face: str) -> list[str]:
    sections = design.get("sections")
    return [
        str(s["location"])
        for s in (sections if isinstance(sections, list) else [])
        if isinstance(s, dict) and s.get("face") == face and s.get("kind") == "section"
    ]


def _info(slab_id: str, key: str, title: str, clause: str, value: str) -> CalcStep:
    return trace.step(
        id=f"slab.{slab_id}.{GROUP}.{key}",
        group=GROUP,
        title=title,
        clause=clause,
        formula=title,
        template="",
        values={},
        value=value,
        unit="-",
    )


def _at(p: Point | XY, u: XY, distance_mm: float) -> XY:
    x, y = (p.x_mm, p.y_mm) if isinstance(p, Point) else p
    return x + u[0] * distance_mm, y + u[1] * distance_mm


def _across(
    edges: tuple[SlabEdge, ...],
    k: int,
    width_mm: Callable[[SlabEdge], float],
    face: str,
    face_mm: float | None = None,
) -> _At:
    """Bars set out from edge k into the slab (its inward normal: edges run anticlockwise),
    spaced along it between the faces of the edges either side, the first and last bar
    `FIRST_BAR_FROM_FACE_mm` in; layer 1 where they cross a long edge (the short span)."""
    e = edges[k]
    u = _unit(e)
    lo = width_mm(edges[k - 1]) / 2 + FIRST_BAR_FROM_FACE_mm
    hi = width_mm(edges[(k + 1) % 4]) / 2 + FIRST_BAR_FROM_FACE_mm
    band = (_at(e.start, u, lo), _at(e.end, u, -hi))
    return _At((-u[1], u[0]), band, f"{face}{2 if e.is_short else 1}", face_mm)


def _torsion_at(e: SlabEdge, near_mm: float, far_mm: float, at_end: bool) -> _At:
    """Torsion bars set out from edge e, spaced along it near the corner at its end (or its
    start) from `near_mm` to `far_mm` from that corner."""
    u = _unit(e)
    if at_end:
        band = (_at(e.end, u, -far_mm), _at(e.end, u, -near_mm))
    else:
        band = (_at(e.start, u, near_mm), _at(e.start, u, far_mm))
    i = 2 if e.is_short else 1
    return _At((-u[1], u[0]), band, f"T{i}+B{i}")


def _unit(e: SlabEdge) -> XY:
    return ((e.end.x_mm - e.start.x_mm) / e.length_mm, (e.end.y_mm - e.start.y_mm) / e.length_mm)
