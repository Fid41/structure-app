"""Strap footings (spec 22 step 2c, unit 5.6): a boundary column on a pad flush at the site
boundary, tied by a strap beam to an interior column on its own pad. Code-agnostic: both
pads through the code's pad rules, the strap beam through the code's beam rules.

Statics along the strap, x from the boundary (founder): the boundary column at x1 = c1/2,
its pad L1 long (flush), centroid e = L1/2 - x1 from the column; the interior column at
x2 = x1 + l. Moments about the interior column: R1 (l - e) = P1 l + |My1| + |My2| + strap
self-weight term: the column moments along the strap are taken in the sense that increases
R1, never to reduce it. The boundary pad has a uniform pressure and is designed as a strip
under the strap (a run of L1 per metre); B1 ≥ L1 (practice, VERIFY), the most compact:
the first L1 in 50 mm steps needing no more width than L1. The interior pad is designed
for the full P2 without the relief ΔP = R1 - P1 (conservative). The strap beam does not
bear on the soil; it is designed alone (the pad not counted as a flange) for the largest
hogging moment along it and the largest |V| from the boundary column's inner face
outwards; its depth is at least the boundary pad's thickness (stiffness, practice,
VERIFY) and its width the column's width across the strap.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from engine.analysis.beam_model import SupportType
from engine.calc_trace import CalcStep, trace
from engine.calc_trace.display import utilisation
from engine.codes.base import DesignCode
from engine.design.beam_geometry import BeamSection, Links
from engine.design.beam_sections import Detailing
from engine.design.combined import CombinedColumn
from engine.design.errors import DesignInputError
from engine.design.pad import PadLoads, PadSoil, PLAN_STEP_mm, STRIP_RUN_mm
from engine.design.pad_rules import PadRequest, PadResult, PadRules
from engine.design.quick_beam_codes import QuickBeamCode
from engine.design.suggestions import SectionCase, ShearCase
from engine.detailing.slab_bars import BarSpacing
from engine.units import mm_to_m, n_to_kn, nmm_to_knm

GROUP = "strap"
PINNED_ENDS = (SupportType.PINNED, SupportType.PINNED)  # for the span/depth literal only
CLAUSE = "Strap footing statics (practice)"
STRAP_H_STEP_mm = 50.0
STRAP_H_MAX_mm = 2000.0  # search limit (practice)
STRAP_H_FIRST_mm = 500.0  # strap depth assumed for its weight in R1 before it is designed
ASSUMPTIONS = (
    "Strap beam does not bear on the soil; column moments along the strap taken in the sense "
    "that increases R1; interior pad designed for P2 without the relief ΔP (conservative); "
    "moments across the strap not taken into the boundary pad pressure"
)


@dataclass(frozen=True)
class StrapInputs:
    element_id: str
    boundary: CombinedColumn  # along = column dimension along the strap
    interior: CombinedColumn
    spacing_mm: float  # l, column centres
    soil: PadSoil
    concrete_unit_weight_kN_per_m3: float
    dead_factors: tuple[float, ...]  # γG of each ULS case (strap self-weight)
    min_gap_mm: float  # pads closer than this: use a combined footing
    given_pad_mm: tuple[float | None, float | None, float | None] = (None, None, None)
    given_beam_mm: tuple[float | None, float | None] = (None, None)  # b, h
    given_pad_bars: tuple[BarSpacing | None, BarSpacing | None] = (None, None)
    given_interior_mm: tuple[float | None, float | None, float | None] = (None, None, None)
    given_interior_bars: tuple[BarSpacing | None, BarSpacing | None] = (None, None)
    min_thickness_mm: tuple[float | None, float | None] = (None, None)  # boundary, interior


@dataclass(frozen=True)
class StrapForces:
    case: str
    r1_N: float
    p1_N: float
    l1_mm: float
    g_N_per_mm: float
    couple_Nmm: float
    x1_mm: float
    x2_mm: float
    x_end_mm: float  # strap self-weight from L1 to here (interior column face)

    def shear(self, x: float) -> float:
        w = self.r1_N / self.l1_mm
        v = w * min(x, self.l1_mm) - (self.p1_N if x > self.x1_mm else 0.0)
        return v - self.g_N_per_mm * max(0.0, min(x, self.x_end_mm) - self.l1_mm)

    def moment(self, x: float) -> float:
        w, l1 = self.r1_N / self.l1_mm, self.l1_mm
        m = w * x * x / 2 if x <= l1 else self.r1_N * (x - l1 / 2)
        if x > self.x1_mm:
            m -= self.p1_N * (x - self.x1_mm) + self.couple_Nmm
        return m - self.g_N_per_mm * max(0.0, x - l1) ** 2 / 2


@dataclass(frozen=True)
class StrapDesign:
    steps: tuple[CalcStep, ...]
    pads: tuple[tuple[float, float, float], tuple[float, float, float]]  # boundary, interior
    beam_mm: tuple[float, float]
    status: str
    bars: dict[str, str]  # boundary x/y, interior x/y, strap top
    utilisation: float | None


def r1(i: StrapInputs, l1_mm: float, p1_N: float, g_N_per_mm: float) -> float:
    """Boundary pad reaction from moments about the interior column."""
    x1, span_l = i.boundary.along_mm / 2, i.spacing_mm
    e = l1_mm / 2 - x1
    x_end = x1 + span_l - i.interior.along_mm / 2
    span = max(0.0, x_end - l1_mm)
    couple = abs(i.boundary.loads.My_Nmm) + abs(i.interior.loads.My_Nmm)
    weight = g_N_per_mm * span * (x1 + span_l - (l1_mm + x_end) / 2)
    return (p1_N * span_l + couple + weight) / (span_l - e)


def design_strap(
    i: StrapInputs, code: DesignCode, pads: PadRules, beams: QuickBeamCode, detailing: Detailing
) -> StrapDesign:
    b_mm = i.given_beam_mm[0] or i.boundary.across_mm
    g_sls = 0.0  # the strap's weight is taken by the interior pad (conservative there)
    loads = i.boundary.loads
    sls = (("Gk + Qk", loads.gk_N + loads.qk_N), ("Gk", loads.gk_N))

    def boundary_pad(
        l1: float, width_mm: float | None, strap_h: float
    ) -> tuple[PadResult, tuple[float, float, float]]:
        """The boundary pad as a strip under the strap, a run of L1 (loads per metre); the
        ULS reaction includes the strap's self-weight at depth `strap_h`."""
        reaction = {name: r1(i, l1, p, g_sls) for name, p in sls}
        g = b_mm * strap_h * i.concrete_unit_weight_kN_per_m3 * 1e-6
        uls = tuple(
            (name, r1(i, l1, n, g * f) / l1 * STRIP_RUN_mm)
            for (name, n), f in zip(loads.uls, i.dead_factors, strict=True)
        )
        per_m = PadLoads(
            reaction["Gk"] / l1 * STRIP_RUN_mm,
            (reaction["Gk + Qk"] - reaction["Gk"]) / l1 * STRIP_RUN_mm,
            uls,
            0.0,
            0.0,
        )
        given = (None, width_mm or i.given_pad_mm[1], i.given_pad_mm[2])
        request = PadRequest(
            f"{i.element_id}.boundary",
            per_m,
            i.soil,
            (STRIP_RUN_mm, b_mm),
            given,
            i.given_pad_bars,
            strip=True,
            min_thickness_mm=i.min_thickness_mm[0],
        )
        return pads.design(request)

    strap_h = i.given_beam_mm[1] or i.given_pad_mm[2] or STRAP_H_FIRST_mm
    start = i.given_pad_mm[0] or math.ceil(i.boundary.along_mm / PLAN_STEP_mm) * PLAN_STEP_mm
    # The most compact boundary pad: the first L1 (50 mm steps) at which the width needed is
    # no more than L1, then B1 = L1 (B1 ≥ L1, practice, VERIFY). A smallest-area rule would
    # pick L1 = the column (no lever arm, a very long pad along the boundary). The engineer's
    # L1 is used as given; the engineer's B1 is kept and L1 is the first whose pad passes.
    given_l1, given_b1 = i.given_pad_mm[0], i.given_pad_mm[1]
    best: tuple[float, float] | None = None  # L1, B1
    l1 = start
    while l1 < i.spacing_mm:
        pad, size = boundary_pad(l1, None, strap_h)
        best = (l1, given_b1 or max(size[1], l1))
        found = _passes(pad.steps) if given_b1 is not None else size[1] <= l1
        if given_l1 is not None or found:
            break
        l1 += PLAN_STEP_mm
    if best is None:
        raise DesignInputError(f"{i.element_id}: the columns are too close for a strap footing")
    l1, b1 = best
    pad1, size1 = boundary_pad(l1, b1, strap_h)
    interior, size2 = pads.design(
        PadRequest(
            f"{i.element_id}.interior",
            i.interior.loads,
            i.soil,
            (i.interior.along_mm, i.interior.across_mm),
            i.given_interior_mm,
            i.given_interior_bars,
            min_thickness_mm=i.min_thickness_mm[1],
        )
    )
    steps = [*_statics(i, l1, b1, b_mm), *pad1.steps, *interior.steps]
    x1 = i.boundary.along_mm / 2
    gap = x1 + i.spacing_mm - size2[0] / 2 - l1
    steps.append(
        trace.step(
            id=f"foundation.{i.element_id}.{GROUP}.gap",
            group=GROUP,
            title="Clear gap between the pads (else use a combined footing)",
            clause=CLAUSE,
            formula="gap = x2 - L2/2 - L1",
            template="",
            values={},
            value=gap,
            unit="mm",
            limit=i.min_gap_mm,
            comparator=">=",
        )
    )
    beam_steps, h_mm, top = _beam(i, code, beams, detailing, l1, b_mm, size1[2])
    if h_mm > strap_h:  # the strap is deeper than assumed: its weight raises R1
        pad1, size1 = boundary_pad(l1, b1, h_mm)
        beam_steps, h_mm, top = _beam(i, code, beams, detailing, l1, b_mm, size1[2])
        steps = [*_statics(i, l1, b1, b_mm), *pad1.steps, *interior.steps, steps[-1]]
    steps += beam_steps
    ratios = [
        r
        for s in steps
        if s.check is not None
        and s.check.strength
        and isinstance(s.value, float)
        and (r := utilisation(s.value, s.check.comparator, s.check.status, s.check.limit))
        is not None
    ]  # demand over capacity, either way round (the strap's VRd,max is a ≥ check)
    bars = {
        "boundary_x": pad1.bars[0],
        "boundary_y": pad1.bars[1],
        "interior_x": interior.bars[0],
        "interior_y": interior.bars[1],
        "strap_top": top,
    }
    return StrapDesign(
        tuple(steps),
        ((l1, b1, size1[2]), size2),
        (b_mm, h_mm),
        "pass" if _passes(steps) else "fail",
        bars,
        max(ratios, default=None),
    )


