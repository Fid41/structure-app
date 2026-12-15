"""Braced column actions per storey (spec 20 step 1b, unit 5.3).

Axial: the takedown section at the bottom of each storey, Nmax (largest ULS combination,
the Qk each uses as in the column loads table) and Nmin (beneficial dead × Gk).

Moments: at every floor joint, each beam line through the column gives an unbalanced
fixed-end moment ΔM under the code's beam arrangements for the spans either side (the worst
one); the column takes ΔM K / (K above + K below + ½ Kb1 + ½ Kb2) (founder: every beam at
half stiffness, remote ends fixed; a cantilever adds its root moment and no stiffness) and
half of it carries over to the far end of the column. Moments are plan moment vectors,
resolved into the column's own axes (angle_deg) and added by absolute values across lines.
End moments carry a sign: the same sign at both ends is double curvature.
"""

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Literal

from engine.analysis.beam_line_analysis import LineAnalysis
from engine.analysis.beam_model import DistributedLoad, Load, PointLoad, SupportType
from engine.analysis.column_loads import QK, uls_combinations
from engine.analysis.takedown import Takedown
from engine.calc_trace import CalcStep
from engine.calc_trace.trace import step
from engine.codes.base import DesignCode, MinimumEccentricity
from engine.design.column_section import ColumnAxis
from engine.loads.combinations import project_combinations
from engine.model.elements import Beam, Column, Foundation, Slab, Wall
from engine.model.project import Project
from engine.units import n_to_kn, nmm_to_knm

GROUP = "actions"
AXES: tuple[ColumnAxis, ColumnAxis] = ("x", "y")
CARRY_OVER = 0.5  # far end fixed: half the near-end moment (founder 2026-12-09)
BEAM_STIFFNESS_FACTOR = 0.5  # every beam at half stiffness (founder, cl. 3.2.1.2.3 VERIFY)
IN_PLANE_COS = math.cos(math.radians(45.0))  # a beam counts in the plane it is nearer
GAUSS = ((-math.sqrt(0.6), 5 / 9), (0.0, 8 / 9), (math.sqrt(0.6), 5 / 9))  # exact to degree 5

Vector = tuple[float, float]
EndCondition = Literal[1, 2, 3]


@dataclass(frozen=True)
class AxialCase:
    name: str  # "Nmax" | "Nmin"
    combination: str
    N_N: float
    working: str


@dataclass(frozen=True)
class EndRestraint:
    condition: EndCondition
    reason: str
    column_stiffness_mm3: float  # Σ I/l of the columns at the joint in this plane
    beam_stiffness_mm3: float  # Σ I/l of the beams in this plane (full stiffness)


@dataclass(frozen=True)
class AxisActions:
    axis: ColumnAxis
    depth_mm: float
    top_Nmm: float  # signed end moments: same sign = double curvature
    bottom_Nmm: float
    top: EndRestraint
    bottom: EndRestraint
    clear_height_mm: float
    emin: MinimumEccentricity


@dataclass(frozen=True)
class DesignCase:
    name: str  # "Nmax, emin about x"
    N_N: float
    Mx_Nmm: float
    My_Nmm: float


@dataclass(frozen=True)
class ColumnActions:
    column_id: str
    storey_id: str
    height_mm: float
    axial: tuple[AxialCase, ...]
    x: AxisActions
    y: AxisActions
    cases: tuple[DesignCase, ...]
    is_base: bool
    is_transfer: bool
    steps: tuple[CalcStep, ...] = field(repr=False)
    # A base column standing on a pad or combined footing, which is designed for the base
    # moment (spec 22): base end condition 1 (BS 8110 cl. 3.8.1.6.2), EC2 k 0.1. A base
    # column with no foundation is pinned at the base.
    on_pad: bool = True

    def axis(self, axis: ColumnAxis) -> AxisActions:
        return self.x if axis == "x" else self.y


@dataclass(frozen=True)
class _Share:
    """One beam line's share to one column at one joint, as a plan moment vector."""

    line_id: str
    vector: Vector
    working: str
    beams: tuple[Beam, ...]  # beams of the spans at the joint
    direction: Vector
    restraining: tuple[Beam, ...]  # the same beams less cantilevers (no rotational restraint)


