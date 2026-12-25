"""One-way slab design as a 1 m strip (spec 19 step 1), code-agnostic orchestration.

The strip's actions come from the code's moment coefficients where its conditions hold,
else from the beam solver with the code's pattern loading. Each section's main bars are a
size at a spacing; d is recomputed with the bar chosen (up to `MAX_DEPTH_PASSES` passes).
Code rules (coefficients, flexure, bars, shear, deflection, distribution and nominal top
steel) come from a `SlabRules` of the design code. Inputs in N, mm, N/mm².
"""

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Literal, Protocol, Self

from engine.analysis.beam_model import BeamModel, LoadCase, PointLoad, SupportType
from engine.analysis.calc_steps import analysis_steps, support_label
from engine.analysis.patterns import analyse_patterns
from engine.analysis.peaks import end_shears, hogging_peaks, moment_scale, sagging_peak
from engine.calc_trace import CalcStep, DesignResult, Suggestion, trace
from engine.codes.base import DesignCode
from engine.design.beam_geometry import Face
from engine.design.errors import DesignInputError
from engine.detailing.slab_bars import SLAB_BAR_DIAMETERS_MM, SLAB_SPACINGS_MM, BarSpacing
from engine.units import (
    kn_per_m3_to_n_per_mm3,
    mm_to_m,
    n_per_mm2_to_kn_per_m2,
    n_per_mm_to_kn_per_m,
)

EndCondition = Literal["discontinuous", "continuous", "free"]
SpanKind = Literal["simple", "end", "interior", "cantilever"]
STRIP_WIDTH_MM = 1000.0  # a 1 m strip
MAX_DEPTH_PASSES = 3
RELATIVE_EI_N_MM2 = 1.0e12  # constant EI: moments of the strip do not depend on it
# Suggested thicknesses: 25 mm steps up to 400 mm (practice, as the beam size steps).
THICKNESS_STEP_MM = 25.0
MAX_SUGGESTED_THICKNESS_MM = 400.0
_SUPPORT = {"discontinuous": SupportType.PINNED, "continuous": SupportType.FIXED}
SELF_WEIGHT_CLAUSE = "Dead load: slab self-weight (unit weight γc)"  # VERIFY: source
GEOMETRY_CLAUSE = "Section geometry (definition of d)"
METHOD_CLAUSE = "Strip analysis method (engine rule)"
# VERIFY: constant EI along a strip whose slabs differ in thickness (as beam lines)
CONSTANT_EI_CLAUSE = "Linear elastic analysis with constant EI (as beam lines)"


TIP_CLAUSE = "Line load along the free edge of a cantilever slab (applied load)"


@dataclass(frozen=True)
class TipLoad:
    """A line load along a cantilever's free edge (parapet, railing), per metre of edge: a
    point load of value × 1 m at the tip of the strip. One per applied load."""

    key: str
    action: Literal["dead", "imposed"]
    value_N_per_mm: float
    description: str = ""
    name: str = ""  # the load by its type and value ("superimposed dead 3.0 kN/m"); else key


@dataclass(frozen=True)
class SpanLoad:
    """One span's thickness and loads, where the strip's spans differ."""

    thickness_mm: float
    gk_N_per_mm2: float
    qk_N_per_mm2: float


