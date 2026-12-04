"""Two-way slab panel design (spec 19 step 2b), code-agnostic orchestration.

Moments β n lx² and shears βv n lx per metre width, coefficients from the code's
`PanelRules` (restrained panel, or simply supported where a condition fails: founder).
Short-span bars are the outer layer: dx = h - c - φx/2, dy = h - c - φx - φy/2 (φx the
largest short-span bar chosen). Flexure, bars, shear, span/depth on lx and nominal top
steel come from the code's one-way `SlabRules`; corner torsion steel from `PanelRules`.
"""

from dataclasses import dataclass, replace
from typing import Literal, Protocol, Self

from engine.calc_trace import CalcStep, DesignResult, trace
from engine.codes.shared import two_way_coefficients as tw
from engine.codes.shared.two_way_coefficients import PanelCoefficients
from engine.design.beam_geometry import Face
from engine.design.errors import DesignInputError
from engine.design.slab_strip import (
    MomentAction,
    SlabRules,
    SlabSection,
    SlabStrip,
    SpanKind,
    Steps,
    load_steps,
    self_weight_N_per_mm2,
    settle_section,
    suggestions,
)
from engine.detailing.slab_bars import SLAB_BAR_DIAMETERS_MM, SLAB_SPACINGS_MM
from engine.units import mm_to_m, n_per_mm2_to_kn_per_m2, n_to_kn, nmm_to_knm

TWO_WAY_MAX_RATIO = 2.0  # ly/lx above 2: designed as a one-way strip (founder)
Direction = Literal["x", "y"]
_MET = {True: "met", False: "not met"}
_KIND: dict[int, SpanKind] = {0: "simple", 1: "end", 2: "interior"}


@dataclass(frozen=True)
class PanelEdge:
    """A side of the panel. A continuous edge carries the adjacent panel's characteristic
    loads (dead including its self-weight) and its span perpendicular to this edge."""

    label: str  # the beam or wall along it, used in step ids
    is_short: bool
    condition: Literal["continuous", "discontinuous"]
    neighbour_gk_N_per_mm2: float | None = None
    neighbour_qk_N_per_mm2: float | None = None
    neighbour_span_mm: float | None = None


@dataclass(frozen=True)
class SlabPanel:
    """`gk_N_per_mm2` is the dead load besides self-weight; edges in order round the panel
    (short and long alternating), so corner k lies between edges k and k + 1."""

    element_id: str
    lx_mm: float
    ly_mm: float
    edges: tuple[PanelEdge, ...]
    thickness_mm: float
    gk_N_per_mm2: float
    qk_N_per_mm2: float
    concrete_unit_weight_kN_per_m3: float
    cover_mm: float
    bar_sizes_mm: tuple[float, ...] = SLAB_BAR_DIAMETERS_MM
    spacings_mm: tuple[float, ...] = SLAB_SPACINGS_MM
    assumed_bar_mm: float = 12.0
    bar_mark: str = "Y"

    def __post_init__(self) -> None:
        shorts = [e.is_short for e in self.edges]
        if len(shorts) != 4 or shorts[0] == shorts[1] or shorts[:2] != shorts[2:]:
            raise DesignInputError("a panel has four edges, short and long alternating")
        if len({e.label for e in self.edges}) != 4:
            raise DesignInputError("panel edge labels must differ")
        if not 0 < self.lx_mm <= self.ly_mm:
            raise DesignInputError("lx is the shorter span: 0 < lx ≤ ly")
        if self.ratio > TWO_WAY_MAX_RATIO:
            raise DesignInputError(
                f"ly/lx = {self.ratio:.2f} > {TWO_WAY_MAX_RATIO:g}: design as a one-way strip"
            )
        self.strip()  # checks thickness, loads and cover

    @property
    def ratio(self) -> float:
        return self.ly_mm / self.lx_mm

    def strip(self) -> SlabStrip:
        """The panel as a strip spanning lx, for the code's one-way section rules."""
        return SlabStrip(
            self.element_id,
            (self.lx_mm,),
            "discontinuous",
            "discontinuous",
            self.thickness_mm,
            self.gk_N_per_mm2,
            self.qk_N_per_mm2,
            self.concrete_unit_weight_kN_per_m3,
            self.lx_mm * self.ly_mm,
            self.cover_mm,
            self.bar_sizes_mm,
            self.spacings_mm,
            self.assumed_bar_mm,
            self.bar_mark,
        )


