"""Slab load distribution to the supporting beams and walls (spec 15 step 1, unit 4.2).

Pure: project in, per slab the share of its load each support carries, as line loads along
the support (piecewise linear tributary widths), with calc steps. World mm, N.

Rules (founder, unit 4.2):
- two-way panel: the 45° method for both codes in v1: each side carries the area cut off by
  45° lines from the corners, a triangle on a short side (w·lx²/4) and a trapezoid on a long
  side (w·lx(2ly - lx)/4); the sides add up to w·A;
- one-way panel: the long sides carry w·lx/2 uniform (the full one-way load); the short
  sides take 45° triangles w·lx²/4 as well (deliberately conservative: the total exceeds w·A
  and the excess is stated in the sum check);
- cantilever slab: w × projection uniform along its beam; no torsion (the moment is balanced
  by the back slab, designed for it in spec 19);
- a side lying along both a beam and a wall goes to the wall (an assumption step says so;
  the validation warning BEAM_ALONG_WALL stays);
- every load stays a separate source (slab self-weight and each area load), so the beams
  can say where their load came from; calc steps never add load types: each share and
  each sum check is printed per source, as gk or qk (founder).
Rectangular panels only (skewed ones too: everything is measured along the sides);
irregular or broken panels raise, and so do line and point loads on a slab, which are not
distributed yet (validation blocks analysis for all of these: SLAB_LOAD_NOT_DISTRIBUTED).
"""

import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from engine.analysis.errors import AnalysisInputError
from engine.calc_trace import CalcStep, trace
from engine.calc_trace.display import value_text
from engine.calc_trace.format import format_number
from engine.codes.base import DesignCode
from engine.loads.self_weight import SelfWeights, self_weights, unit_weight_kN_per_m3
from engine.model.cantilever_slabs import outline as cantilever_outline
from engine.model.elements import Beam, Slab, Wall
from engine.model.grid_geometry import Point
from engine.model.loads import (
    CODE_ACTION,
    LOAD_TYPE_NAMES,
    AreaLoad,
    LineLoad,
    ProjectLoadType,
    load_name,
)
from engine.model.panels import Panel, detect_panels, signed_area_mm2, slab_panel
from engine.model.project import NODE_MERGE_TOLERANCE_mm, Project
from engine.units import mm2_to_m2, mm_to_m, n_per_mm2_to_kn_per_m2
from engine.validation.slab_rules import not_distributed_message

GROUP = "distribution"
# VERIFY: the 45° dispersal is a practice method, used for both codes in v1 (founder). Open
# item: the BS 8110 coefficient method (beam-load coefficients believed to be Table 3.16,
# cl. 3.5.3.7-3.5.3.8; Table 3.15 gives moments) and the EC2 method (decision D3).
METHOD_CLAUSE = "45° load dispersal to the supports (practice method)"
CANTILEVER_CLAUSE = "Cantilever slab on its supporting beam (practice method)"
# Round-off in Σ W against w·A below this share of w·A counts as zero.
SUM_ROUND_OFF = 1e-9

Method = Literal["two_way", "one_way", "cantilever"]
# How each method is named in the calc steps and the Structural Notes load path.
METHOD_LABELS: dict[Method, str] = {
    "two_way": "45° method",
    "one_way": "one-way, 45° ends",
    "cantilever": "cantilever",
}
Shape = Literal["triangular", "trapezoidal", "uniform"]


@dataclass(frozen=True)
class WidthPiece:
    """Tributary width varying linearly from `start_mm` to `end_mm` along the member (from
    its start node; a wall from its first node). Line load = pressure × width."""

    start_mm: float
    end_mm: float
    width_start_mm: float
    width_end_mm: float

    @property
    def area_mm2(self) -> float:
        return (self.width_start_mm + self.width_end_mm) / 2 * (self.end_mm - self.start_mm)