@dataclass(frozen=True)
class SlabStrip:
    """`gk_N_per_mm2` is the dead load besides self-weight (worked out from the thickness).
    Ends: discontinuous = simple support, continuous = fixed, free = cantilever tip."""

    element_id: str
    spans_mm: tuple[float, ...]
    start: EndCondition
    end: EndCondition
    thickness_mm: float
    gk_N_per_mm2: float
    qk_N_per_mm2: float
    concrete_unit_weight_kN_per_m3: float
    bay_area_mm2: float
    cover_mm: float
    bar_sizes_mm: tuple[float, ...] = SLAB_BAR_DIAMETERS_MM
    spacings_mm: tuple[float, ...] = SLAB_SPACINGS_MM
    assumed_bar_mm: float = 12.0
    bar_mark: str = "Y"
    # per-span thickness and loads where they differ (one per span); () = the strip's own
    span_loads: tuple[SpanLoad, ...] = ()
    tip_loads: tuple[TipLoad, ...] = ()  # at the free end (a cantilever strip only)

    def __post_init__(self) -> None:
        if not self.element_id.strip() or not self.spans_mm:
            raise DesignInputError("a slab strip needs an id and at least one span")
        if self.tip_loads and "free" not in (self.start, self.end):
            raise DesignInputError("tip loads need a free end")
        if any(t.value_N_per_mm < 0 for t in self.tip_loads):
            raise DesignInputError("tip loads ≥ 0")
        if self.span_loads and len(self.span_loads) != len(self.spans_mm):
            raise DesignInputError("give one span load per span, or none")
        loads = (
            SpanLoad(self.thickness_mm, self.gk_N_per_mm2, self.qk_N_per_mm2),
            *self.span_loads,
        )
        positive = (*self.spans_mm, self.concrete_unit_weight_kN_per_m3)
        loads_ok = all(
            min(x.gk_N_per_mm2, x.qk_N_per_mm2) >= 0 and x.thickness_mm > 0 for x in loads
        )
        if min(positive) <= 0 or not loads_ok or self.cover_mm < 0:
            raise DesignInputError("spans, thickness and unit weight > 0; loads and cover ≥ 0")

    def load(self, i: int) -> SpanLoad:
        if self.span_loads:
            return self.span_loads[i]
        return SpanLoad(self.thickness_mm, self.gk_N_per_mm2, self.qk_N_per_mm2)

    @property
    def uniform(self) -> bool:
        """Every span has the same thickness and loads."""
        return len({self.load(i) for i in range(len(self.spans_mm))}) == 1

    def span(self, i: int) -> "SlabStrip":
        """The strip with span i's thickness and loads (for that span's checks)."""
        x = self.load(i)
        return replace(
            self,
            thickness_mm=x.thickness_mm,
            gk_N_per_mm2=x.gk_N_per_mm2,
            qk_N_per_mm2=x.qk_N_per_mm2,
            span_loads=(),
        )

    def support(self, j: int) -> "SlabStrip":
        """The strip for support j: the thinner of the spans beside it."""
        beside = [i for i in (j - 1, j) if 0 <= i < len(self.spans_mm)]
        return self.span(min(beside, key=lambda i: self.load(i).thickness_mm))

    def thickened(self, thickness_mm: float) -> "SlabStrip":
        """Every span at least `thickness_mm` thick (a thickness suggestion)."""
        loads = tuple(
            replace(x, thickness_mm=max(x.thickness_mm, thickness_mm)) for x in self.span_loads
        )
        h = max(self.thickness_mm, thickness_mm)
        return replace(self, thickness_mm=h, span_loads=loads)


@dataclass(frozen=True)
class MomentAction:
    location: str
    face: Face
    span_index: int
    support_index: int | None
    moment_Nmm: float
    case: str


@dataclass(frozen=True)
class ShearAction:
    location: str
    span_index: int
    support_index: int
    shear_N: float


@dataclass(frozen=True)
class Actions:
    steps: tuple[CalcStep, ...]
    moments: tuple[MomentAction, ...]
    shears: tuple[ShearAction, ...]
    # moment redistribution at the supports (negative: reduced); support bars (hogging and
    # top steel at simple ends) are checked for it, span bars for 0 %
    redistribution_percent: float = 0.0


@dataclass(frozen=True)
class SlabSection:
    action: MomentAction
    d_mm: float
    as_req_mm2: float | None
    bars: BarSpacing | None
    steps: tuple[CalcStep, ...]


@dataclass(frozen=True)
class SlabStripDesign:
    result: DesignResult
    sections: tuple[SlabSection, ...]
    single_load_case: bool = False  # moments from coefficients (all spans loaded)


Steps = tuple[CalcStep, ...]