@dataclass(frozen=True)
class PanelBasis:
    """What the code decided: method steps (conditions, n), coefficients and citations."""

    steps: Steps
    restrained: bool
    n_N_per_mm2: float
    coefficients: PanelCoefficients
    moment_clause: str
    shear_clause: str
    warnings: tuple[str, ...] = ()
    redistribution_percent: float = 0.0


@dataclass(frozen=True)
class PanelDesign:
    result: DesignResult
    sections: tuple[SlabSection, ...]
    warnings: tuple[str, ...]


class PanelRules(Protocol):
    """A design code's two-way slab rules."""

    @property
    def strip_rules(self) -> SlabRules: ...
    def with_grade(self, grade_MPa: float) -> Self: ...
    def basis(self, panel: SlabPanel, gk_N_per_mm2: float) -> PanelBasis: ...
    def torsion(
        self,
        panel: SlabPanel,
        corner: str,
        discontinuous_edges: int,
        mid_as_mm2: float,
        d_mm: float,
        redistribution_percent: float,
    ) -> Steps: ...


@dataclass(frozen=True)
class Condition:
    """A restrained-panel condition, printed met / not met by the code's rules."""

    key: str
    title: str
    met: bool
    text: str


def panel_conditions(
    panel: SlabPanel,
    gk_N_per_mm2: float,
    load_difference_ratio: float,
    span_difference_ratio: float,
) -> tuple[Condition, ...]:
    """Adjacent panels' loads (gk + qk) and spans perpendicular to each continuous edge
    within the tolerances (fractions of this panel's), and corners held down (met: torsion
    steel is provided)."""
    own_load, found = gk_N_per_mm2 + panel.qk_N_per_mm2, list[Condition]()
    for edge in (e for e in panel.edges if e.condition == "continuous"):
        g, q, span = (
            edge.neighbour_gk_N_per_mm2,
            edge.neighbour_qk_N_per_mm2,
            edge.neighbour_span_mm,
        )
        if g is None or q is None or span is None:
            raise DesignInputError(
                f"{panel.element_id}: continuous edge {edge.label} needs the adjacent "
                "panel's loads and span"
            )
        own_span = panel.ly_mm if edge.is_short else panel.lx_mm
        load_ok = abs(g + q - own_load) <= load_difference_ratio * own_load
        span_ok = abs(span - own_span) <= span_difference_ratio * own_span
        loads = f"{n_per_mm2_to_kn_per_m2(g + q):.2f} vs {n_per_mm2_to_kn_per_m2(own_load):.2f}"
        found += [
            Condition(
                f"two_way.{edge.label}.load",
                f"Condition at edge {edge.label}: adjacent loads approximately equal "
                f"(gk + qk within {load_difference_ratio * 100:g} %, practice value)",
                load_ok,
                f"{loads} kN/m²: {_MET[load_ok]}",
            ),
            Condition(
                f"two_way.{edge.label}.span",
                f"Condition at edge {edge.label}: adjacent span perpendicular to the edge "
                f"within {span_difference_ratio * 100:g} %",
                span_ok,
                f"{span:.0f} vs {own_span:.0f} mm: {_MET[span_ok]}",
            ),
        ]
    corners = "Condition: corners held down, torsion steel provided"
    found.append(
        Condition("two_way.corners", corners, True, "met (torsion steel provided at the corners)")
    )
    return tuple(found)


def panel_coefficients(
    panel: SlabPanel, tables: tw.TwoWayTables, restrained: bool
) -> tuple[str, PanelCoefficients]:
    """The panel's Table 3.14 case and its coefficients (restrained), or Table 3.13."""
    short = sum(e.condition == "discontinuous" for e in panel.edges if e.is_short)
    long_ = sum(e.condition == "discontinuous" for e in panel.edges) - short
    case = tw.panel_case_name(short, long_)
    if restrained:
        return case, tw.restrained(tables, case, panel.ratio)
    return case, tw.simply_supported(tables, panel.ratio)


