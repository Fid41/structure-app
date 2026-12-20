"""Bar runs of building columns for the bar bending schedule (spec 25 step 2c).

Every designed column is turned into lifts, one per storey, from its stored design (bars and
links per storey). Levels are absolute (mm); a lift runs from its base (the floor below, or for
the lowest lift on a footing the footing's top at the founding level, with the stub below
ground) to the top of its storey's floor. Decisions (founder, spec 25 step 2c; VERIFY):
- starters from the footing: L-bars (shape 11) with the foot ON TOP of the bottom mat, at
  foundation cover + both bottom-mat bars, rising through the footing and the kicker and lapped
  into the lowest lift; foot max(P, 12φ); embedment (straight + min(4r, 12φ)) ≥ the tension
  anchorage, else a warning;
- each lift's bars start on the kicker and run up through the floor above by the kicker and a
  tension lap (cl. 3.12.8.13 factors from the actual cover, column cover + link, and the clear
  distance between the lap pairs); all bars lapped at one section, straight side by side; a
  clear gap between lap pairs below the aggregate size + 5 (cl. 3.12.11.1) is a warning
  ("cranked bars needed");
- a lift with fewer bars than the one above takes the upper count (the extra bars of the upper
  size); bars with no bar to lap onto above (more bars than the lift above) stop at the slab top
  less cover, straight where the length above the beam soffit gives the compression anchorage,
  else bent into the slab (shape 11);
- the top lift: up to the roof beam's top less cover and bent 90° into the beam, leg max(P,
  tension anchorage - the length above the soffit - min(4r, 12φ) + 4φ);
- a column with no column of its own section below and no footing (on a beam, or stacked on a
  column of another section) gets dowels anchored a tension anchorage below the floor, and a
  warning; the column below then stops as at the top of a lift with fewer bars above;
- links per lift: closed links (shape 51) from 50 mm above the base to the top of the floor at
  the design spacing (EC2: the near spacing over the lap and below the beams); extra legs by
  inner closed links half as wide.
"""

import math
import re
from dataclasses import dataclass
from typing import Literal

from engine.calc_trace import CalcStep, trace
from engine.codes.base import BondInput, DesignCode
from engine.design.beam_designer import code_inputs
from engine.design.column_section import BARS_PER_FACE
from engine.design.errors import DesignInputError
from engine.detailing.bs8666 import bend_data
from engine.detailing.shapes import BarShape, shape
from engine.detailing.starters import footing_seat, mat_depth_mm, starter_anchorage, starter_fit
from engine.model.elements import Beam, Column, Foundation
from engine.model.project import Project

FIRST_LINK_ABOVE_BASE_mm = 50.0  # founder
GROUP = "bbs"
_BARS = re.compile(r"(\d+)([A-Z])(\d+(?:\.\d+)?)")
_LINKS = re.compile(r"φ(\d+(?:\.\d+)?) @ (\d+(?:\.\d+)?)(?: \(@ (\d+(?:\.\d+)?) near)?")
_LEGS = re.compile(r"(\d+) × (\d+) legs")
_SPACED = re.compile(r"[A-Z](\d+(?:\.\d+)?) @")
_EPS = 1e-6

Role = Literal["starter", "dowel", "main", "link"]


@dataclass(frozen=True)
class ColumnBarRun:
    """`count` bars of one shape from `z_start_mm` to `z_end_mm` (absolute levels)."""

    column_id: str
    storey_id: str  # the lift
    role: Role
    count: int
    letter: str
    shape: BarShape
    z_start_mm: float
    z_end_mm: float
    rule: str


@dataclass(frozen=True)
class ColumnRuns:
    column_id: str
    runs: tuple[ColumnBarRun, ...]
    steps: tuple[CalcStep, ...]
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Lift:
    storey_id: str
    base_mm: float
    top_mm: float
    count: int
    letter: str
    bar_mm: float
    links: str
    beam_h_mm: float  # deepest beam framing in at the top