@dataclass(frozen=True)
class MemberShare:
    member_id: str
    side: int  # panel side index (cantilever: 0)
    shape: Shape
    whole_side: bool  # False when the member carries only part of the side
    pieces: tuple[WidthPiece, ...]

    @property
    def area_mm2(self) -> float:
        return sum(p.area_mm2 for p in self.pieces)


@dataclass(frozen=True)
class LoadSource:
    key: str  # "self_weight" or the area load id
    load_type: ProjectLoadType
    description: str
    pressure_N_per_mm2: float


@dataclass(frozen=True)
class SlabDistribution:
    slab_id: str
    storey_id: str
    method: Method
    lx_mm: float | None  # rectangular panels
    ly_mm: float | None
    area_mm2: float
    sources: tuple[LoadSource, ...]
    shares: tuple[MemberShare, ...]
    steps: tuple[CalcStep, ...]


@dataclass(frozen=True)
class _Run:
    """One straight piece of a support: beam, or one segment of a wall."""

    member_id: str
    is_wall: bool
    a: Point
    b: Point
    offset_mm: float  # distance of `a` along the member from its start


def distribute_slabs(
    project: Project,
    code: DesignCode,
    weights: SelfWeights | None = None,
    panels: Mapping[str, tuple[Panel, ...]] | None = None,
) -> tuple[SlabDistribution, ...]:
    """The distribution of every slab, in model order. `weights` and `panels` (per storey)
    may be passed when the caller already has them (spec 17 step 2a)."""
    if panels is None:
        panels = {s.id: detect_panels(project, s.id) for s in project.storeys}
    if weights is None:
        weights = self_weights(project, unit_weight_kN_per_m3(project.settings, code), panels)
    pressure = {w.slab_id: w.pressure_N_per_mm2 for w in weights.slabs}
    runs = _runs(project)
    return tuple(
        _distribute(project, e, pressure, weights.unit_weight_kN_per_m3, panels[e.storey_id], runs)
        for e in project.elements
        if isinstance(e, Slab)
    )


def _distribute(
    project: Project,
    slab: Slab,
    sw_pressure_N_per_mm2: dict[str, float],
    unit_weight: float,
    panels: tuple[Panel, ...],
    runs: Mapping[str, list[_Run]],
) -> SlabDistribution:
    if slab.id not in sw_pressure_N_per_mm2:
        raise AnalysisInputError(f"{slab.id}: its beams and walls no longer close one panel")
    unspread = not_distributed_message(project.loads.applied, slab)
    if unspread is not None:
        raise AnalysisInputError(unspread)  # SLAB_LOAD_NOT_DISTRIBUTED blocks analysis
    sources = _sources(project, slab, sw_pressure_N_per_mm2[slab.id])
    prefix = f"slab.{slab.id}.{GROUP}"
    if slab.cantilever is not None:
        method: Method = "cantilever"
        beam = runs[slab.boundary[0]][0]
        length = math.dist((beam.a.x_mm, beam.a.y_mm), (beam.b.x_mm, beam.b.y_mm))
        projection = slab.cantilever.projection_mm
        shares: tuple[MemberShare, ...] = (
            MemberShare(
                beam.member_id,
                0,
                "uniform",
                True,
                (WidthPiece(0.0, length, projection, projection),),
            ),
        )
        beams = {e.id: e for e in project.elements if isinstance(e, Beam)}
        area = abs(
            signed_area_mm2(cantilever_outline(project, beams[beam.member_id], slab.cantilever))
        )
        lx = ly = None
        geometry = (
            _length_step(prefix, "projection", "Projection from the beam face", projection),
            _length_step(prefix, "length", f"Length along {beam.member_id}", length),
        )
        notes: tuple[CalcStep, ...] = tuple(_tip_note(prefix, project, slab, beam.member_id))
    else:
        panel = slab_panel(project, slab, panels)
        if panel is None or panel.shape != "rectangular" or panel.lx_mm is None:
            raise AnalysisInputError(
                f"{slab.id}: only rectangular panels can be distributed (irregular panel)"
            )
        method = "one_way" if slab.slab_type == "one_way" else "two_way"
        lx, ly, area = panel.lx_mm, panel.ly_mm, panel.area_mm2
        shares, along_walls = _panel_shares(slab.id, panel, method, slab.boundary, runs)
        geometry = (
            _length_step(prefix, "lx", "Short span lx (support centrelines)", lx),
            _length_step(prefix, "ly", "Long span ly (support centrelines)", ly or lx),
        )
        notes = tuple(
            _statement(
                prefix,
                f"assumption.along_wall.{beam}",
                "Beam along a wall",
                METHOD_CLAUSE,
                f"{beam} runs along {wall} on this side: the side's load goes to {wall}",
                f"to {wall}",
            )
            for beam, wall in along_walls
        )
    steps = (
        _method_step(prefix, method, slab),
        *notes,
        *geometry,
        _area_step(prefix, area),
        *_source_steps(prefix, slab, sources, unit_weight),
        *_share_steps(prefix, method, shares, sources, lx, ly),
        *_sum_steps(prefix, shares, sources, area),
    )
    return SlabDistribution(slab.id, slab.storey_id, method, lx, ly, area, sources, shares, steps)