def design_panel(panel: SlabPanel, rules: PanelRules) -> PanelDesign:
    """Design the panel; a failing design gets thickness and grade suggestions, each
    verified by designing the panel again with it."""
    designed = _design(panel, rules)
    if designed.result.status == "pass":
        return designed

    def passes(thickness_mm: float, grade_MPa: float) -> bool:
        trial = replace(panel, thickness_mm=thickness_mm)
        return _design(trial, rules.with_grade(grade_MPa)).result.status == "pass"

    found = suggestions(designed.result, panel.thickness_mm, rules.strip_rules, passes)
    return replace(designed, result=replace(designed.result, suggestions=found))


def edge_location(edge: PanelEdge) -> str:
    return f"edge_{edge.label}"


def _moment_step(
    panel: SlabPanel, basis: PanelBasis, loc: str, face: Face, beta: float, title: str
) -> tuple[CalcStep, MomentAction]:
    m = beta * basis.n_N_per_mm2 * 1000.0 * panel.lx_mm**2  # per metre width
    step = trace.step(
        id=f"slab.{panel.element_id}.analysis.{loc}.M",
        group="analysis",
        title=title,
        clause=basis.moment_clause,
        formula="M = β n lx²",
        template="{b} × {n} × {lx}²",
        values={
            "b": beta,
            "n": n_per_mm2_to_kn_per_m2(basis.n_N_per_mm2),
            "lx": mm_to_m(panel.lx_mm),
        },
        value=nmm_to_knm(m),
        unit="kN·m",
    )
    return step, MomentAction(loc, face, 0, None, m, basis.moment_clause)


def _actions(
    panel: SlabPanel, basis: PanelBasis
) -> tuple[list[CalcStep], dict[str, tuple[Direction, MomentAction]]]:
    c, steps = basis.coefficients, list[CalcStep]()
    found: dict[str, tuple[Direction, MomentAction]] = {}
    for loc, d, beta, title in (
        ("x_span", "x", c.bsx, "Short-span moment at mid-span (βsx)"),
        ("y_span", "y", c.bsy, "Long-span moment at mid-span (βsy)"),
    ):
        step, action = _moment_step(panel, basis, loc, "sagging", beta, title)
        steps.append(step)
        found[loc] = (d, action)  # type: ignore[assignment]
    for edge in panel.edges:
        beta_neg = c.bsy_negative if edge.is_short else c.bsx_negative
        if not basis.restrained or edge.condition == "discontinuous" or beta_neg is None:
            continue
        name = "βsy" if edge.is_short else "βsx"
        title = f"Support moment at continuous edge {edge.label} ({name})"
        step, action = _moment_step(panel, basis, edge_location(edge), "hogging", beta_neg, title)
        steps.append(step)
        found[action.location] = ("y" if edge.is_short else "x", action)
    return steps, found


def _shear_N(panel: SlabPanel, basis: PanelBasis, edge: PanelEdge) -> tuple[float, CalcStep] | None:
    c, cont = basis.coefficients, edge.condition == "continuous" and basis.restrained
    if edge.is_short:
        beta, name = (c.bvy_continuous, "βvy") if cont else (c.bvy_discontinuous, "βvy")
    else:
        beta, name = (c.bvx_continuous, "βvx") if cont else (c.bvx_discontinuous, "βvx")
    if beta is None:
        return None
    v = beta * basis.n_N_per_mm2 * 1000.0 * panel.lx_mm
    kind = "continuous" if cont else "discontinuous"
    step = trace.step(
        id=f"slab.{panel.element_id}.analysis.{edge_location(edge)}.V",
        group="analysis",
        title=f"Shear at {kind} edge {edge.label} ({name})",
        clause=basis.shear_clause,
        formula="V = βv n lx",
        template="{b} × {n} × {lx}",
        values={
            "b": beta,
            "n": n_per_mm2_to_kn_per_m2(basis.n_N_per_mm2),
            "lx": mm_to_m(panel.lx_mm),
        },
        value=n_to_kn(v),
        unit="kN",
    )
    return v, step


