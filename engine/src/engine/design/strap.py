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
from dataclasses import dataclass, field, replace

from pydantic import JsonValue

from engine.analysis.beam_model import SupportType
from engine.calc_trace import CalcStep, Suggestion, trace
from engine.calc_trace.display import utilisation
from engine.codes.base import DesignCode
from engine.design.beam_geometry import BeamSection, Face, Links
from engine.design.beam_sections import Detailing
from engine.design.combined import CombinedColumn
from engine.design.errors import DesignInputError
from engine.design.pad import Mat, PadLoads, PadSoil, PLAN_STEP_mm, STRIP_RUN_mm
from engine.design.pad_rules import PadRequest, PadResult, PadRules
from engine.design.quick_beam_codes import QuickBeamCode, SectionDesignLike
from engine.design.suggestions import SectionCase, ShearCase
from engine.detailing.bars import BAR_DIAMETERS_MM, BarArrangement
from engine.detailing.slab_bars import BarSpacing
from engine.units import mm_to_m, n_to_kn, nmm_to_knm

GROUP = "strap"
PINNED_ENDS = (SupportType.PINNED, SupportType.PINNED)  # for the span/depth literal only
CLAUSE = "Strap footing statics (practice)"
STRAP_H_STEP_mm = 50.0
STRAP_H_MAX_mm = 2000.0  # search limit (practice)
STRAP_H_FIRST_mm = 500.0
MIN_LINK_SPACING_mm = 75.0  # practical minimum link spacing (founder, VERIFY)
MIN_SPACING_ID = (
    "link_spacing_min"  # strap depth assumed for its weight in R1 before it is designed
)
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
    bars: dict[str, str]  # boundary x/y, interior x/y, strap top, bottom, links, side
    utilisation: float | None
    beam_bars: "StrapBars"
    pad_mats: tuple[tuple[Mat, ...], tuple[Mat, ...]]  # boundary (a strip), interior pad
    fixes: tuple[tuple[Suggestion, JsonValue], ...] = ()  # re-checked, with their edits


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
    i: StrapInputs,
    code: DesignCode,
    pads: PadRules,
    beams: QuickBeamCode,
    detailing: Detailing,
    fixes: bool = True,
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
    beam_steps, h_mm, top, beam_bars = _beam(i, code, beams, detailing, l1, b_mm, size1[2])
    if h_mm > strap_h:  # the strap is deeper than assumed: its weight raises R1
        pad1, size1 = boundary_pad(l1, b1, h_mm)
        beam_steps, h_mm, top, beam_bars = _beam(i, code, beams, detailing, l1, b_mm, size1[2])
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
        **beam_bars.labels(beams.section_materials().bar_prefix(detailing.bar_mark)),
    }
    made = StrapDesign(
        tuple(steps),
        ((l1, b1, size1[2]), size2),
        (b_mm, h_mm),
        "pass" if _passes(steps) else "fail",
        bars,
        max(ratios, default=None),
        beam_bars,
        (pad1.mats, interior.mats),
    )
    if not fixes:
        return made
    return replace(made, fixes=_link_fixes(i, code, pads, beams, detailing, made))


def _link_fixes(
    i: StrapInputs,
    code: DesignCode,
    pads: PadRules,
    beams: QuickBeamCode,
    detailing: Detailing,
    made: StrapDesign,
) -> tuple[tuple[Suggestion, JsonValue], ...]:
    """Links closer than the practical minimum: the shallowest deeper strap (the engineer's
    depth; the automatic depth already deepens) at which the strap passes. More legs or
    larger links would change the Beam detailing setting of every beam: not offered until
    a per-strap link override exists (deferred, founder)."""
    failing = tuple(s.id for s in made.steps if s.check is not None and s.check.status == "fail")
    if not any(x.endswith(MIN_SPACING_ID) for x in failing):
        return ()
    b, h = i.given_beam_mm[0], made.beam_mm[1]
    if i.given_beam_mm[1] is None:
        return ()
    step = int(STRAP_H_STEP_mm)
    for deeper in range(int(h) + step, int(STRAP_H_MAX_mm) + 1, step):
        deeper_i = replace(i, given_beam_mm=(b, deeper))
        if design_strap(deeper_i, code, pads, beams, detailing, fixes=False).status == "pass":
            message = f"Increase the {i.element_id} strap depth from {h:g} to {deeper} mm"
            size_mm: JsonValue = {"b_mm": b, "h_mm": float(deeper)}
            edit: JsonValue = {"kind": "set_property", "element_ids": [i.element_id],
                               "field": "strap_beam", "value": size_mm}  # fmt: skip
            text = f"{message}; {i.element_id} then passes"
            return ((Suggestion(text, "strap_beam", float(deeper), failing), edit),)
    return ()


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