# --- geometry ----------------------------------------------------------------------------


def _runs(project: Project) -> dict[str, list[_Run]]:
    nodes = {n.id: Point(n.x_mm, n.y_mm) for n in project.nodes}
    runs: dict[str, list[_Run]] = {}
    for e in project.elements:
        if isinstance(e, Beam):
            runs[e.id] = [_Run(e.id, False, nodes[e.start_node], nodes[e.end_node], 0.0)]
        elif isinstance(e, Wall):
            offset = 0.0
            for start, end in zip(e.polyline, e.polyline[1:], strict=False):
                a, b = nodes[start], nodes[end]
                runs.setdefault(e.id, []).append(_Run(e.id, True, a, b, offset))
                offset += math.dist((a.x_mm, a.y_mm), (b.x_mm, b.y_mm))
    return runs


def _width(t_mm: float, side_mm: float, cap_mm: float, uniform: bool) -> float:
    """Tributary width at `t_mm` along a side: uniform `cap_mm`, or min(t, L - t, cap) (45°)."""
    return cap_mm if uniform else min(t_mm, side_mm - t_mm, cap_mm)


def _panel_shares(
    slab_id: str,
    panel: Panel,
    method: Method,
    boundary: Sequence[str],
    runs: Mapping[str, list[_Run]],
) -> tuple[tuple[MemberShare, ...], list[tuple[str, str]]]:
    polygon = panel.polygon
    assert panel.lx_mm is not None
    half_lx = panel.lx_mm / 2
    lengths = [_dist(polygon[i], polygon[(i + 1) % 4]) for i in range(4)]
    long_pair = (0, 2) if lengths[0] >= lengths[1] else (1, 3)
    candidates = [r for m in boundary for r in runs.get(m, [])]
    shares: list[MemberShare] = []
    along_walls: list[tuple[str, str]] = []
    for side in range(4):
        p, q = polygon[side], polygon[(side + 1) % 4]
        length = lengths[side]
        uniform = method == "one_way" and side in long_pair
        shape: Shape = (
            "uniform" if uniform else "trapezoidal" if length > 2 * half_lx + 1e-6 else "triangular"
        )
        on_side = [(r, *_interval(r, p, q, length)) for r in candidates]
        on_side = [(r, t0, t1) for r, t0, t1 in on_side if t1 - t0 > NODE_MERGE_TOLERANCE_mm]
        cap = min(half_lx, length / 2)
        cuts = sorted(
            {0.0, length, cap, length - cap, *(t for _, t0, t1 in on_side for t in (t0, t1))}
        )
        pieces: dict[str, list[WidthPiece]] = {}
        for t0, t1 in itertools.pairwise(cuts):
            if t1 - t0 <= 1e-9:
                continue
            middle = (t0 + t1) / 2
            covering = [r for r, a, b in on_side if a <= middle <= b]
            if not covering:
                raise AnalysisInputError(f"{slab_id}: part of side {side + 1} has no support")
            walls = [r for r in covering if r.is_wall]
            run = walls[0] if walls else covering[0]
            for beam in (r for r in covering if not r.is_wall):
                if walls and (beam.member_id, run.member_id) not in along_walls:
                    along_walls.append((beam.member_id, run.member_id))
            s0, s1 = _along_member(run, p, q, t0), _along_member(run, p, q, t1)
            w0 = _width(t0, length, half_lx, uniform)
            w1 = _width(t1, length, half_lx, uniform)
            if s1 < s0:
                s0, s1, w0, w1 = s1, s0, w1, w0
            pieces.setdefault(run.member_id, []).append(WidthPiece(s0, s1, w0, w1))
        for member, parts in pieces.items():
            whole = abs(sum(x.end_mm - x.start_mm for x in parts) - length) <= 1e-6
            parts.sort(key=lambda x: x.start_mm)
            shares.append(MemberShare(member, side, shape, whole, tuple(parts)))
    return tuple(shares), along_walls


