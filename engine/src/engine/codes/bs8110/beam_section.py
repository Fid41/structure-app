"""BS 8110-1 beam section design: flexure → bar selection → deflection (unit 2.5b).

Wires the chosen bars into the deflection check (open item from unit 2.5a):
As,req = max(As from flexure, As,min), As,prov and As',prov from the selected bars.
Hanger bars are not selected, so As',prov is 0 unless compression steel is required
(conservative for MFc). Deflection is checked at the section that governs it: a span in
sagging, or the support of a cantilever in hogging. Shear is designed separately
(`beam_shear.design_shear`). The flexural utilisation As (from flexure) / As,prov is the
section's strength check (founder, 2026-11-14); minimum steel and spacing are detailing.
"""

from dataclasses import dataclass
from typing import get_args

from engine.calc_trace import CalcStep, trace
from engine.calc_trace.types import ResultStatus, status_from_steps
from engine.codes.bs8110 import factors as f
from engine.codes.bs8110.beam import BeamMaterials, BeamSection, Face, FlexureResult, design_flexure
from engine.codes.bs8110.beam_deflection import DeflectionResult, SupportCondition, check_deflection
from engine.codes.bs8110.beam_detailing import DetailingInputs, DetailingResult, check_detailing
from engine.codes.bs8110.code import BS8110
from engine.design.errors import DesignInputError
from engine.design.suggestions import SectionCase
from engine.detailing.bars import BarArrangement


@dataclass(frozen=True)
class SectionDesign:
    """`detailing` is None when flexure gives no valid area; `deflection` is None when
    no bars fit or the section does not govern deflection."""

    flexure: FlexureResult
    detailing: DetailingResult | None
    deflection: DeflectionResult | None
    utilisation: CalcStep | None = None

    @property
    def steps(self) -> tuple[CalcStep, ...]:
        own = () if self.utilisation is None else (self.utilisation,)
        rest = tuple(s for part in (self.detailing, self.deflection) if part for s in part.steps)
        return (*self.flexure.steps, *own, *rest)

    @property
    def status(self) -> ResultStatus:
        return status_from_steps(self.steps)


def design_section(
    *,
    element_id: str,
    location: str,
    face: Face,
    support: SupportCondition,
    span_mm: float,
    section: BeamSection,
    materials: BeamMaterials,
    inputs: DetailingInputs,
    moment_Nmm: float,
    code: BS8110,
    tension_bars: BarArrangement | None = None,
    governing_case: str = "",
) -> SectionDesign:
    """Design one section for `moment_Nmm` on `face`, then detail it and, where this
    section governs, check span/depth with the bars chosen. `tension_bars` replaces the
    automatic bar selection (see `check_detailing`); `governing_case` names the governing
    load arrangement in the design moment step."""
    flexure = design_flexure(
        element_id=element_id,
        location=location,
        face=face,
        section=section,
        materials=materials,
        moment_Nmm=moment_Nmm,
        code=code,
        governing_case=governing_case,
    )
    if flexure.as_req_mm2 is None:
        return SectionDesign(flexure, None, None)
    detailing = check_detailing(
        element_id=element_id,
        location=location,
        face=face,
        section=section,
        materials=materials,
        inputs=inputs,
        as_req_mm2=flexure.as_req_mm2,
        as2_req_mm2=flexure.as2_req_mm2,
        code=code,
        tension_bars=tension_bars,
    )
    utilisation = _utilisation(element_id, location, flexure.as_req_mm2, detailing, code)
    governs_deflection = (face == "sagging") != (support == "cantilever")
    # Span/depth uses As,req = As from flexure (the steel required for the design moment),
    # not max(As, As,min): BS 8110-1 Table 3.10 / EN 1992-1-1 cl. 7.4.2 (founder, 2026-12-08).
    # A section with no design moment (nominal, As = 0) has no span/depth check, as slabs.
    if detailing.tension_bars is None or not governs_deflection or flexure.as_req_mm2 <= 0:
        return SectionDesign(flexure, detailing, None, utilisation)
    deflection = check_deflection(
        element_id=element_id,
        location=location,
        support=support,
        span_mm=span_mm,
        section=section,
        materials=materials,
        moment_Nmm=moment_Nmm,
        as_req_mm2=flexure.as_req_mm2,
        as_prov_mm2=detailing.as_prov_mm2,
        as2_prov_mm2=detailing.as2_prov_mm2,
        code=code,
    )
    return SectionDesign(flexure, detailing, deflection, utilisation)


def _utilisation(
    element_id: str, location: str, as_flexure_mm2: float, detailing: DetailingResult, code: BS8110
) -> CalcStep | None:
    """As (from flexure) / As,prov ≤ 1, the section's flexural strength check; None when no
    bars were provided."""
    if detailing.tension_bars is None:
        return None
    as_prov = detailing.as_prov_mm2
    return trace.step(
        id=f"beam.{element_id}.flexure.{location}.utilisation",
        group="flexure",
        title="Flexural utilisation",
        clause=code.clause(f.FLEXURE_RECT_CLAUSE),
        formula="As (from flexure) / As,prov ≤ 1",
        template="{req} / {prov}",
        values={"req": as_flexure_mm2, "prov": as_prov},
        value=as_flexure_mm2 / as_prov,
        unit="-",
        limit=1.0,
        comparator="<=",
        is_strength=True,
    )


def design_section_case(case: SectionCase) -> SectionDesign:
    """Re-run a suggestion case with BS 8110 (`SectionCase.design` for BS 8110 sections)."""
    if case.support not in get_args(SupportCondition):
        raise DesignInputError(f"support {case.support!r} is not a BS 8110 support condition")
    support: SupportCondition = case.support  # type: ignore[assignment]
    return design_section(
        element_id=case.element_id,
        location=case.location,
        face=case.face,
        support=support,
        span_mm=case.span_mm,
        section=case.section,
        materials=_own(case.materials, BeamMaterials, "materials"),
        inputs=_own(case.inputs, DetailingInputs, "inputs"),
        moment_Nmm=case.moment_Nmm,
        code=_own(case.code, BS8110, "code"),
        tension_bars=case.tension_bars,
        governing_case=case.governing_case,
    )


def _own[T](value: object, kind: type[T], what: str) -> T:
    """Type guard for a shared suggestion case: the value must belong to this code."""
    if not isinstance(value, kind):
        raise DesignInputError(f"{what} is not a {kind.__name__}: {type(value).__name__}")
    return value