@dataclass(frozen=True)
class StrapBars:
    """The strap beam's bars for the schedule (spec 25 step 2d)."""

    top: BarArrangement | None
    bottom: BarArrangement | None
    bottom_rule: str  # which of the four rules governed (founder)
    link_mm: float
    link_legs: int
    link_spacing_mm: float | None
    side_mm: float | None  # side-face bars (deep straps), each face
    side_per_face: int
    warnings: tuple[str, ...] = ()

    def labels(self, prefix: str) -> dict[str, str]:
        """Table labels of the bottom bars, links and side bars ("" where none)."""
        links = (
            f"φ{self.link_mm:g} @ {self.link_spacing_mm:g} ({self.link_legs} legs)"
            if self.link_spacing_mm
            else ""
        )
        side = f"{self.side_per_face}{prefix}{self.side_mm:g} each face" if self.side_mm else ""
        bottom = self.bottom.label(prefix) if self.bottom else ""
        return {"strap_bottom": bottom, "strap_links": links, "strap_side": side}

    def stored(self) -> dict[str, JsonValue]:
        return {
            "top": groups(self.top),
            "bottom": groups(self.bottom),
            "bottom_rule": self.bottom_rule,
            "link_mm": self.link_mm,
            "link_legs": self.link_legs,
            "link_spacing_mm": self.link_spacing_mm,
            "side_mm": self.side_mm,
            "side_per_face": self.side_per_face,
        }


def groups(a: BarArrangement | None, layer: int = 1) -> list[JsonValue]:
    """[count, diameter, layer] of each bar size and layer, tension face first (layer 1)."""
    if a is None:
        return []
    out: list[JsonValue] = [[a.count, a.diameter_mm, layer]]
    if a.extra_count:
        out.append([a.extra_count, a.extra_mm, layer])
    return out + groups(a.layer2, layer + 1)


def _beam(
    i: StrapInputs,
    code: DesignCode,
    beams: QuickBeamCode,
    detailing: Detailing,
    l1: float,
    b_mm: float,
    pad_h_mm: float,
) -> tuple[list[CalcStep], float, str, StrapBars]:
    """The strap beam: the shallowest depth (from the pad thickness, 50 mm steps) passing."""
    key = f"foundation.{i.element_id}.{GROUP}"
    h_mm = i.given_beam_mm[1] or pad_h_mm
    while True:
        fs = forces(i, l1, b_mm, h_mm)
        m_case, m_x, m_hog = hogging(fs)
        v_case, v_x, v_max = shear(fs, i.boundary.along_mm)
        s_case, s_x, m_sag = sagging(fs)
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
                id=f"{key}.M_sag",
                group="flexure",
                title=f"Largest sagging moment along the strap at x = {s_x:.0f} mm ({s_case})",
                clause=CLAUSE,
                formula="statics, every ULS case (0: no sagging)",
                template="",
                values={},
                value=nmm_to_knm(m_sag),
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
        design, top, bars = _Section(i, code, beams, detailing, b_mm, h_mm).run(m_hog, m_sag, v_max)
        steps += design
        if _passes(steps) or i.given_beam_mm[1] is not None or h_mm >= STRAP_H_MAX_mm:
            return steps, h_mm, top, bars
        h_mm += STRAP_H_STEP_mm


def sagging(fs: tuple[StrapForces, ...]) -> tuple[str, float, float]:
    """(case, x, largest sagging moment, 0 if none) along the strap: at the boundary column,
    the pad end, the interior column face and where the shear is zero beyond the pad."""
    found: list[tuple[str, float, float]] = []
    for f in fs:
        points = [f.x1_mm, f.l1_mm, f.x_end_mm]
        if f.g_N_per_mm > 0:
            points.append(f.l1_mm + (f.r1_N - f.p1_N) / f.g_N_per_mm)
        found += [(f.case, x, f.moment(x)) for x in points if 0 < x <= f.x_end_mm]
    case, x, m = max(found, key=lambda t: t[2])
    return case, x, max(m, 0.0)