def column_actions(
    project: Project,
    code: DesignCode,
    result: Takedown,
    only: str | None = None,
    added_gk_N: Mapping[str, float] | None = None,
) -> tuple[ColumnActions, ...]:
    """Actions for every column at every storey it spans, lowest storey first.

    `only` keeps one column; `added_gk_N` (storey id → N) adds dead load to its sections, for
    re-checking a size suggestion with the column's own added self-weight (spec 20 step 2b)."""
    return tuple(_Builder(project, code, result, added_gk_N or {}).all(only))


class _Builder:
    def __init__(
        self,
        project: Project,
        code: DesignCode,
        result: Takedown,
        added_gk_N: Mapping[str, float],
    ) -> None:
        self.project, self.code, self.result = project, code, result
        self.added_gk_N = added_gk_N
        self.storeys = project.storeys
        self.order = {s.id: i for i, s in enumerate(self.storeys)}
        self.xy = {n.id: (n.x_mm, n.y_mm) for n in project.nodes}
        self.beams = {e.id: e for e in project.elements if isinstance(e, Beam)}
        self.columns = [e for e in project.elements if isinstance(e, Column)]
        self.footed = {s for e in project.elements if isinstance(e, Foundation) for s in e.supports}
        self.combos = uls_combinations(project_combinations(code, project.loads.selected_types))
        clauses = code.analysis_clauses()
        self.moment_clause, self.end_clause = clauses.column_moments, clauses.column_end_restraint
        self.load_clause = clauses.column_loads

    def all(self, only: str | None) -> list[ColumnActions]:
        out = []
        for col in (c for c in self.columns if only is None or c.id == only):
            low, high = sorted((self.order[col.storey_from], self.order[col.storey_to]))
            for i in range(low, high + 1):
                out.append(self._actions(col, i, low))
        return sorted(out, key=lambda a: (self.order[a.storey_id], a.column_id))

    # --- geometry -------------------------------------------------------------------------

    def _column_at(self, node: str, index: int) -> Column | None:
        if not 0 <= index < len(self.storeys):
            return None
        for c in self.columns:
            low, high = sorted((self.order[c.storey_from], self.order[c.storey_to]))
            if c.node == node and low <= index <= high:
                return c
        return None

    @staticmethod
    def _axes(col: Column) -> tuple[Vector, Vector]:
        """Unit vectors of the moment about x (along b) and about y (along h)."""
        t = math.radians(col.angle_deg)
        return (math.cos(t), math.sin(t)), (-math.sin(t), math.cos(t))

    def _stiffness(self, col: Column, index: int, bending: Vector) -> float:
        ex, ey = self._axes(col)
        ix, iy = col.b_mm * col.h_mm**3 / 12, col.h_mm * col.b_mm**3 / 12
        i_plane = ix * _dot(bending, ex) ** 2 + iy * _dot(bending, ey) ** 2
        return i_plane / self.storeys[index].height_mm

    def _direction(self, line: LineAnalysis) -> Vector:
        nodes = sorted(line.line.node_x_mm.items(), key=lambda kv: kv[1])
        (a, xa), (b, xb) = nodes[0], nodes[-1]
        (ax, ay), (bx, by) = self.xy[a], self.xy[b]
        return ((bx - ax) / (xb - xa), (by - ay) / (xb - xa))

    # --- one joint ------------------------------------------------------------------------

    def _shares(self, node: str, index: int, take_above: bool) -> list[_Share]:
        """Shares to the column below the joint at the top of storey `index` (or above)."""
        below, above = self._column_at(node, index), self._column_at(node, index + 1)
        target = above if take_above else below
        if target is None:
            return []
        shares = []
        for line in self.result.lines:
            if line.line.storey_id != self.storeys[index].id:
                continue
            at = next((j for j, s in enumerate(line.line.supports) if s.node_id == node), None)
            if at is None:
                continue
            d = self._direction(line)
            normal = (-d[1], d[0])  # clockwise moment in the line's view, as a plan vector
            spans = [j for j in (at - 1, at) if 0 <= j < len(line.line.spans_mm)]
            unbalanced, arrangement = self._unbalanced(line, at, spans)
            k_below = self._stiffness(below, index, normal) if below else 0.0
            k_above = self._stiffness(above, index + 1, normal) if above else 0.0
            beams = tuple(self._beam_of(line, j) for j in spans)
            k_beams = [
                BEAM_STIFFNESS_FACTOR * _beam_k(b, line.line.spans_mm[j])
                for b, j in zip(beams, spans, strict=True)
                if not self._is_cantilever(line, j)
            ]
            k_col = k_above if take_above else k_below
            total = k_above + k_below + sum(k_beams)
            share = -unbalanced * k_col / total
            working = (
                f"{_knm(unbalanced)} × {k_col:.4g} / ({k_above:.4g} + {k_below:.4g}"
                + "".join(f" + {k:.4g}" for k in k_beams)
                + f"), {arrangement}"
            )
            restraining = tuple(
                b for b, j in zip(beams, spans, strict=True) if not self._is_cantilever(line, j)
            )
            shares.append(
                _Share(line.line.id, _scale(normal, share), working, beams, d, restraining)
            )
        return shares

    def _unbalanced(self, line: LineAnalysis, at: int, spans: list[int]) -> tuple[float, str]:
        """Worst Σ fixed-end moments at the joint (clockwise +) over the code's arrangements."""
        ends = {j: self._end_moments(line, j, at) for j in spans}
        best, name = 0.0, ""
        for arr in self.code.beam_load_arrangements(len(spans)):
            u = sum(
                arr.dead_factors[k] * ends[j][0] + arr.imposed_factors[k] * ends[j][1]
                for k, j in enumerate(spans)
            )
            if abs(u) > abs(best) or not name:
                best, name = u, arr.name
        return best, name

    def _end_moments(self, line: LineAnalysis, span_index: int, at: int) -> tuple[float, float]:
        """(dead, imposed) clockwise member-end moment of `span_index` at support `at`."""
        length = line.line.spans_mm[span_index]
        cantilever = self._is_cantilever(line, span_index)
        totals = [0.0, 0.0]
        for source in line.sources:
            loads = [ld for ld in line.loads.get(source.key, ()) if ld.span_index == span_index]
            if not loads:
                continue
            left_end = at == span_index  # the joint is the span_index's left end
            m = sum(
                _root(ld, length, left_end) if cantilever else _fem(ld, length, left_end)
                for ld in loads
            )
            totals[0 if source.symbol == "gk" else 1] += -m if left_end else m
        return totals[0], totals[1]

    @staticmethod
    def _is_cantilever(line: LineAnalysis, span_index: int) -> bool:
        ends = line.line.supports[span_index], line.line.supports[span_index + 1]
        return any(s.support == SupportType.FREE for s in ends)

    def _beam_of(self, line: LineAnalysis, span_index: int) -> Beam:
        a, b = line.line.supports[span_index].x_mm, line.line.supports[span_index + 1].x_mm
        mid = (a + b) / 2
        beam = next(
            lb
            for lb in line.line.beams
            if min(lb.start_x_mm, lb.end_x_mm) <= mid <= max(lb.start_x_mm, lb.end_x_mm)
        )
        return self.beams[beam.beam_id]

    # --- one column storey ----------------------------------------------------------------

    def _actions(self, col: Column, index: int, low: int) -> ColumnActions:
        storey = self.storeys[index]
        is_base = index == 0
        on_pad = is_base and self._on_pad(col.id)
        is_transfer = index == low and not is_base and self._column_at(col.node, index - 1) is None
        top = self._shares(col.node, index, take_above=False)
        bottom = [] if is_transfer or is_base else self._shares(col.node, index - 1, True)
        axial = self._axial(col, storey.id)
        prefix = f"column.{col.id}.{GROUP}.{storey.id}"
        steps: list[CalcStep] = [
            _note(
                f"{prefix}.method",
                "Column moments",
                self.moment_clause,
                "M = ΔFEM × Kc / (Ka + Kb + ½Kb1 + ½Kb2); far end + ½ (carry-over)",
                "simplified sub-frame, remote ends fixed",
                "-",
            ),
        ]
        for a in axial:
            steps.append(
                _note(
                    f"{prefix}.{a.name}",
                    f"{a.name}, {a.combination}",
                    self.load_clause,
                    a.working,
                    n_to_kn(a.N_N),
                    "kN",
                )
            )
        for end, shares in (("top", top), ("bottom", bottom)):
            for s in shares:
                steps.append(
                    _note(
                        f"{prefix}.{end}.{s.line_id}",
                        f"Share at the {end} from {s.line_id}",
                        self.moment_clause,
                        "M = ΔFEM × Kc / ΣK",
                        nmm_to_knm(math.hypot(*s.vector)),
                        "kN·m",
                        s.working,
                    )
                )
        axes = []
        for axis, unit in zip(AXES, self._axes(col), strict=True):
            t, b = _resolved(top, unit), _resolved(bottom, unit)
            m_top = t + (0.0 if is_transfer else CARRY_OVER * b)
            m_bottom = 0.0 if is_transfer or (is_base and not on_pad) else b + CARRY_OVER * t
            depth = col.h_mm if axis == "x" else col.b_mm
            plane = _rotate(unit)  # beams bending the column about this axis run along it
            restraint_top = self._restraint(col, index, plane, depth, "top")
            restraint_bottom = (
                EndRestraint(2, "stands on a beam (transfer column)", 0.0, 0.0)
                if is_transfer
                else EndRestraint(1, "foundation (pad designed for the base moment)", 0.0, 0.0)
                if on_pad
                else EndRestraint(3, "no foundation: base taken as pinned", 0.0, 0.0)
                if is_base
                else self._restraint(col, index - 1, plane, depth, "bottom")
            )
            deepest = max(
                (
                    bm.h_mm
                    for s in top
                    for bm in s.beams
                    if abs(_dot(s.direction, plane)) >= IN_PLANE_COS
                ),
                default=0.0,
            )
            emin = self.code.column_minimum_eccentricity(depth)
            ax = AxisActions(
                axis,
                depth,
                m_top,
                m_bottom,
                restraint_top,
                restraint_bottom,
                storey.height_mm - deepest,
                emin,
            )
            axes.append(ax)
            steps += self._axis_steps(prefix, ax, is_transfer)
        x, y = axes
        cases = tuple(
            DesignCase(f"{a.name}, emin about {k}", a.N_N, *_floored(a.N_N, x, y, k))
            for a in axial
            for k in ("x", "y")
        )
        for c in cases:
            steps.append(
                _note(
                    f"{prefix}.case.{c.name.replace(', ', '.').replace(' ', '_')}",
                    f"Design moments, {c.name}",
                    x.emin.clause,
                    "M about the emin axis = max(|M2|, N emin); other axis M2",
                    f"Mx {nmm_to_knm(c.Mx_Nmm):.1f}, My {nmm_to_knm(c.My_Nmm):.1f} kN·m",
                    "-",
                )
            )
        return ColumnActions(
            col.id,
            storey.id,
            storey.height_mm,
            axial,
            x,
            y,
            cases,
            is_base,
            is_transfer,
            tuple(steps),
            on_pad,
        )

    def _on_pad(self, column_id: str) -> bool:
        return any(
            isinstance(e, Foundation)
            and e.foundation_type in ("pad", "combined", "strap")
            and column_id in e.supports
            for e in self.project.elements
        )

    def _restraint(
        self, col: Column, index: int, plane: Vector, depth_mm: float, end: str
    ) -> EndRestraint:
        """BS 8110 cl. 3.8.1.6.2 as worded (VERIFY): 1 = beams on either side in the plane,
        each at least as deep as the column there; 2 = shallower or one-sided beams, or no
        beam in the plane but a slab framing in; 3 = neither beam nor slab."""
        lines = self._shares(col.node, index, end == "bottom")
        in_plane = [
            b for s in lines for b in s.restraining if abs(_dot(s.direction, plane)) >= IN_PLANE_COS
        ]
        k_beams = sum(_beam_k(b, self._length(b)) for b in in_plane)
        k_cols = sum(
            self._stiffness(c, i, _rotate(plane, -1))
            for i in (index, index + 1)
            if (c := self._column_at(col.node, i)) is not None
        )
        sides = {self._side(col.node, b, plane) for b in in_plane}
        deep = bool(in_plane) and min(b.h_mm for b in in_plane) >= depth_mm
        if deep and sides == {-1, 1}:
            reason = f"beams at least {depth_mm:g} mm deep on both sides"
            return EndRestraint(1, reason, k_cols, k_beams)
        if in_plane:
            reason = "beam on one side only" if deep else "beams shallower than the column"
            return EndRestraint(2, reason, k_cols, k_beams)
        if self._slab_frames_in(col.node, self.storeys[index].id):
            return EndRestraint(2, "no beam in this plane; slab frames in", k_cols, k_beams)
        return EndRestraint(3, "no beam in this plane and no slab framing in", k_cols, k_beams)

    def _side(self, node: str, beam: Beam, plane: Vector) -> int:
        """+1 or -1: which side of the joint the beam lies on along the plane."""
        (nx, ny) = self.xy[node]
        (ax, ay), (bx, by) = self.xy[beam.start_node], self.xy[beam.end_node]
        return 1 if _dot(((ax + bx) / 2 - nx, (ay + by) / 2 - ny), plane) > 0 else -1

    def _slab_frames_in(self, node: str, storey_id: str) -> bool:
        """A slab on the storey bounded by a beam or wall through the node."""
        touching = {
            e.id
            for e in self.project.elements
            if (isinstance(e, Beam) and node in (e.start_node, e.end_node))
            or (isinstance(e, Wall) and node in e.polyline)
        }
        return any(
            isinstance(e, Slab) and e.storey_id == storey_id and touching & set(e.boundary)
            for e in self.project.elements
        )

    def _length(self, beam: Beam) -> float:
        (ax, ay), (bx, by) = self.xy[beam.start_node], self.xy[beam.end_node]
        return math.hypot(bx - ax, by - ay)

    def _axial(self, col: Column, storey_id: str) -> tuple[AxialCase, ...]:
        s = self.result.section(col.id, storey_id)
        gk, qk, qk_red = s.gk_N + self.added_gk_N.get(storey_id, 0.0), s.qk_N, s.qk_reduced_N
        cases = []
        for c in self.combos:
            used = 0.0 if c.qk_used is None else qk if c.qk_used == QK else qk_red
            n = c.dead.adverse * gk + (c.imposed.adverse * used if c.imposed else 0.0)
            work = f"{c.dead.adverse:g} × Gk" + (
                f" + {c.imposed.adverse:g} × {c.qk_used}" if c.imposed and c.qk_used else ""
            )
            cases.append(AxialCase("Nmax", c.name, n, work))
        top = max(cases, key=lambda a: a.N_N)
        low = min(self.combos, key=lambda c: c.dead.beneficial)
        n_min = AxialCase(
            "Nmin",
            low.name,
            low.dead.beneficial * gk,
            f"{low.dead.beneficial:g} × Gk (beneficial dead, no imposed)",
        )
        return top, n_min

    def _axis_steps(self, prefix: str, ax: AxisActions, is_transfer: bool) -> list[CalcStep]:
        p, a = f"{prefix}.{ax.axis}", ax.axis
        curvature = "double" if ax.top_Nmm * ax.bottom_Nmm > 0 else "single"
        bottom = "0 (stands on a beam)" if is_transfer else "M bottom = own share + ½ top share"
        m, e = self.moment_clause, self.end_clause
        return [
            _note(
                f"{p}.M_top",
                f"Moment about {a} at the top",
                m,
                "M top = own share + ½ bottom share",
                nmm_to_knm(ax.top_Nmm),
                "kN·m",
            ),
            _note(
                f"{p}.M_bottom",
                f"Moment about {a} at the bottom ({curvature} curvature)",
                m,
                bottom,
                nmm_to_knm(ax.bottom_Nmm),
                "kN·m",
            ),
            _note(
                f"{p}.end_top",
                f"End condition at the top, about {a}",
                e,
                ax.top.reason,
                f"condition {ax.top.condition}",
                "-",
            ),
            _note(
                f"{p}.end_bottom",
                f"End condition at the bottom, about {a}",
                e,
                ax.bottom.reason,
                f"condition {ax.bottom.condition}",
                "-",
            ),
            _note(
                f"{p}.lo",
                f"Clear height, bending about {a}",
                e,
                "lo = storey height - deepest beam in the plane",
                ax.clear_height_mm,
                "mm",
            ),
            _note(
                f"{p}.emin",
                f"Minimum eccentricity about {a}",
                ax.emin.clause,
                ax.emin.formula,
                ax.emin.e_mm,
                "mm",
            ),
        ]