class SlabRules(Protocol):
    """A design code's one-way slab rules (`codes/<code>/slab.py`)."""

    @property
    def code(self) -> DesignCode: ...
    @property
    def grade_field(self) -> str: ...
    @property
    def grade_MPa(self) -> float: ...
    @property
    def suggested_grades_MPa(self) -> tuple[float, ...]: ...
    def grade_label(self, grade_MPa: float) -> str: ...
    def with_grade(self, grade_MPa: float) -> Self: ...
    def bar_prefix(self, mark: str) -> str: ...
    def cantilever_span(
        self, strip: SlabStrip, projection_mm: float, support_width_mm: float
    ) -> tuple[Steps, float]: ...
    def coefficient_actions(
        self, strip: SlabStrip, gk_N_per_mm2: float, d_min_mm: float
    ) -> tuple[Steps, Actions | None]: ...
    def flexure(
        self, strip: SlabStrip, a: MomentAction, d_mm: float
    ) -> tuple[Steps, float | None]: ...
    def main_bars(
        self,
        strip: SlabStrip,
        location: str,
        d_mm: float,
        as_mm2: float,
        redistribution_percent: float,
    ) -> tuple[Steps, BarSpacing | None]: ...
    def shear(
        self, strip: SlabStrip, location: str, d_mm: float, shear_N: float, as_mm2: float
    ) -> Steps: ...
    def deflection(
        self, strip: SlabStrip, location: str, kind: SpanKind, span_mm: float, s: SlabSection
    ) -> Steps: ...
    def distribution(
        self, strip: SlabStrip, d_mm: float, main_as_mm2: float, redistribution_percent: float
    ) -> Steps: ...
    def nominal_top(
        self,
        strip: SlabStrip,
        location: str,
        span_mm: float,
        bottom_as_mm2: float,
        redistribution_percent: float,
    ) -> Steps: ...


def design_strip(
    strip: SlabStrip,
    rules: SlabRules,
    respan: Callable[[SlabStrip], SlabStrip] | None = None,
) -> SlabStripDesign:
    """Design the strip; a failing design gets thickness and grade suggestions, each
    verified by designing the strip again with it (`respan`: spans that follow the
    thickness, e.g. a cantilever's effective span)."""
    designed = _design(strip, rules)
    if designed.result.status == "pass":
        return designed

    def passes(thickness_mm: float, grade_MPa: float) -> bool:
        trial = strip.thickened(thickness_mm)
        trial = respan(trial) if respan else trial
        return _design(trial, rules.with_grade(grade_MPa)).result.status == "pass"

    thinnest = min(strip.load(i).thickness_mm for i in range(len(strip.spans_mm)))
    found = suggestions(designed.result, thinnest, rules, passes)
    return replace(designed, result=replace(designed.result, suggestions=found))


def suggestions(
    result: DesignResult,
    thickness_mm: float,
    rules: SlabRules,
    passes: Callable[[float, float], bool],
) -> tuple[Suggestion, ...]:
    """The smallest thicker slab (25 mm steps) and the lowest higher grade that pass;
    `passes(thickness, grade)` designs the slab again with them."""
    failing = tuple(s.id for s in result.steps if s.check and s.check.status == "fail")
    found: list[Suggestion] = []
    h = thickness_mm + THICKNESS_STEP_MM
    while h <= MAX_SUGGESTED_THICKNESS_MM:
        if passes(h, rules.grade_MPa):
            text = f"Increase thickness from {thickness_mm:g} to {h:g} mm"
            found.append(Suggestion(f"{text} (with its self-weight)", "thickness_mm", h, failing))
            break
        h += THICKNESS_STEP_MM
    for grade in (g for g in rules.suggested_grades_MPa if g > rules.grade_MPa):
        if passes(thickness_mm, grade):
            new, old = rules.grade_label(grade), rules.grade_label(rules.grade_MPa)
            message = f"Use concrete grade {new} (from {old})"
            found.append(Suggestion(message, rules.grade_field, grade, failing))
            break
    return tuple(found)