def _dist(p: Point, q: Point) -> float:
    return math.hypot(q.x_mm - p.x_mm, q.y_mm - p.y_mm)


def _interval(run: _Run, p: Point, q: Point, side_mm: float) -> tuple[float, float]:
    """Where `run` lies along side p → q (0..length), or an empty interval off the side."""
    ux, uy = (q.x_mm - p.x_mm) / side_mm, (q.y_mm - p.y_mm) / side_mm
    ts = []
    for end in (run.a, run.b):
        dx, dy = end.x_mm - p.x_mm, end.y_mm - p.y_mm
        if abs(dx * uy - dy * ux) > NODE_MERGE_TOLERANCE_mm:
            return 0.0, 0.0
        ts.append(dx * ux + dy * uy)
    return max(0.0, min(ts)), min(side_mm, max(ts))


def _along_member(run: _Run, p: Point, q: Point, t_mm: float) -> float:
    side_mm = _dist(p, q)
    x = p.x_mm + (q.x_mm - p.x_mm) * t_mm / side_mm
    y = p.y_mm + (q.y_mm - p.y_mm) * t_mm / side_mm
    return run.offset_mm + math.hypot(x - run.a.x_mm, y - run.a.y_mm)


# --- sources -----------------------------------------------------------------------------


def _sources(project: Project, slab: Slab, sw_pressure_N_per_mm2: float) -> tuple[LoadSource, ...]:
    types = {c.id: c.load_type for c in project.loads.cases}
    found = [LoadSource("self_weight", "dead", "self-weight", sw_pressure_N_per_mm2)]
    for load in project.loads.applied:
        if isinstance(load, AreaLoad) and load.target_id == slab.id:
            kind = types[load.case_id]
            found.append(LoadSource(load.id, kind, load.description, load.value_N_per_mm2))
    return tuple(found)


# --- calc steps --------------------------------------------------------------------------


def _tip_note(prefix: str, project: Project, slab: Slab, beam_id: str) -> list[CalcStep]:
    """Line loads along a cantilever's free edge go to its beam uniform, full length."""
    types = {c.id: c.load_type for c in project.loads.cases}
    return [
        _statement(
            prefix,
            f"tip.{load.id}",
            "Line load along the free edge",
            CANTILEVER_CLAUSE,
            f"{load_name(load, types[load.case_id])} "
            f"along the free edge: to {beam_id} uniform over its length, as an applied line load",
            f"to {beam_id}",
        )
        for load in project.loads.applied
        if isinstance(load, LineLoad) and load.target_id == slab.id
    ]


def _literal(text: str) -> str:
    return text.replace("{", "{{").replace("}", "}}")