def storey_column_runs(project: Project, code: DesignCode) -> tuple[ColumnRuns, ...]:
    columns = sorted(
        (e for e in project.elements if isinstance(e, Column)), key=lambda c: _natural(c.id)
    )
    return tuple(_Column(project, code, c).build() for c in columns)


def column_runs(project: Project, code: DesignCode, column: Column) -> ColumnRuns:
    """One column's bar runs (all its lifts)."""
    return _Column(project, code, column).build()


class ColumnRunCache:
    """Each column's runs worked out once for one project and code (the starter search is
    the slow part): shared by the bar marks and the column and footing drawings (spec 26).
    A column without a design raises its `DesignInputError` every time it is asked for."""

    def __init__(self, project: Project, code: DesignCode) -> None:
        self.project, self.code = project, code
        self._found: dict[str, ColumnRuns | DesignInputError] = {}

    def runs(self, column: Column) -> ColumnRuns:
        if column.id not in self._found:
            try:
                self._found[column.id] = column_runs(self.project, self.code, column)
            except DesignInputError as error:
                self._found[column.id] = error
        found = self._found[column.id]
        if isinstance(found, DesignInputError):
            raise found
        return found


class _Column:
    def __init__(self, project: Project, code: DesignCode, column: Column) -> None:
        self.project, self.code, self.column = project, code, column
        s = project.settings
        self.cover, self.kicker = s.covers.column_mm, s.column_detailing.kicker_mm
        self.link_mm = s.column_detailing.link_mm
        self.aggregate = s.column_detailing.aggregate_mm
        self.strengths = code_inputs(project, code).strengths_MPa
        self.order = [st.id for st in project.storeys]
        self.storeys = {st.id: st for st in project.storeys}
        self.results = {r.element_id: r.data.get("design") for r in project.results}
        self.runs: list[ColumnBarRun] = []
        self.steps: list[CalcStep] = []
        self.warnings: list[str] = []

    # --- inputs -------------------------------------------------------------------------

    def _span(self, c: Column) -> list[str]:
        a, b = sorted((self.order.index(c.storey_from), self.order.index(c.storey_to)))
        return self.order[a : b + 1]

    def _beam_h(self, storey_id: str) -> float:
        hs = [
            e.h_mm
            for e in self.project.elements
            if isinstance(e, Beam)
            and e.storey_id == storey_id
            and self.column.node in (e.start_node, e.end_node)
        ]
        return max(hs, default=0.0)

    def _lifts(self) -> list[_Lift]:
        design = self.results.get(self.column.id)
        rows = design.get("storeys") if isinstance(design, dict) else None
        if not isinstance(rows, list):
            raise DesignInputError(f"{self.column.id} has no stored design: run Design first")
        by_storey = {str(r["storey_id"]): r for r in rows if isinstance(r, dict)}
        lifts = []
        for sid in self._span(self.column):
            row, st = by_storey.get(sid), self.storeys[sid]
            m = _BARS.fullmatch(str(row.get("bars"))) if row else None
            if row is None or m is None:
                raise DesignInputError(f"{self.column.id} at {sid} has no bars: fix the design")
            base = st.level_mm
            lifts.append(
                _Lift(
                    sid, base, base + st.height_mm, int(m.group(1)), m.group(2),
                    float(m.group(3)), str(row.get("links")), self._beam_h(sid),
                )
            )  # fmt: skip
        return lifts

    def _neighbour(self, offset: int) -> Column | None:
        """The column at this node in the storey below (-1) or above (+1)."""
        span = self._span(self.column)
        want = self.order.index(span[0 if offset < 0 else -1]) + offset
        for e in self.project.elements:
            if isinstance(e, Column) and e.id != self.column.id and e.node == self.column.node:
                other = [self.order.index(s) for s in self._span(e)]
                if want in other and (other[-1] == want if offset < 0 else other[0] == want):
                    return e
        return None

    def _same(self, other: Column | None) -> bool:
        c = self.column
        return other is not None and (other.b_mm, other.h_mm, other.angle_deg) == (
            c.b_mm, c.h_mm, c.angle_deg
        )  # fmt: skip

    def _bond(self, bar_mm: float, count: int) -> tuple[float, float, float, float]:
        """Tension lap, tension and compression anchorage, and the clear distance between the
        lap pairs of `count` bars (narrowest face)."""
        fc, fy = self.strengths
        cover = self.cover + self.link_mm
        clear = self._lap_clear(bar_mm, count)
        bond = BondInput(
            self.column.id, "bbs", bar_mm, fc, fy, "column", close_laps=True,
            cover_mm=cover, lap_clear_mm=clear,
        )  # fmt: skip
        b = self.code.bond_lengths(bond)
        return b.tension_lap_mm, b.tension_anchorage_mm, b.compression_anchorage_mm, clear

    def _lap_clear(self, bar_mm: float, count: int) -> float:
        along_b, along_h = BARS_PER_FACE.get(count, (2, 2))
        inner = 2 * (self.cover + self.link_mm)
        gaps = [
            (side - inner - k * 2 * bar_mm) / (k - 1)
            for side, k in ((self.column.b_mm, along_b), (self.column.h_mm, along_h))
        ]
        return min(gaps)

    # --- building -----------------------------------------------------------------------

    def build(self) -> ColumnRuns:
        lifts = self._lifts()
        above = self._neighbour(+1)
        upper = None
        if above is not None and self._same(above):
            upper = _Column(self.project, self.code, above)._lifts()[0]
        nexts = [*lifts[1:], upper]
        self._bottom(lifts, _groups(lifts[0], nexts[0]))
        for k, lift in enumerate(lifts):
            nxt = nexts[k]
            self._lift(lift, nxt, top=k + 1 == len(lifts) and above is None)
            self._links(lift)
        return ColumnRuns(self.column.id, tuple(self.runs), tuple(self.steps), tuple(self.warnings))

    def _bottom(self, lifts: list[_Lift], groups: list[tuple[int, float, str]]) -> None:
        """Starters from the footing, dowels where nothing of this section continues below,
        or nothing (the column below laps into the lowest lift); as many as the lowest lift's
        detailed bars."""
        first = lifts[0]
        below = self._neighbour(-1)
        if self._same(below):
            return
        total = sum(n for n, _, _ in groups)
        footing = next(
            (
                f
                for f in self.project.elements
                if isinstance(f, Foundation) and self.column.id in f.supports
            ),
            None,
        )
        if below is None and footing is not None and self._starters(lifts, footing, groups):
            return
        why = "column below of another section" if below else "no footing under the column"
        for n, d, letter in groups:
            lap, anchorage, _, _ = self._bond(d, total)
            self.warnings.append(f"{self.column.id}: {why}: dowels anchored {anchorage:.0f} below")
            z0, z1 = first.base_mm - anchorage, first.base_mm + self.kicker + lap
            rule = (
                f"dowels: {anchorage:.0f} below the floor, kicker {self.kicker:g} + lap {lap:.0f}"
            )
            self._add(first, "dowel", n, letter, d, z0, z1, 0, rule)

    def _starters(
        self, lifts: list[_Lift], footing: Foundation, groups: list[tuple[int, float, str]]
    ) -> bool:
        design = self.results.get(footing.id)
        soil = next((s for s in self.project.soils if s.id == footing.soil_ref), None)
        if not isinstance(design, dict):
            return False
        h, mats = footing_seat(design, footing.supports.index(self.column.id))
        if soil is None or soil.founding_depth_mm is None or h is None:
            return False
        mat = mat_depth_mm(mats)
        underside = self.project.settings.base_level_mm - soil.founding_depth_mm
        top = underside + h
        first = lifts[0]
        lifts[0] = _Lift(
            first.storey_id, top, first.top_mm, first.count, first.letter, first.bar_mm,
            first.links, first.beam_h_mm,
        )  # fmt: skip
        cover = self.project.settings.covers.foundation_mm
        foot_level = underside + cover + mat  # on top of the bottom mat
        total = sum(n for n, _, _ in groups)
        col = self.results.get(self.column.id)
        base = col.get("base") if isinstance(col, dict) else None
        for n, d, letter in groups:
            need = starter_anchorage(
                self.project, self.code, self.column, base if isinstance(base, dict) else {},
                (total, d, letter),
            )  # fmt: skip
            fit = starter_fit(need, h, cover, mats)
            p = bend_data(d).end_projection_mm
            lap = self._bond(d, total)[0]
            what = f"starters φ{d:g} in {footing.id} ({need.text})"
            self._check(what, fit.embedment_mm, need.anchorage_mm, "embedment")
            foot = max(p, 12 * d)
            z1 = top + self.kicker + lap
            bent = shape("11", d, (), A=z1 - foot_level, B=foot)
            rule = (
                f"foot {foot:g} on the bottom mat ({cover:g} + mat {mat:g}), through {h:g} "
                f"+ kicker {self.kicker:g} + lap {lap:.0f}"
            )
            self._record(lifts[0], "starter", n, letter, bent, foot_level, z1, rule)
        return True

    def _lift(self, lift: _Lift, nxt: _Lift | None, top: bool) -> None:
        z0 = lift.base_mm + self.kicker
        groups = _groups(lift, nxt)
        through = min(sum(n for n, _, _ in groups), nxt.count) if nxt else 0
        for n, d, letter in groups:
            lapped, through = min(n, through), through - min(n, through)
            if lapped and nxt is not None:
                lap, _, _, clear = self._bond(min(d, nxt.bar_mm), nxt.count)
                self._check(f"lap gap at {lift.storey_id} top", clear, self.aggregate + 5, "gap")
                z1 = lift.top_mm + self.kicker + lap
                rule = f"on the kicker, through the floor by kicker {self.kicker:g} + lap {lap:.0f}"
                self._add(lift, "main", lapped, letter, d, z0, z1, 0, rule)
            if n - lapped:
                self._stop(lift, n - lapped, letter, d, z0, top)

    def _stop(self, lift: _Lift, n: int, letter: str, bar_mm: float, z0: float, top: bool) -> None:
        """Bars ending in the floor: into the roof beam (bent, tension anchorage), or straight
        up from the beam soffit by the full compression anchorage, into the column above when
        the floor is too thin (bends do not count in compression, founder)."""
        s = self.project.settings.covers
        cover = s.beam_mm if top else s.slab_mm
        z1 = lift.top_mm - cover
        above = lift.beam_h_mm - cover
        _, tension, compression, _ = self._bond(bar_mm, n)
        need = tension if top else compression
        r = bend_data(bar_mm).radius_mm
        if not top:
            soffit = lift.top_mm - lift.beam_h_mm
            z1 = max(z1, soffit + compression)
            rule = f"straight, {compression:.0f} above the beam soffit (compression anchorage)"
            self._add(lift, "main", n, letter, bar_mm, z0, z1, 0, rule)
            return
        leg = max(
            bend_data(bar_mm).end_projection_mm, need - above - min(4 * r, 12 * bar_mm) + 4 * bar_mm
        )
        rule = (
            f"bent into the roof beam: {above:g} above the soffit, "
            f"leg {leg:.0f} ({need:.0f} needed)"
        )
        self._add(lift, "main", n, letter, bar_mm, z0, z1, leg, rule)

    def _links(self, lift: _Lift) -> None:
        m, legs = _LINKS.search(lift.links), _LEGS.search(lift.links)
        if m is None or legs is None:
            raise DesignInputError(f"{self.column.id} at {lift.storey_id} has no links")
        d, s = float(m.group(1)), float(m.group(2))
        near = float(m.group(3)) if m.group(3) else None
        z0, z1 = lift.base_mm + FIRST_LINK_ABOVE_BASE_mm, lift.top_mm
        zones = [(z0, z1, s)]
        if near is not None:  # EC2: near spacing over the lap and below the beams
            lap = self._bond(lift.bar_mm, lift.count)[0]
            low = min(lift.base_mm + self.kicker + lap, z1)
            high = max(lift.top_mm - lift.beam_h_mm - max(self.column.b_mm, self.column.h_mm), low)
            zones = [(z0, low, near), (low, high, s), (high, z1, near)]
        count = 0
        for k, (a, b, pitch) in enumerate(zones):
            if b - a > _EPS:
                count += math.floor((b - a) / pitch + _EPS) + (1 if k == 0 else 0)
        a_mm, b_mm = self.column.b_mm - 2 * self.cover, self.column.h_mm - 2 * self.cover
        sizes = [(a_mm, b_mm)]
        sizes += [(a_mm / 2, b_mm)] * (math.ceil(int(legs.group(1)) / 2) - 1)
        sizes += [(a_mm, b_mm / 2)] * (math.ceil(int(legs.group(2)) / 2) - 1)
        letter = self.project.settings.link_prefix()
        for k, (a, b) in enumerate(sizes):
            link = shape("51", d, ("A", "B"), A=a, B=b)
            rule = f"φ{d:g} from {FIRST_LINK_ABOVE_BASE_mm:g} above the base" + (
                " (inner link)" if k else ""
            )
            self._record(lift, "link", count, letter, link, z0, z1, rule)

    # --- output -------------------------------------------------------------------------

    def _check(self, what: str, value: float, limit: float, kind: str) -> None:
        ok = value >= limit - _EPS
        title = f"{self.column.id}: {what}: {value:.0f} {'≥' if ok else '<'} {limit:.0f}"
        if any(s.title == title for s in self.steps):
            return
        self.steps.append(
            trace.step(
                id=f"column.{self.column.id}.bbs.{kind}.{len(self.steps) + 1}",
                group=GROUP,
                title=title,
                clause="BS 8110-1 cl. 3.12.8, 3.12.11.1 (founder, spec 25 step 2c)",
                formula="",
                template="",
                values={},
                value=value,
                unit="mm",
                limit=limit,
                comparator=">=",
            )
        )
        if not ok:
            extra = ": cranked bars needed" if kind == "gap" else ""
            self.warnings.append(f"{self.column.id}: {what} {value:.0f} < {limit:.0f}{extra}")

    def _add(
        self, lift: _Lift, role: Role, n: int, letter: str, bar_mm: float, z0: float, z1: float,
        leg: float, rule: str,
    ) -> None:  # fmt: skip
        # a bar bent at its top has its cover end there and its free end at the kicker: both
        # round up at the free end (founder, 2a); straight bars have two minimum ends
        bent = (
            shape("11", bar_mm, (), A=z1 - z0, B=leg) if leg else shape("00", bar_mm, (), A=z1 - z0)
        )
        self._record(lift, role, n, letter, bent, z0, z1, rule)

    def _record(
        self, lift: _Lift, role: Role, n: int, letter: str, bent: BarShape, z0: float,
        z1: float, rule: str,
    ) -> None:  # fmt: skip
        self.runs.append(
            ColumnBarRun(self.column.id, lift.storey_id, role, n, letter, bent, z0, z1, rule)
        )
        self.steps.append(
            trace.step(
                id=f"column.{self.column.id}.bbs.run{len(self.runs)}",
                group=GROUP,
                title=f"{lift.storey_id}: {n}{letter}{bent.bar_mm:g} {role}, shape {bent.code}",
                clause="Column bar runs (founder, spec 25 step 2c)",
                formula=rule,
                template="",
                values={},
                value=bent.length_mm,
                unit="mm",
            )
        )


def _groups(lift: _Lift, nxt: _Lift | None) -> list[tuple[int, float, str]]:
    """A lift's detailed bars: its own, plus the extra bars of the lift above where it has
    more (of the upper size), so every upper bar laps onto one (founder)."""
    groups = [(lift.count, lift.bar_mm, lift.letter)]
    if nxt and nxt.count > lift.count:
        groups.append((nxt.count - lift.count, nxt.bar_mm, nxt.letter))
    return groups


def _natural(member_id: str) -> tuple[str, int]:
    m = re.fullmatch(r"(\D*)(\d*).*", member_id)
    assert m is not None
    return m.group(1), int(m.group(2) or -1)