def _design(strip: SlabStrip, rules: SlabRules) -> SlabStripDesign:
    n = len(strip.spans_mm)
    if strip.uniform:
        strip = strip.span(0)
        gk = strip.gk_N_per_mm2 + self_weight_N_per_mm2(strip)
        steps = [*load_steps(strip, gk), *_tip_steps(strip)]
        actions = None
        if not strip.tip_loads:  # coefficients take uniform loads only
            d_min = strip.thickness_mm - strip.cover_mm - max(strip.bar_sizes_mm) / 2
            method_steps, actions = rules.coefficient_actions(strip, gk, d_min)
            steps += method_steps
        gks = (gk,) * n
    else:
        gks = tuple(
            strip.span(i).gk_N_per_mm2 + self_weight_N_per_mm2(strip.span(i)) for i in range(n)
        )
        steps = [s for i in range(n) for s in load_steps(strip.span(i), gks[i], f"span{i + 1}")]
        steps += (*_tip_steps(strip), *_varying_steps(strip))
        actions = None
    single_load_case = actions is not None
    if actions is None:
        actions = _solver_actions(strip, gks, rules.code)
    steps += actions.steps

    def at(a: MomentAction) -> SlabStrip:
        return (
            strip.span(a.span_index) if a.face == "sagging" else strip.support(a.support_index or 0)
        )

    sections = {
        a.location: settle_section(at(a), rules, a, _redistribution(actions, a))
        for a in actions.moments
    }
    for section in sections.values():
        steps += section.steps
    hog = {s.action.support_index: s for s in sections.values() if s.action.face == "hogging"}
    sag = {s.action.span_index: s for s in sections.values() if s.action.face == "sagging"}
    for v in actions.shears:
        source = hog.get(v.support_index) or sag[v.span_index]
        area = source.bars.area_mm2_per_m if source.bars else source.as_req_mm2
        if area:
            here = strip.span(v.span_index)
            steps += rules.shear(here, v.location, source.d_mm, v.shear_N, area)
    for i, span_mm in enumerate(strip.spans_mm):
        kind = _span_kind(strip, i)
        section = hog.get(_root(strip, i), sag[i]) if kind == "cantilever" else sag[i]
        if section.bars and section.as_req_mm2:
            steps += rules.deflection(strip.span(i), f"span{i + 1}", kind, span_mm, section)
    bottom = [s for s in sag.values() if s.bars]
    if bottom:
        main = max(bottom, key=lambda s: s.bars.area_mm2_per_m if s.bars else 0.0)
        bar = main.bars.diameter_mm if main.bars else 0.0
        d_dist = main.d_mm - bar / 2 - min(strip.bar_sizes_mm) / 2
        main_as = main.bars.area_mm2_per_m if main.bars else 0.0
        here = strip.span(main.action.span_index)
        steps += rules.distribution(here, d_dist, main_as, 0.0)  # span steel
    last = len(strip.spans_mm)
    for support, span, condition in ((0, 0, strip.start), (last, last - 1, strip.end)):
        bars = sag[span].bars
        if condition == "discontinuous" and bars:
            location = f"support{support_label(support)}"
            area, redistribution = bars.area_mm2_per_m, actions.redistribution_percent
            here = strip.span(span)
            steps += rules.nominal_top(here, location, strip.spans_mm[span], area, redistribution)
    prefix = rules.bar_prefix(strip.bar_mark)
    labels: dict[str, float | str] = {
        loc: s.bars.label(prefix) for loc, s in sections.items() if s.bars
    }
    result = DesignResult.from_steps(tuple(steps), (), labels)
    return SlabStripDesign(result, tuple(sections.values()), single_load_case)


def hogging_moment_Nmm(strip: SlabStrip, code: DesignCode) -> float:
    """The strip's largest hogging moment by the solver (a cantilever: its root moment), as
    its design finds it; used to re-check a change of span without designing the strip."""
    gks = tuple(
        strip.span(i).gk_N_per_mm2 + self_weight_N_per_mm2(strip.span(i))
        for i in range(len(strip.spans_mm))
    )
    hogging = [
        a.moment_Nmm for a in _solver_actions(strip, gks, code).moments if a.face == "hogging"
    ]
    return max(hogging, default=0.0)


def _redistribution(actions: Actions, a: MomentAction) -> float:
    """Support (hogging) moments carry the strip's redistribution; span moments none
    (founder, Table 3.12: redistribution at the supports)."""
    return actions.redistribution_percent if a.face == "hogging" else 0.0


def self_weight_N_per_mm2(strip: SlabStrip) -> float:
    return strip.thickness_mm * kn_per_m3_to_n_per_mm3(strip.concrete_unit_weight_kN_per_m3)


def _tip_steps(strip: SlabStrip) -> Steps:
    """Each line load along the free edge on its own (gk or qk, never added together)."""
    steps = []
    for t in strip.tip_loads:
        symbol = "gk" if t.action == "dead" else "qk"
        label = t.name or t.key
        named = f"{label}: {t.description}" if t.description else label
        steps.append(
            trace.step(
                id=f"slab.{strip.element_id}.loads.tip.{t.key}",
                group="loads",
                title=f"Line load along the free edge ({symbol.capitalize()}), {named}",
                clause=TIP_CLAUSE,
                formula=f"{symbol},tip at the tip of the strip",
                template="",
                values={},
                value=n_per_mm_to_kn_per_m(t.value_N_per_mm),
                unit="kN/m",
            )
        )
    return tuple(steps)