# --- helpers -----------------------------------------------------------------------------


def _note(
    step_id: str,
    title: str,
    clause: str,
    formula: str,
    value: float | str,
    unit: str,
    working: str = "",
) -> CalcStep:
    return step(
        id=step_id,
        group=GROUP,
        title=title,
        clause=clause,
        formula=formula,
        template=working.replace("{", "(").replace("}", ")"),
        values={},
        value=value,
        unit=unit,
    )


def _dot(u: Vector, v: Vector) -> float:
    return u[0] * v[0] + u[1] * v[1]


def _scale(v: Vector, k: float) -> Vector:
    return (v[0] * k, v[1] * k)


def _rotate(v: Vector, sign: int = 1) -> Vector:
    """The vector turned by +90° (sign 1) or -90°."""
    return (-sign * v[1], sign * v[0])


def _resolved(shares: list[_Share], axis: Vector) -> float:
    """Σ |component| along `axis`, with the sign of the signed sum (dominant line on a tie)."""
    parts = [_dot(s.vector, axis) for s in shares]
    size = sum(abs(p) for p in parts)
    signed = sum(parts) or max(parts, key=abs, default=0.0)
    return math.copysign(size, signed) if size else 0.0


def _floored(n: float, x: AxisActions, y: AxisActions, axis: str) -> tuple[float, float]:
    """(Mx, My) of the case with the minimum eccentricity about `axis`: that axis takes
    max(|M2|, N emin); the other axis keeps its real moment only if `axis` has a real moment
    too, otherwise the case is uniaxial (BS 8110-1 cl. 3.8.2.4: "only necessary to ensure that
    the eccentricity exceeds the minimum about one axis at a time"; founder 2026-12-10,
    VERIFY)."""
    m2x = max(abs(x.top_Nmm), abs(x.bottom_Nmm))
    m2y = max(abs(y.top_Nmm), abs(y.bottom_Nmm))
    if axis == "x":
        return max(m2x, n * x.emin.e_mm), (m2y if m2x > 0 else 0.0)
    return (m2x if m2y > 0 else 0.0), max(m2y, n * y.emin.e_mm)