def _passes(steps: Sequence[CalcStep]) -> bool:
    return not any(s.check is not None and s.check.status == "fail" for s in steps)


def forces(i: StrapInputs, l1_mm: float, b_mm: float, h_mm: float) -> tuple[StrapForces, ...]:
    """ULS strap actions per case."""
    g = b_mm * h_mm * i.concrete_unit_weight_kN_per_m3 * 1e-6
    x1 = i.boundary.along_mm / 2
    x2 = x1 + i.spacing_mm
    couple = abs(i.boundary.loads.My_Nmm) + abs(i.interior.loads.My_Nmm)
    return tuple(
        StrapForces(
            name,
            r1(i, l1_mm, n, g * f),
            n,
            l1_mm,
            g * f,
            couple,
            x1,
            x2,
            x2 - i.interior.along_mm / 2,
        )
        for (name, n), f in zip(i.boundary.loads.uls, i.dead_factors, strict=True)
    )


def hogging(fs: tuple[StrapForces, ...]) -> tuple[str, float, float]:
    """(case, x, largest hogging moment as a positive value) along the strap."""
    found: list[tuple[str, float, float]] = []
    for f in fs:
        w = f.r1_N / f.l1_mm
        points = [f.x1_mm + 1e-6, f.l1_mm, f.x_end_mm, f.p1_N / w]
        found += [(f.case, x, -f.moment(x)) for x in points if f.x1_mm < x <= f.x_end_mm]
    case, x, m = max(found, key=lambda t: t[2])
    return case, x, max(m, 0.0)