def _design(panel: SlabPanel, rules: PanelRules) -> PanelDesign:
    strip, srules = panel.strip(), rules.strip_rules
    gk = panel.gk_N_per_mm2 + self_weight_N_per_mm2(strip)
    basis = rules.basis(panel, gk)
    red = basis.redistribution_percent
    steps = [*load_steps(strip, gk), *basis.steps]
    moment_steps, actions = _actions(panel, basis)
    steps += moment_steps
    sections = {
        loc: settle_section(strip, srules, a, red) for loc, (d, a) in actions.items() if d == "x"
    }
    outer = max((s.bars.diameter_mm for s in sections.values() if s.bars), default=0.0)
    outer = outer or strip.assumed_bar_mm
    for loc, (d, a) in actions.items():
        if d == "y":
            sections[loc] = settle_section(strip, srules, a, red, outer_bar_mm=outer)
    for section in sections.values():
        steps += section.steps
    for edge in panel.edges:
        shear = _shear_N(panel, basis, edge)
        source = (
            sections.get(edge_location(edge)) or sections["y_span" if edge.is_short else "x_span"]
        )
        area = source.bars.area_mm2_per_m if source.bars else source.as_req_mm2
        if shear and area:
            steps.append(shear[1])
            steps += srules.shear(strip, edge_location(edge), source.d_mm, shear[0], area)
    supported = sum(e.condition == "continuous" for e in panel.edges if not e.is_short)
    x_span = sections["x_span"]
    if x_span.bars and x_span.as_req_mm2:
        kind = _KIND[supported]
        steps += srules.deflection(strip, "x_span", kind, panel.lx_mm, x_span)
    for edge in panel.edges:
        span = sections["y_span" if edge.is_short else "x_span"]
        if (edge.condition == "discontinuous" or not basis.restrained) and span.bars:
            span_mm = panel.ly_mm if edge.is_short else panel.lx_mm
            area = span.bars.area_mm2_per_m
            steps += srules.nominal_top(strip, edge_location(edge), span_mm, area, red)
    steps += _torsion(panel, rules, basis, sections)
    prefix = srules.bar_prefix(panel.bar_mark)
    labels: dict[str, float | str] = {
        loc: s.bars.label(prefix) for loc, s in sections.items() if s.bars
    }
    result = DesignResult.from_steps(tuple(steps), (), labels)
    return PanelDesign(result, tuple(sections.values()), basis.warnings)


def _torsion(
    panel: SlabPanel, rules: PanelRules, basis: PanelBasis, sections: dict[str, SlabSection]
) -> Steps:
    """Corner torsion steel of a restrained panel, at each corner with a discontinuous
    edge, from the larger mid-span steel required. A simply supported panel gets none:
    its corners are free to lift (a note says so)."""
    if not basis.restrained:
        note = trace.step(
            id=f"slab.{panel.element_id}.detailing.corners",
            group="detailing",
            title="Corners",
            clause=basis.moment_clause,
            formula="no torsion steel (simply supported panel)",
            template="",
            values={},
            value="corners assumed free to lift; corner cracking possible",
            unit="-",
        )
        return (note,)
    spans = [sections[loc] for loc in ("x_span", "y_span")]
    required = [s.as_req_mm2 for s in spans if s.as_req_mm2]
    if not required:
        return ()
    steps: list[CalcStep] = []
    for k, edge in enumerate(panel.edges):
        nxt = panel.edges[(k + 1) % 4]
        count = (edge.condition == "discontinuous") + (nxt.condition == "discontinuous")
        if count:
            corner = f"corner_{edge.label}_{nxt.label}"
            d_mm = sections["x_span"].d_mm
            red = basis.redistribution_percent
            steps += rules.torsion(panel, corner, count, max(required), d_mm, red)
    return tuple(steps)