def _statement(prefix: str, key: str, title: str, clause: str, text: str, value: str) -> CalcStep:
    return trace.step(
        id=f"{prefix}.{key}",
        group=GROUP,
        title=title,
        clause=clause,
        formula=text,
        template="",
        values={},
        value=value,
        unit="-",
    )


def _method_step(prefix: str, method: Method, slab: Slab) -> CalcStep:
    if method == "two_way":
        text = (
            "Two-way slab: each support carries the area cut off by 45° lines from the "
            "corners (triangles on the short sides, trapezoids on the long sides)"
        )
        return _statement(
            prefix,
            "assumption.method",
            "Load distribution",
            METHOD_CLAUSE,
            text,
            METHOD_LABELS["two_way"],
        )
    if method == "one_way":
        text = (
            "One-way slab: the long sides carry w × lx/2 uniform; the short sides also take "
            "45° triangles w × lx²/4 (conservative: the total exceeds w × A); w is each load "
            "source on its own"
        )
        return _statement(
            prefix,
            "assumption.method",
            "Load distribution",
            METHOD_CLAUSE,
            text,
            METHOD_LABELS["one_way"],
        )
    beam = slab.boundary[0]
    text = (
        f"Cantilever slab: w × projection uniform along {beam}; no torsion in {beam} "
        "(the cantilever moment is balanced by the back slab)"
    )
    return _statement(
        prefix,
        "assumption.method",
        "Load distribution",
        CANTILEVER_CLAUSE,
        text,
        METHOD_LABELS["cantilever"],
    )


def _length_step(prefix: str, key: str, title: str, length_mm: float) -> CalcStep:
    return trace.step(
        id=f"{prefix}.{key}",
        group=GROUP,
        title=title,
        clause=METHOD_CLAUSE,
        formula=f"{key} from the panel geometry",
        template="",
        values={},
        value=mm_to_m(length_mm),
        unit="m",
    )


def _area_step(prefix: str, area_mm2: float) -> CalcStep:
    return trace.step(
        id=f"{prefix}.area",
        group=GROUP,
        title="Slab area A",
        clause=METHOD_CLAUSE,
        formula="A from the slab outline",
        template="",
        values={},
        value=mm2_to_m2(area_mm2),
        unit="m²",
    )


def _kpa(source: LoadSource) -> float:
    return n_per_mm2_to_kn_per_m2(source.pressure_N_per_mm2)


def _source_steps(
    prefix: str, slab: Slab, sources: Sequence[LoadSource], unit_weight: float
) -> tuple[CalcStep, ...]:
    steps = []
    for source in sources:
        if source.key == "self_weight":
            formula, template = "gk = h × γc", "gk = {h} × {g}"
            values = {"h": mm_to_m(slab.thickness_mm), "g": unit_weight}
            title = "Self-weight of the slab (Gk)"
        else:
            formula = f"{_symbol(source)} = {source_name(source)}"
            template, values = "", {}
            name = LOAD_TYPE_NAMES[source.load_type]
            named = f"{name}: {source.description}" if source.description else name
            title = f"{named} ({_symbol(source).capitalize()})"
        steps.append(
            trace.step(
                id=f"{prefix}.load.{source.key}",
                group=GROUP,
                title=title,
                clause=METHOD_CLAUSE,
                formula=_literal(formula),
                template=template,
                values=values,
                value=_kpa(source),
                unit="kN/m²",
            )
        )
    return tuple(steps)


def _symbol(source: LoadSource) -> str:
    """gk for a permanent source, qk for a variable one: types are never added together."""
    return "gk" if CODE_ACTION[source.load_type] == "dead" else "qk"


def source_name(source: LoadSource) -> str:
    """ "self-weight", or an area load by its type and value ("superimposed dead 1.50 kN/m²")."""
    if source.key == "self_weight":
        return "self-weight"
    name = LOAD_TYPE_NAMES[source.load_type].lower()
    return f"{name} {value_text(_kpa(source), 'kN/m²')} kN/m²"


