"""BS 8110-1 beam section design: flexure → bar selection → deflection (unit 2.5b).

Wires the chosen bars into the deflection check (open item from unit 2.5a):
As,req = max(As from flexure, As,min), As,prov and As',prov from the selected bars.
Hanger bars are not selected, so As',prov is 0 unless compression steel is required
(conservative for MFc). Deflection is checked at the section that governs it: a span in
sagging, or the support of a cantilever in hogging. Shear is designed separately
(`beam_shear.design_shear`).
"""

from dataclasses import dataclass

from engine.calc_trace import CalcStep
from engine.calc_trace.types import ResultStatus, status_from_steps
from engine.codes.bs8110.beam import BeamMaterials, BeamSection, Face, FlexureResult, design_flexure
from engine.codes.bs8110.beam_deflection import DeflectionResult, SupportCondition, check_deflection
from engine.codes.bs8110.beam_detailing import DetailingInputs, DetailingResult, check_detailing
from engine.codes.bs8110.code import BS8110
from engine.detailing.bars import BarArrangement


@dataclass(frozen=True)
class SectionDesign:
    """`detailing` is None when flexure gives no valid area; `deflection` is None when
    no bars fit or the section does not govern deflection."""

    flexure: FlexureResult
    detailing: DetailingResult | None
    deflection: DeflectionResult | None

    @property
    def steps(self) -> tuple[CalcStep, ...]:
        parts = (self.flexure, self.detailing, self.deflection)
        return tuple(s for part in parts if part is not None for s in part.steps)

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
) -> SectionDesign:
    """Design one section for `moment_Nmm` on `face`, then detail it and, where this
    section governs, check span/depth with the bars chosen. `tension_bars` replaces the
    automatic bar selection (see `check_detailing`)."""
    flexure = design_flexure(
        element_id=element_id,
        location=location,
        face=face,
        section=section,
        materials=materials,
        moment_Nmm=moment_Nmm,
        code=code,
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
    governs_deflection = (face == "sagging") != (support == "cantilever")
    if detailing.tension_bars is None or not governs_deflection:
        return SectionDesign(flexure, detailing, None)
    deflection = check_deflection(
        element_id=element_id,
        location=location,
        support=support,
        span_mm=span_mm,
        section=section,
        materials=materials,
        moment_Nmm=moment_Nmm,
        as_req_mm2=detailing.as_design_mm2,
        as_prov_mm2=detailing.as_prov_mm2,
        as2_prov_mm2=detailing.as2_prov_mm2,
        code=code,
    )
    return SectionDesign(flexure, detailing, deflection)