def _beam_k(beam: Beam, length_mm: float) -> float:
    return beam.b_mm * beam.h_mm**3 / 12 / length_mm


def _fem(applied: Load, length_mm: float, left_end: bool) -> float:
    """Fixed-end moment magnitude of a fixed-fixed span at its left or right end."""
    if isinstance(applied, PointLoad):
        a, b = applied.position_mm, length_mm - applied.position_mm
        return applied.force_N * (a * b * b if left_end else a * a * b) / length_mm**2
    return (
        _integrate(
            applied, lambda x: x * (length_mm - x) ** 2 if left_end else x * x * (length_mm - x)
        )
        / length_mm**2
    )


def _root(applied: Load, length_mm: float, left_end: bool) -> float:
    """Cantilever root moment magnitude, root at the left or right end of the span."""

    def arm(x: float) -> float:
        return x if left_end else length_mm - x

    if isinstance(applied, PointLoad):
        return applied.force_N * arm(applied.position_mm)
    return _integrate(applied, arm)


def _integrate(applied: DistributedLoad, kernel: Callable[[float], float]) -> float:
    half, mid = (applied.end_mm - applied.start_mm) / 2, (applied.end_mm + applied.start_mm) / 2
    slope = (applied.load_end_N_per_mm - applied.load_start_N_per_mm) / (
        applied.end_mm - applied.start_mm
    )
    total = 0.0
    for t, w in GAUSS:
        x = mid + half * t
        total += w * (applied.load_start_N_per_mm + slope * (x - applied.start_mm)) * kernel(x)
    return total * half


def _knm(m_Nmm: float) -> str:
    return f"{nmm_to_knm(m_Nmm):.2f}"