@dataclass
class _Section:
    i: StrapInputs
    code: DesignCode
    beams: QuickBeamCode
    detailing: Detailing
    b_mm: float
    h_mm: float
    warnings: list[str] = field(default_factory=list)

    def _design(
        self, location: str, face: Face, m_Nmm: float
    ) -> tuple[SectionDesignLike, BeamSection]:
        """One section, d from the bars chosen (as beams)."""
        dt, beams = self.detailing, self.beams
        inputs = beams.detailing_inputs(
            dt.cover_mm,
            dt.link_diameter_mm,
            dt.aggregate_mm,
            dt.min_main_bar_mm,
            dt.bar_mark,
            dt.max_main_bar_mm,
            dt.layer_gap_mm,
        )
        designer = beams.section_designer(
            _quasi_permanent(self.i, self.code) if beams.uses_quasi_permanent_ratio else None
        )
        bar = dt.main_bar_diameter_mm
        design = None
        section: BeamSection | None = None
        for _ in range(3):
            to_bar = dt.cover_mm + dt.link_diameter_mm
            section = BeamSection(
                b_mm=self.b_mm, h_mm=self.h_mm, d_mm=self.h_mm - to_bar - bar / 2,
                d2_mm=to_bar + bar / 2,
            )  # fmt: skip
            case = SectionCase(
                f"{self.i.element_id}.strap", location, face,
                beams.span_support(PINNED_ENDS, 0), self.i.spacing_mm, section,
                beams.section_materials(), inputs, m_Nmm, self.code, designer,
            )  # fmt: skip
            design = designer(case)
            chosen = design.detailing.tension_bars if design.detailing else None
            if chosen is None or chosen.largest_mm == bar:
                break
            bar = chosen.largest_mm
        assert design is not None and section is not None
        return design, section

    def run(self, m_hog: float, m_sag: float, v_N: float) -> tuple[list[CalcStep], str, StrapBars]:
        """Top bars for the hogging, shear links, bottom bars (the largest of the founder's
        four rules) and side bars; the steps and the top bars' label ("" when none fit)."""
        dt, beams = self.detailing, self.beams
        prefix = beams.section_materials().bar_prefix(dt.bar_mark)
        hog, section = self._design("strap", "hogging", m_hog)
        det = hog.detailing
        top = det.tension_bars if det else None
        area = (det.as_prov_mm2 or det.as_design_mm2) if det else 0.0
        steps = list(hog.steps)
        spacing: float | None = None
        if area > 0:  # As provided, else required where no bars fit (the section fails)
            shear_case = ShearCase(
                f"{self.i.element_id}.strap", "strap", section, beams.shear_materials(),
                Links(dt.link_diameter_mm, dt.link_legs, dt.cover_mm), v_N, area, self.code,
                beams.shear_designer(),
            )  # fmt: skip
            sheared = beams.shear_designer()(shear_case)
            steps += sheared.steps
            spacing = beams.link_spacing_mm(sheared)
            if spacing is not None:
                steps.append(
                    trace.step(
                        id=f"foundation.{self.i.element_id}.{GROUP}.link_spacing_min",
                        group="shear",
                        title="Link spacing at least the practical minimum",
                        clause="Practice (VERIFY)",
                        formula="sv,prov ≥ 75 mm (else a deeper strap, more or larger links)",
                        template="",
                        values={},
                        value=spacing,
                        unit="mm",
                        limit=MIN_LINK_SPACING_mm,
                        comparator=">=",
                    )
                )
        sag, _ = self._design("strap_bottom", "sagging", m_sag)
        steps += sag.steps
        bottom, rule, more = self._bottom(m_sag, sag, det.compression_bars if det else None)
        steps += more
        side, per_face, more = self._side(top, bottom, m_hog > 0 or m_sag <= 0, m_sag > 0)
        steps += more
        bars = StrapBars(
            top, bottom, rule, dt.link_diameter_mm, dt.link_legs, spacing, side, per_face,
            tuple(self.warnings),
        )  # fmt: skip
        return steps, top.label(prefix) if top else "", bars

    def _bottom(
        self, m_sag: float, sag: SectionDesignLike, compression: BarArrangement | None
    ) -> tuple[BarArrangement | None, str, list[CalcStep]]:
        """The largest of (founder): the sagging bars, the hogging design's compression bars,
        the minimum steel on the bottom face (a strap cast on the ground can bear and reverse)
        and 2 hangers at the smallest main bar."""
        dt = self.detailing
        prefix = self.beams.section_materials().bar_prefix(dt.bar_mark)
        nominal = sag if m_sag <= 0 else self._design("strap_minimum", "sagging", 0.0)[0]
        options = (
            ("minimum steel (Table 3.25)", _tension(nominal)),
            ("sagging bars", _tension(sag) if m_sag > 0 else None),
            ("compression bars of the hogging design", compression),
            ("2 hangers at the smallest main bar", BarArrangement(2, dt.min_main_bar_mm)),
        )
        rule, best = "", None  # the largest; on a tie the first listed
        for name, a in options:
            if a is not None and (best is None or a.area_mm2 > best.area_mm2 + 1e-9):
                rule, best = name, a
        text = "; ".join(
            f"{name} {a.label(prefix)} ({a.area_mm2:.0f} mm²)" if a else f"{name}: none"
            for name, a in options
        )
        step = trace.step(
            id=f"foundation.{self.i.element_id}.{GROUP}.bottom_bars",
            group="detailing",
            title=f"Strap bottom bars: the largest, {rule} governs",
            clause="Practice (founder, VERIFY)",
            formula=text,
            template="",
            values={},
            value=best.label(prefix) if best else "none",
            unit="-",
        )
        return best, rule, [step]

    def _side(
        self, top: BarArrangement | None, bottom: BarArrangement | None, hog: bool, sag: bool
    ) -> tuple[float | None, int, list[CalcStep]]:
        """Over 2h/3 from the tension face; where the moment reverses, from both faces: the
        whole depth between the top and bottom bars (cl. 3.12.11.2.6)."""
        dt = self.detailing
        fy = self.beams.strengths_MPa[1]
        rule = self.code.beam_side_bars(self.b_mm, self.h_mm, fy)
        if rule is None:
            return None, 0, []
        if rule.warning is not None:
            self.warnings.append(f"{self.i.element_id} strap beam: {rule.warning}")
            note = trace.step(
                id=f"foundation.{self.i.element_id}.{GROUP}.side_bars",
                group="detailing", title=f"Side faces: {rule.warning}", clause=rule.clause,
                formula="", template="", values={}, value=rule.warning, unit="-",
            )  # fmt: skip
            return None, 0, [note]
        need = max(rule.min_diameter_mm, dt.min_main_bar_mm)
        size = next(d for d in BAR_DIAMETERS_MM if d >= need - 1e-9)
        inside = dt.cover_mm + dt.link_diameter_mm
        to_top, to_bottom = (inside + (a.diameter_mm if a else size) / 2 for a in (top, bottom))
        sb = rule.max_spacing_mm
        if hog and sag:
            where, count = (
                "both faces (the moment reverses)",
                "n = ⌈(h - top - bottom bars)/sb⌉ - 1",
            )
            per_face = math.ceil((self.h_mm - to_top - to_bottom) / sb - 1e-9) - 1
        else:
            where = "the top (tension) face" if hog else "the bottom (tension) face"
            count = "n = ⌈(zone - bars at the tension face)/sb⌉"
            per_face = math.ceil((rule.zone_mm - (to_top if hog else to_bottom)) / sb - 1e-9)
        per_face = max(1, per_face)
        prefix = self.beams.section_materials().bar_prefix(dt.bar_mark)
        step = trace.step(
            id=f"foundation.{self.i.element_id}.{GROUP}.side_bars",
            group="detailing",
            title=f"Side bars on each side face, over {rule.zone_mm:.0f} mm from {where}",
            clause=rule.clause,
            formula=f"{rule.formula} = {rule.min_diameter_mm:.1f}; {count}",
            template="",
            values={},
            value=f"{per_face}{prefix}{size:g} each face",
            unit="-",
        )
        return size, per_face, [step]


def _tension(design: SectionDesignLike) -> BarArrangement | None:
    det = design.detailing
    return det.tension_bars if det else None


def _quasi_permanent(i: StrapInputs, code: DesignCode) -> float:
    """(Gk + ψ2 Qk) / NEd of the boundary column, for crack control (as pads)."""
    quasi = [c for c in code.sls_combinations() if "quasi-permanent" in c.name]
    psi2 = quasi[0].factors["imposed"].adverse if quasi else 1.0
    loads = i.boundary.loads
    n_max = max(n for _, n in loads.uls)
    return min((loads.gk_N + psi2 * loads.qk_N) / n_max, 1.0) if n_max > 0 else 1.0