def shear(fs: tuple[StrapForces, ...], c1_mm: float) -> tuple[str, float, float]:
    """(case, x, largest |V|) from the boundary column's inner face outwards."""
    found = [
        (f.case, x, abs(f.shear(x)))
        for f in fs
        for x in (f.x1_mm + c1_mm / 2, f.l1_mm, f.x_end_mm)
        if f.x1_mm + c1_mm / 2 <= x <= f.x_end_mm
    ]
    return max(found, key=lambda t: t[2])


def _statics(i: StrapInputs, l1: float, b1: float, b_mm: float) -> list[CalcStep]:
    key = f"foundation.{i.element_id}.{GROUP}"
    x1 = i.boundary.along_mm / 2
    e = l1 / 2 - x1
    note = trace.step(
        id=f"{key}.assumptions",
        group=GROUP,
        title="Strap footing",
        clause=CLAUSE,
        formula="",
        template="",
        values={},
        value=ASSUMPTIONS,
        unit="-",
    )
    geometry = trace.step(
        id=f"{key}.geometry",
        group=GROUP,
        title="Boundary pad and lever arms",
        clause=CLAUSE,
        formula="e = L1/2 - c1/2 (pad flush at the boundary)",
        template="L1 = {L1}, B1 = {B1}, l = {l}, e = {e}",
        values={"L1": l1, "B1": b1, "l": i.spacing_mm, "e": e},
        value=e,
        unit="mm",
    )
    loads = i.boundary.loads
    steps = [note, geometry]
    for k, (name, p) in enumerate((("Gk + Qk", loads.gk_N + loads.qk_N), ("Gk", loads.gk_N)), 1):
        steps.append(
            trace.step(
                id=f"{key}.sls{k}.R1",
                group=GROUP,
                title=f"Boundary pad reaction, {name}",
                clause=CLAUSE,
                formula="R1 = (P1 l + |My1| + |My2|) / (l - e)",
                template="R1 = ({P} × {l} + {M}) / ({l} - {e})",
                values={
                    "P": n_to_kn(p),
                    "l": mm_to_m(i.spacing_mm),
                    "M": nmm_to_knm(abs(loads.My_Nmm) + abs(i.interior.loads.My_Nmm)),
                    "e": mm_to_m(e),
                },
                value=n_to_kn(r1(i, l1, p, 0.0)),
                unit="kN",
            )
        )
    return steps