def _varying_steps(strip: SlabStrip) -> Steps:
    """Why the solver is used where the spans differ, and the constant-EI assumption where
    their thicknesses differ."""
    prefix = f"slab.{strip.element_id}.analysis"
    loads = [strip.load(i) for i in range(len(strip.spans_mm))]

    def info(key: str, title: str, clause: str, text: str) -> CalcStep:
        return trace.step(
            id=f"{prefix}.{key}",
            group="analysis",
            title=title,
            clause=clause,
            formula=title,
            template="",
            values={},
            value=text,
            unit="-",
        )

    steps = [
        info(
            "method",
            "Analysis method",
            METHOD_CLAUSE,
            "spans carry different loads or thicknesses: moment coefficients need equal "
            "loads, so the strip is analysed by the beam solver with each span's own loads",
        )
    ]
    if len({x.thickness_mm for x in loads}) > 1:
        text = ", ".join(f"span {i + 1} {x.thickness_mm:g} mm" for i, x in enumerate(loads))
        steps.append(
            info(
                "assumption.constant_ei",
                "Constant EI along the strip",
                CONSTANT_EI_CLAUSE,
                f"thicknesses differ ({text}): moments from a constant EI",
            )
        )
    return tuple(steps)


def load_steps(strip: SlabStrip, gk_N_per_mm2: float, location: str = "") -> Steps:
    prefix = f"slab.{strip.element_id}.loads" + (f".{location}" if location else "")
    sw, extra = self_weight_N_per_mm2(strip), strip.gk_N_per_mm2

    def step(key: str, title: str, formula: str, template: str, v: dict[str, float]) -> CalcStep:
        value = n_per_mm2_to_kn_per_m2(v.pop("value"))
        return trace.step(
            id=f"{prefix}.{key}",
            group="loads",
            title=title,
            clause=SELF_WEIGHT_CLAUSE,
            formula=formula,
            template=template,
            values=v,
            value=value,
            unit="kN/m²",
        )

    h_m, gamma = mm_to_m(strip.thickness_mm), strip.concrete_unit_weight_kN_per_m3
    return (
        step(
            "sw",
            "Slab self-weight",
            "gk,sw = h × γc",
            "{h} × {g}",
            {"h": h_m, "g": gamma, "value": sw},
        ),
        step(
            "gk",
            "Characteristic dead load",
            "gk = gk,sw + gk,other",
            "{sw} + {o}",
            {
                "sw": n_per_mm2_to_kn_per_m2(sw),
                "o": n_per_mm2_to_kn_per_m2(extra),
                "value": gk_N_per_mm2,
            },
        ),
        step("qk", "Characteristic imposed load", "qk", "", {"value": strip.qk_N_per_mm2}),
    )


def _span_kind(strip: SlabStrip, i: int) -> SpanKind:
    last = len(strip.spans_mm) - 1
    if (i == 0 and strip.start == "free") or (i == last and strip.end == "free"):
        return "cantilever"
    if last == 0:
        return "simple" if strip.start == strip.end == "discontinuous" else "end"
    first_end, last_end = (
        i == 0 and strip.start != "continuous",
        i == last and strip.end != "continuous",
    )
    return "end" if first_end or last_end else "interior"


def _root(strip: SlabStrip, i: int) -> int:
    """The support index of a cantilever span's root."""
    return 1 if i == 0 and strip.start == "free" else i