def _share_formula(method: Method, shape: Shape, w: str) -> tuple[str, str]:
    if method == "cantilever":
        return f"W = {w} × projection × L", "{w} × {p} × {L}"
    if shape == "uniform":
        return f"W = {w} × lx/2 × ly", "{w} × {lx}/2 × {ly}"
    if shape == "triangular":
        return f"W = {w} × lx²/4", "{w} × {lx}²/4"
    return f"W = {w} × lx(2ly - lx)/4", "{w} × {lx}(2 × {ly} - {lx})/4"


def _share_steps(
    prefix: str,
    method: Method,
    shares: Sequence[MemberShare],
    sources: Sequence[LoadSource],
    lx_mm: float | None,
    ly_mm: float | None,
) -> tuple[CalcStep, ...]:
    """One step per member share and source: each line carries one source only."""
    steps = []
    for share in shares:
        area_m2 = mm2_to_m2(share.area_mm2)
        peak = max(max(p.width_start_mm, p.width_end_mm) for p in share.pieces)
        side = "" if method == "cantilever" else f", side {share.side + 1}"
        for source in sources:
            w, symbol = _kpa(source), _symbol(source)
            peak_text = format_number(w * mm_to_m(peak))
            if share.whole_side:
                formula, template = _share_formula(method, share.shape, symbol)
                first = share.pieces[0]
                values = {
                    "w": w,
                    "lx": mm_to_m(lx_mm or 0.0),
                    "ly": mm_to_m(ly_mm or 0.0),
                    "p": mm_to_m(first.width_start_mm),
                    "L": mm_to_m(first.end_mm - first.start_mm),
                }
            else:
                formula = f"W = {symbol} × A (part of the side)"
                template, values = "{w} × {A}", {"w": w, "A": area_m2}
            title = (
                f"Load to {share.member_id} from {source_name(source)} ({symbol.capitalize()}; "
                f"{share.shape}{side}; peak {peak_text} kN/m)"
            )
            steps.append(
                trace.step(
                    id=f"{prefix}.share.{share.member_id}.side{share.side + 1}.{source.key}",
                    group=GROUP,
                    title=title,
                    clause=METHOD_CLAUSE,
                    formula=formula,
                    template=template,
                    values=values,
                    value=w * area_m2,
                    unit="kN",
                )
            )
    return tuple(steps)


def _sum_steps(
    prefix: str, shares: Sequence[MemberShare], sources: Sequence[LoadSource], area_mm2: float
) -> tuple[CalcStep, ...]:
    """Σ W ≥ w × A for each source on its own."""
    return tuple(_sum_step(prefix, shares, source, area_mm2) for source in sources)


def _sum_step(
    prefix: str, shares: Sequence[MemberShare], source: LoadSource, area_mm2: float
) -> CalcStep:
    w, symbol = _kpa(source), _symbol(source)
    parts = [w * mm2_to_m2(s.area_mm2) for s in shares]
    total, required = sum(parts), w * mm2_to_m2(area_mm2)
    if abs(total - required) <= SUM_ROUND_OFF * required:
        total = required
    terms = {f"W{i}": v for i, v in enumerate(parts)}
    template = (
        " + ".join("{" + k + "}" for k in terms)
        + " = {S}; "
        + symbol
        + " × A = {w} × {A} = {R}; excess {E} kN"
    )
    return trace.step(
        id=f"{prefix}.sum.{source.key}",
        group=GROUP,
        title=f"All of {source_name(source)} ({symbol.capitalize()}) reaches the supports",
        clause=METHOD_CLAUSE,
        formula=f"Σ W ≥ {symbol} × A",
        template=template,
        values={
            **terms,
            "S": total,
            "w": w,
            "A": mm2_to_m2(area_mm2),
            "R": required,
            "E": total - required,
        },
        value=total,
        unit="kN",
        limit=required,
        comparator=">=",
    )
