"""Back span of a cantilever slab (spec 19 step 3a-3, founder decisions).

The back slab is checked as a 1 m strip simply supported between the cantilever's beam and
the support opposite it, carrying only its favourable dead load (γG,inf × Gk, imposed at its
favourable factor) while the cantilever carries its full ULS load and tip loads. From
statics (each code's dead + imposed ULS combinations, the worst kept):

    M = n leff²/2 + Σ γ P leff        (cantilever root)
    R = w L/2 - M/L                    (far support; < 0 is uplift)
    x = L - 2R/w, or L where R ≤ 0     (hogging length from the beam: top steel)

Continuity beyond the far support and two-way action are ignored (conservative for uplift).
On uplift the check fails with suggestions (thicker back slab, shorter projection), each
re-checked for uplift, and a warning: the takedown passes no uplift to the far support.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import JsonValue

from engine.calc_trace import CalcStep, Suggestion, trace
from engine.codes.base import DesignCode
from engine.design.slab_strip import MAX_SUGGESTED_THICKNESS_MM, THICKNESS_STEP_MM, TipLoad
from engine.units import mm_to_m, n_per_mm_to_kn_per_m, n_to_kn, nmm_to_knm

# VERIFY: back-span strip model (simply supported, γG,inf on the back span) is the
# founder's rule; confirm against a published treatment of cantilever uplift.
BACK_SPAN_CLAUSE = "Cantilever back span at γG,inf (founder rule, spec 19 step 3a-3)"
EXTENT_CLAUSE = "Hogging length of the back span from statics (founder rule)"
STRIP_WIDTH_MM = 1000.0
PROJECTION_STEP_MM = 25.0


@dataclass(frozen=True)
class BackSpan:
    """A cantilever slab and its back slab, per 1 m strip (loads N/mm², lengths mm)."""

    back_id: str
    cantilever_id: str
    beam_id: str
    far_ids: tuple[str, ...]  # beams/walls along the back slab's far side
    span_mm: float  # back span, beam to far support
    back_thickness_mm: float
    back_gk_N_per_mm2: float  # besides self-weight
    back_qk_N_per_mm2: float
    unit_weight_N_per_mm3: float
    leff_mm: float
    projection_mm: float
    side: str
    cantilever_gk_N_per_mm2: float  # incl. self-weight
    cantilever_qk_N_per_mm2: float
    tips: tuple[TipLoad, ...] = ()


@dataclass(frozen=True)
class _Case:
    name: str
    clause: str
    g_inf: float
    q_inf: float
    g_sup: float
    q_sup: float


@dataclass(frozen=True)
class _Statics:
    case: _Case
    w_back_N_per_mm: float
    w_cantilever_N_per_mm: float
    tip_N: float
    moment_Nmm: float
    reaction_N_per_mm: float  # per mm of edge (N per m strip / 1000)


@dataclass(frozen=True)
class BackSpanCheck:
    steps: tuple[CalcStep, ...]
    extent_mm: float
    reaction_N_per_mm: float
    suggestions: tuple[tuple[Suggestion, JsonValue], ...] = ()
    warning: str | None = None


def _cases(code: DesignCode) -> list[_Case]:
    return [
        _Case(
            c.name,
            c.clause,
            c.factors["dead"].beneficial,
            c.factors["imposed"].beneficial,
            c.factors["dead"].adverse,
            c.factors["imposed"].adverse,
        )
        for c in code.uls_combinations()
        if {"dead", "imposed"} <= set(c.factors)
    ]


def _statics(strip: BackSpan, case: _Case, thickness_mm: float, projection_mm: float) -> _Statics:
    gk_back = strip.back_gk_N_per_mm2 + thickness_mm * strip.unit_weight_N_per_mm3
    w_back = (case.g_inf * gk_back + case.q_inf * strip.back_qk_N_per_mm2) * STRIP_WIDTH_MM
    w_c = (
        case.g_sup * strip.cantilever_gk_N_per_mm2 + case.q_sup * strip.cantilever_qk_N_per_mm2
    ) * STRIP_WIDTH_MM
    tip = sum(
        (case.g_sup if t.action == "dead" else case.q_sup) * t.value_N_per_mm * STRIP_WIDTH_MM
        for t in strip.tips
    )
    leff = strip.leff_mm - strip.projection_mm + projection_mm  # leff = projection + a fixed part
    moment = w_c * leff**2 / 2 + tip * leff
    reaction = w_back * strip.span_mm / 2 - moment / strip.span_mm
    return _Statics(case, w_back, w_c, tip, moment, reaction / STRIP_WIDTH_MM)


def _worst(
    strip: BackSpan, cases: Sequence[_Case], thickness_mm: float, projection_mm: float
) -> _Statics:
    return min(
        (_statics(strip, c, thickness_mm, projection_mm) for c in cases),
        key=lambda s: s.reaction_N_per_mm,
    )


def check_back_span(strip: BackSpan, code: DesignCode, location: str) -> BackSpanCheck:
    cases = _cases(code)
    s = _worst(strip, cases, strip.back_thickness_mm, strip.projection_mm)
    far = ", ".join(strip.far_ids) or "the far support"
    prefix = f"slab.{strip.back_id}.analysis.{location}"
    reaction = s.reaction_N_per_mm * STRIP_WIDTH_MM  # N per m strip
    extent = strip.span_mm if reaction <= 0 else strip.span_mm - 2 * reaction / s.w_back_N_per_mm
    leff = strip.leff_mm
    steps = (
        trace.step(
            id=f"{prefix}.assumption",
            group="analysis",
            title=f"Back span of cantilever slab {strip.cantilever_id}",
            clause=BACK_SPAN_CLAUSE,
            formula="Back span check",
            template="",
            values={},
            value=(
                f"{strip.back_id} as a 1 m strip simply supported on {strip.beam_id} and {far} "
                f"(L = {mm_to_m(strip.span_mm):.2f} m) at its favourable dead load, "
                f"{strip.cantilever_id} at full ULS ({s.case.name}); continuity beyond {far} "
                "and two-way action ignored (conservative)"
            ),
            unit="-",
        ),
        trace.step(
            id=f"{prefix}.w_back",
            group="analysis",
            title=f"Load on the back span ({strip.back_id}, favourable)",
            clause=s.case.clause,
            formula="w = γG,inf × (h γc + gk) + γQ,inf × qk",
            template="{g} × ({h} × {gc} + {gk}) + {q} × {qk}",
            values={
                "g": s.case.g_inf,
                "h": mm_to_m(strip.back_thickness_mm),
                "gc": strip.unit_weight_N_per_mm3 * 1e6,
                "gk": strip.back_gk_N_per_mm2 * 1e3,
                "q": s.case.q_inf,
                "qk": strip.back_qk_N_per_mm2 * 1e3,
            },
            value=n_per_mm_to_kn_per_m(s.w_back_N_per_mm),
            unit="kN/m",
            decimals=2,
        ),
        trace.step(
            id=f"{prefix}.n_cantilever",
            group="analysis",
            title=f"Load on the cantilever ({strip.cantilever_id}, full ULS)",
            clause=s.case.clause,
            formula="n = γG × gk + γQ × qk (gk incl. self-weight)",
            template="{g} × {gk} + {q} × {qk}",
            values={
                "g": s.case.g_sup,
                "gk": strip.cantilever_gk_N_per_mm2 * 1e3,
                "q": s.case.q_sup,
                "qk": strip.cantilever_qk_N_per_mm2 * 1e3,
            },
            value=n_per_mm_to_kn_per_m(s.w_cantilever_N_per_mm),
            unit="kN/m",
            decimals=2,
        ),
        trace.step(
            id=f"{prefix}.m_root",
            group="analysis",
            title=f"Cantilever moment at {strip.beam_id}",
            clause=BACK_SPAN_CLAUSE,
            formula="M = n leff²/2 + P leff",
            template="{n} × {l}² / 2 + {p} × {l}",
            values={
                "n": n_per_mm_to_kn_per_m(s.w_cantilever_N_per_mm),
                "l": mm_to_m(leff),
                "p": n_to_kn(s.tip_N),
            },
            value=nmm_to_knm(s.moment_Nmm),
            unit="kN·m",
            decimals=2,
        ),
        trace.step(
            id=f"{prefix}.r_far",
            group="analysis",
            title=f"Reaction at {far} (no uplift)",
            clause=BACK_SPAN_CLAUSE,
            formula="R = w L/2 - M/L ≥ 0",
            template="{w} × {L} / 2 - {m} / {L}",
            values={
                "w": n_per_mm_to_kn_per_m(s.w_back_N_per_mm),
                "L": mm_to_m(strip.span_mm),
                "m": nmm_to_knm(s.moment_Nmm),
            },
            value=n_to_kn(reaction),
            unit="kN/m",
            decimals=2,
            limit=0.0,
            comparator=">=",
        ),
        trace.step(
            id=f"{prefix}.extent",
            group="analysis",
            title=f"Top steel length into {strip.back_id} from the {strip.beam_id} centreline",
            clause=EXTENT_CLAUSE,
            formula="x = L - 2R/w (R > 0); x = L (R ≤ 0)",
            template="{L} - 2 × {r} / {w}" if reaction > 0 else "{L}",
            values={
                "L": mm_to_m(strip.span_mm),
                "r": n_to_kn(reaction),
                "w": n_per_mm_to_kn_per_m(s.w_back_N_per_mm),
            },
            value=mm_to_m(extent),
            unit="m",
            decimals=3,
        ),
    )
    if reaction >= 0:
        return BackSpanCheck(steps, extent, s.reaction_N_per_mm)
    warning = (
        f"Uplift at {far}: {strip.back_id} lifts off under cantilever slab {strip.cantilever_id} "
        f"(R = {n_to_kn(reaction):.2f} kN/m at ULS, {strip.back_id} at its favourable dead load); "
        f"the takedown passes no uplift to {far} and its columns"
    )
    return BackSpanCheck(
        steps,
        extent,
        s.reaction_N_per_mm,
        _suggestions(strip, cases, f"{prefix}.r_far", far),
        warning,
    )


def _suggestions(
    strip: BackSpan, cases: Sequence[_Case], check_id: str, far: str
) -> tuple[tuple[Suggestion, JsonValue], ...]:
    found: list[tuple[Suggestion, JsonValue]] = []
    h = strip.back_thickness_mm + THICKNESS_STEP_MM
    while h <= MAX_SUGGESTED_THICKNESS_MM:
        r = _worst(strip, cases, h, strip.projection_mm).reaction_N_per_mm
        if r >= 0:
            message = (
                f"Increase {strip.back_id} thickness from {strip.back_thickness_mm:g} to {h:g} mm "
                f"(no uplift at {far}: R = {n_per_mm_to_kn_per_m(r):.2f} kN/m); re-run design"
            )
            action = _action([strip.back_id], "thickness_mm", h)
            found.append((Suggestion(message, "thickness_mm", h, (check_id,)), action))
            break
        h += THICKNESS_STEP_MM
    p = math.ceil(strip.projection_mm / PROJECTION_STEP_MM - 1) * PROJECTION_STEP_MM
    while p >= PROJECTION_STEP_MM:
        r = _worst(strip, cases, strip.back_thickness_mm, p).reaction_N_per_mm
        if r >= 0:
            message = (
                f"Reduce {strip.cantilever_id} projection from {strip.projection_mm:g} to {p:g} mm "
                f"(no uplift at {far}: R = {n_per_mm_to_kn_per_m(r):.2f} kN/m); re-run design"
            )
            value: JsonValue = {"projection_mm": p, "side": strip.side}
            action = _action([strip.cantilever_id], "cantilever", value)
            found.append((Suggestion(message, "cantilever", p, (check_id,)), action))
            break
        p -= PROJECTION_STEP_MM
    return tuple(found)


def _action(ids: list[str], field: str, value: JsonValue) -> JsonValue:
    element_ids: list[JsonValue] = list(ids)
    return {"kind": "set_property", "element_ids": element_ids, "field": field, "value": value}
