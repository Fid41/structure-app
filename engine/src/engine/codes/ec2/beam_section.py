"""EN 1992-1-1 beam section design: flexure → bar selection → deflection (unit 2.9, 3b).

As BS 8110 (`bs8110/beam_section.py`): As,req = max(As from flexure, As,min) and As,prov
from the selected bars go into the span/depth check, with As2,req (ρ') from flexure.
Deflection is checked at the section that governs it: a span in sagging, or the support
of a cantilever in hogging. The flexural utilisation As (from flexure) / As,prov is the
section's strength check; minimum steel, spacing, crack control and cover are detailing.
Shear is designed separately (`beam_shear.design_shear`).
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import get_args

from engine.calc_trace import CalcStep, trace
from engine.calc_trace.types import ResultStatus, status_from_steps
from engine.codes.ec2 import factors as f
from engine.codes.ec2.beam import EC2BeamMaterials, EC2FlexureResult, design_flexure
from engine.codes.ec2.beam_deflection import EC2DeflectionResult, EC2Support, check_deflection
from engine.codes.ec2.beam_detailing import EC2DetailingInputs, EC2DetailingResult, check_detailing
from engine.codes.ec2.code import EC2
from engine.design.beam_geometry import BeamSection, Face
from engine.design.errors import DesignInputError
from engine.design.suggestions import SectionCase
from engine.detailing.bars import BarArrangement


@dataclass(frozen=True)
class EC2SectionDesign:
    """`detailing` is None when flexure gives no valid area; `deflection` is None when no
    bars fit or the section does not govern deflection."""

    flexure: EC2FlexureResult
    detailing: EC2DetailingResult | None
    deflection: EC2DeflectionResult | None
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
    support: EC2Support,
    span_mm: float,
    section: BeamSection,
    materials: EC2BeamMaterials,
    inputs: EC2DetailingInputs,
    moment_Nmm: float,
    quasi_permanent_ratio: float,
    code: EC2,
    supports_brittle_partitions: bool = True,
    tension_bars: BarArrangement | None = None,
    governing_case: str = "",
) -> EC2SectionDesign:
    """Design one section for `moment_Nmm` on `face`, detail it and, where this section
    governs, check span/depth with the bars chosen."""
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
        return EC2SectionDesign(flexure, None, None)
    detailing = check_detailing(
        element_id=element_id,
        location=location,
        face=face,
        section=section,
        materials=materials,
        inputs=inputs,
        as_req_mm2=flexure.as_req_mm2,
        as2_req_mm2=flexure.as2_req_mm2,
        quasi_permanent_ratio=quasi_permanent_ratio,
        code=code,
        tension_bars=tension_bars,
    )
    utilisation = _utilisation(element_id, location, flexure.as_req_mm2, detailing, code)
    governs_deflection = (face == "sagging") != (support == "cantilever")
    # Span/depth uses As,req = As from flexure (the steel required for the design moment),
    # not max(As, As,min): BS 8110-1 Table 3.10 / EN 1992-1-1 cl. 7.4.2 (founder, 2026-12-08).
    # A section with no design moment (nominal, As = 0) has no span/depth check, as slabs.
    if detailing.tension_bars is None or not governs_deflection or flexure.as_req_mm2 <= 0:
        return EC2SectionDesign(flexure, detailing, None, utilisation)
    deflection = check_deflection(
        element_id=element_id,
        location=location,
        support=support,
        span_mm=span_mm,
        section=section,
        materials=materials,
        as_req_mm2=flexure.as_req_mm2,
        as_prov_mm2=detailing.as_prov_mm2,
        as2_req_mm2=flexure.as2_req_mm2,
        supports_brittle_partitions=supports_brittle_partitions,
        code=code,
    )
    return EC2SectionDesign(flexure, detailing, deflection, utilisation)


def _utilisation(
    element_id: str,
    location: str,
    as_flexure_mm2: float,
    detailing: EC2DetailingResult,
    code: EC2,
) -> CalcStep | None:
    """As (from flexure) / As,prov ≤ 1, the flexural strength check; None without bars."""
    if detailing.tension_bars is None:
        return None
    as_prov = detailing.as_prov_mm2
    return trace.step(
        id=f"beam.{element_id}.flexure.{location}.utilisation",
        group="flexure",
        title="Flexural utilisation",
        clause=code.clause_en1992(f.CL_6_1),
        formula="As (from flexure) / As,prov ≤ 1",
        template="{req} / {prov}",
        values={"req": as_flexure_mm2, "prov": as_prov},
        value=as_flexure_mm2 / as_prov,
        unit="-",
        limit=1.0,
        comparator="<=",
        is_strength=True,
    )


def section_designer(
    quasi_permanent_ratio: float, supports_brittle_partitions: bool = True
) -> Callable[[SectionCase], EC2SectionDesign]:
    """`SectionCase.design` for EC2 sections: the EC2-only inputs are bound here."""

    def design(case: SectionCase) -> EC2SectionDesign:
        if case.support not in get_args(EC2Support):
            raise DesignInputError(f"support {case.support!r} is not an EC2 support condition")
        support: EC2Support = case.support  # type: ignore[assignment]
        return design_section(
            element_id=case.element_id,
            location=case.location,
            face=case.face,
            support=support,
            span_mm=case.span_mm,
            section=case.section,
            materials=_own(case.materials, EC2BeamMaterials, "materials"),
            inputs=_own(case.inputs, EC2DetailingInputs, "inputs"),
            moment_Nmm=case.moment_Nmm,
            quasi_permanent_ratio=quasi_permanent_ratio,
            code=_own(case.code, EC2, "code"),
            supports_brittle_partitions=supports_brittle_partitions,
            tension_bars=case.tension_bars,
            governing_case=case.governing_case,
        )

    return design


def _own[T](value: object, kind: type[T], what: str) -> T:
    """Type guard for a shared suggestion case: the value must belong to this code."""
    if not isinstance(value, kind):
        raise DesignInputError(f"{what} is not a {kind.__name__}: {type(value).__name__}")
    return value