def _beam(
    i: StrapInputs,
    code: DesignCode,
    beams: QuickBeamCode,
    detailing: Detailing,
    l1: float,
    b_mm: float,
    pad_h_mm: float,
) -> tuple[list[CalcStep], float, str]:
    """The strap beam: the shallowest depth (from the pad thickness, 50 mm steps) passing."""
    key = f"foundation.{i.element_id}.{GROUP}"
    h_mm = i.given_beam_mm[1] or pad_h_mm
    while True:
        fs = forces(i, l1, b_mm, h_mm)
        m_case, m_x, m_hog = hogging(fs)
        v_case, v_x, v_max = shear(fs, i.boundary.along_mm)
        steps = [
            trace.step(
                id=f"{key}.stiffness",
                group=GROUP,
                title="Strap depth ≥ boundary pad thickness",
                clause="Practice (stiffness, VERIFY)",
                formula="h ≥ h1",
                template="",
                values={},
                value=h_mm,
                unit="mm",
                limit=pad_h_mm,
                comparator=">=",
            ),
            trace.step(
                id=f"{key}.M",
                group="flexure",
                title=f"Largest hogging moment along the strap at x = {m_x:.0f} mm ({m_case})",
                clause=CLAUSE,
                formula="statics: R1 uniform over L1, P1, self-weight, couples",
                template="",
                values={},
                value=nmm_to_knm(m_hog),
                unit="kN·m",
            ),
            trace.step(
                id=f"{key}.V",
                group="shear",
                title=f"Largest shear from the column face at x = {v_x:.0f} mm ({v_case})",
                clause=CLAUSE,
                formula="statics",
                template="",
                values={},
                value=n_to_kn(v_max),
                unit="kN",
            ),
        ]
        design, top = _beam_design(i, code, beams, detailing, b_mm, h_mm, m_hog, v_max)
        steps += design
        if _passes(steps) or i.given_beam_mm[1] is not None or h_mm >= STRAP_H_MAX_mm:
            return steps, h_mm, top
        h_mm += STRAP_H_STEP_mm