def _solver_actions(
    strip: SlabStrip, gks_N_per_mm2: tuple[float, ...], code: DesignCode
) -> Actions:
    """Pattern-loaded strip, each span with its own dead (incl. self-weight) and imposed load."""
    n = len(strip.spans_mm)
    ends = {**_SUPPORT, "free": SupportType.FREE}
    supports = (ends[strip.start], *([SupportType.PINNED] * (n - 1)), ends[strip.end])
    model = BeamModel(strip.spans_mm, supports, RELATIVE_EI_N_MM2)

    def case(name: str, pressures_N_per_mm2: tuple[float, ...]) -> LoadCase:
        return LoadCase(
            name, tuple(model.udl(i, p * STRIP_WIDTH_MM) for i, p in enumerate(pressures_N_per_mm2))
        )

    qks = tuple(strip.load(i).qk_N_per_mm2 for i in range(n))
    dead, imposed = case("dead", gks_N_per_mm2), case("imposed", qks)
    if strip.tip_loads:  # at the free end, value × 1 m of edge
        span, at = (0, 0.0) if strip.start == "free" else (n - 1, strip.spans_mm[-1])

        def tips(action: str) -> tuple[PointLoad, ...]:
            return tuple(
                PointLoad(span, at, t.value_N_per_mm * STRIP_WIDTH_MM)
                for t in strip.tip_loads
                if t.action == action
            )

        dead = LoadCase("dead", (*dead.loads, *tips("dead")))
        imposed = LoadCase("imposed", (*imposed.loads, *tips("imposed")))
    result = analyse_patterns(model, dead, imposed, code)
    steps = analysis_steps(strip.element_id, model, dead, imposed, result, code, "slab")
    moments: list[MomentAction] = []
    scale = moment_scale(result)
    for env in result.spans:
        peak = sagging_peak(env, scale)
        m, cause = (peak.moment_Nmm, peak.case) if peak else (0.0, "span never sags: minimum steel")
        moments.append(
            MomentAction(f"span{env.span_index + 1}", "sagging", env.span_index, None, m, cause)
        )
    for p in hogging_peaks(result):
        loc = f"support{support_label(p.support_index)}"
        moments.append(MomentAction(loc, "hogging", -1, p.support_index, -p.moment_Nmm, p.case))
    shears = tuple(
        ShearAction(f"span{e.span_index + 1}-{e.end}", e.span_index, e.support_index, e.magnitude_N)
        for e in end_shears(result)
        if supports[e.support_index] != SupportType.FREE
    )
    return Actions(steps, tuple(moments), shears)


def settle_section(
    strip: SlabStrip,
    rules: SlabRules,
    a: MomentAction,
    redistribution_percent: float,
    outer_bar_mm: float = 0.0,
) -> SlabSection:
    """Flexure and bars, with d recomputed for the bar chosen (as beams, spec 05). Where
    the choice flips between two sizes, the pass with the larger bar is kept: its d is the
    smaller, so the bars chosen at it are conservative. `outer_bar_mm`: the bars of a layer
    nearer the face (two-way slabs: the short-span bars), 0 for the outer layer."""
    phi, tried, c = strip.assumed_bar_mm, set[float](), strip.cover_mm + outer_bar_mm
    for _ in range(MAX_DEPTH_PASSES):
        d = strip.thickness_mm - c - phi / 2
        flexure, as_req = rules.flexure(strip, a, d)
        bar_steps, bars = (
            ((), None)
            if as_req is None
            else rules.main_bars(strip, a.location, d, as_req, redistribution_percent)
        )
        if bars is None or bars.diameter_mm == phi:
            break
        if bars.diameter_mm < phi and bars.diameter_mm in tried:
            break
        tried.add(phi)
        phi = bars.diameter_mm
    prefix = f"slab.{strip.element_id}.geometry.{a.location}"
    geometry = [
        trace.step(
            id=f"{prefix}.d",
            group="geometry",
            title="Effective depth",
            clause=GEOMETRY_CLAUSE,
            formula="d = h - c - φx - φ/2" if outer_bar_mm else "d = h - c - φ/2",
            template=("{h} - {c} - {o} - {phi} / 2" if outer_bar_mm else "{h} - {c} - {phi} / 2"),
            values={"h": strip.thickness_mm, "c": strip.cover_mm, "o": outer_bar_mm, "phi": phi},
            value=d,
            unit="mm",
        )
    ]
    if bars is not None:
        geometry.append(
            trace.step(
                id=f"{prefix}.bar_size",
                group="geometry",
                title="Bar size chosen not larger than the size used for d",
                clause=GEOMETRY_CLAUSE,
                formula="φ chosen ≤ φ used",
                template="{c} ≤ {u}",
                values={"u": phi, "c": bars.diameter_mm},
                value=bars.diameter_mm,
                unit="mm",
                limit=phi,
                comparator="<=",
            )
        )
    return SlabSection(a, d, as_req, bars, (*geometry, *flexure, *bar_steps))