def _beam_design(
    i: StrapInputs,
    code: DesignCode,
    beams: QuickBeamCode,
    detailing: Detailing,
    b_mm: float,
    h_mm: float,
    m_Nmm: float,
    v_N: float,
) -> tuple[list[CalcStep], str]:
    """The strap's section and shear design, and its top bars' label ("" when none fit)."""
    eid = f"{i.element_id}.strap"
    inputs = beams.detailing_inputs(
        detailing.cover_mm,
        detailing.link_diameter_mm,
        detailing.aggregate_mm,
        detailing.min_main_bar_mm,
        detailing.bar_mark,
        detailing.max_main_bar_mm,
        detailing.layer_gap_mm,
    )
    designer = beams.section_designer(
        _quasi_permanent(i, code) if beams.uses_quasi_permanent_ratio else None
    )
    bar = detailing.main_bar_diameter_mm
    design = None
    section: BeamSection | None = None
    for _ in range(3):  # d from the bars chosen
        dd = h_mm - detailing.cover_mm - detailing.link_diameter_mm - bar / 2
        section = BeamSection(
            b_mm=b_mm,
            h_mm=h_mm,
            d_mm=dd,
            d2_mm=detailing.cover_mm + detailing.link_diameter_mm + bar / 2,
        )
        support = beams.span_support(PINNED_ENDS, 0)
        case = SectionCase(
            eid,
            "strap",
            "hogging",
            support,
            i.spacing_mm,
            section,
            beams.section_materials(),
            inputs,
            m_Nmm,
            code,
            designer,
        )
        design = designer(case)
        chosen = design.detailing.tension_bars if design.detailing else None
        if chosen is None or chosen.largest_mm == bar:
            break
        bar = chosen.largest_mm
    assert design is not None and section is not None
    # As provided, else As required where no bars fit (as beams): the section fails anyway
    det = design.detailing
    area = (det.as_prov_mm2 or det.as_design_mm2) if det else 0.0
    chosen = det.tension_bars if det else None
    top = chosen.label(beams.section_materials().bar_prefix(detailing.bar_mark)) if chosen else ""
    if area <= 0:
        return list(design.steps), top
    shear_case = ShearCase(
        eid,
        "strap",
        section,
        beams.shear_materials(),
        Links(detailing.link_diameter_mm, detailing.link_legs, detailing.cover_mm),
        v_N,
        area,
        code,
        beams.shear_designer(),
    )
    return [*design.steps, *beams.shear_designer()(shear_case).steps], top


def _quasi_permanent(i: StrapInputs, code: DesignCode) -> float:
    """(Gk + ψ2 Qk) / NEd of the boundary column, for crack control (as pads)."""
    quasi = [c for c in code.sls_combinations() if "quasi-permanent" in c.name]
    psi2 = quasi[0].factors["imposed"].adverse if quasi else 1.0
    loads = i.boundary.loads
    n_max = max(n for _, n in loads.uls)
    return min((loads.gk_N + psi2 * loads.qk_N) / n_max, 1.0) if n_max > 0 else 1.0
