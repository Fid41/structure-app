"""The design code's pad rules with the project's materials, foundation cover and bars
(spec 22): pads and strip runs (`design`), combined footings (`combined`). Moved out of
`foundation_designer` so the strap and combined wiring can use them."""

from dataclasses import dataclass
from typing import Protocol

from engine.calc_trace import CalcStep
from engine.codes.base import DesignCode
from engine.codes.bs8110 import combined as bs_combined
from engine.codes.bs8110 import pad as bs_pad
from engine.codes.bs8110.beam import BeamMaterials
from engine.codes.bs8110.code import BS8110
from engine.codes.ec2 import combined as ec2_combined
from engine.codes.ec2 import pad as ec2_pad
from engine.codes.ec2.beam import EC2BeamMaterials
from engine.codes.ec2.code import EC2
from engine.design.combined import CombinedInputs, CombinedSizing, Place
from engine.design.errors import DesignInputError
from engine.design.pad import Mat, PadLoads, PadSoil
from engine.detailing.slab_bars import BarSpacing
from engine.loads.self_weight import unit_weight_kN_per_m3
from engine.model.project import Project


class PadResult(Protocol):
    @property
    def steps(self) -> tuple[CalcStep, ...]: ...
    @property
    def bars(self) -> tuple[str, str]: ...
    @property
    def utilisation(self) -> float | None: ...
    @property
    def mats(self) -> tuple[Mat, ...]: ...


@dataclass(frozen=True)
class PadRequest:
    element_id: str
    loads: PadLoads
    soil: PadSoil
    column_mm: tuple[float, float]
    given_mm: tuple[float | None, float | None, float | None]
    given_bars: tuple[BarSpacing | None, BarSpacing | None]
    strip: bool = False  # a 1 m run of a strip footing; column_mm = (1000, wall thickness)
    min_thickness_mm: float | None = None  # starter anchorage (spec 25 step 2c)
    min_width_mm: float | None = None  # a wall strip: wall + 2 × the minimum projection


class CombinedResult(Protocol):
    @property
    def sizing(self) -> CombinedSizing: ...
    @property
    def steps(self) -> tuple[CalcStep, ...]: ...
    @property
    def bars(self) -> dict[str, str]: ...
    @property
    def utilisation(self) -> float | None: ...
    @property
    def places(self) -> dict[str, Place]: ...


class PadRules(Protocol):
    @property
    def bar_sizes_mm(self) -> tuple[float, ...]: ...
    @property
    def cover_mm(self) -> float: ...
    @property
    def bar_mark(self) -> str: ...
    @property
    def unit_weight_kN_per_m3(self) -> float: ...
    def design(self, request: PadRequest) -> tuple[PadResult, tuple[float, float, float]]: ...
    def combined(self, inputs: CombinedInputs) -> CombinedResult: ...


@dataclass(frozen=True)
class _BS8110Pads:
    code: BS8110
    materials: BeamMaterials
    common: tuple[float, float, tuple[float, ...], str]  # γc, cover, bar sizes, bar mark

    @property
    def bar_sizes_mm(self) -> tuple[float, ...]:
        return self.common[2]

    @property
    def cover_mm(self) -> float:
        return self.common[1]

    @property
    def bar_mark(self) -> str:
        return self.common[3]

    @property
    def unit_weight_kN_per_m3(self) -> float:
        return self.common[0]

    def design(self, request: PadRequest) -> tuple[PadResult, tuple[float, float, float]]:
        gamma, cover, sizes, mark = self.common
        inputs = bs_pad.PadInputs(
            request.element_id,
            request.loads,
            request.soil,
            request.column_mm,
            gamma,
            cover,
            sizes,
            mark,
            request.given_mm,
            request.given_bars,
            request.strip,
            request.min_thickness_mm,
            request.min_width_mm,
        )
        d = bs_pad.design_pad(inputs, self.materials, self.code)
        return d, (d.sizing.length_mm, d.sizing.width_mm, d.sizing.thickness_mm)

    def combined(self, inputs: CombinedInputs) -> CombinedResult:
        return bs_combined.design_combined(inputs, self.materials, self.code)


@dataclass(frozen=True)
class _EC2Pads:
    code: EC2
    materials: EC2BeamMaterials
    common: tuple[float, float, tuple[float, ...], str]

    @property
    def bar_sizes_mm(self) -> tuple[float, ...]:
        return self.common[2]

    @property
    def cover_mm(self) -> float:
        return self.common[1]

    @property
    def bar_mark(self) -> str:
        return self.common[3]

    @property
    def unit_weight_kN_per_m3(self) -> float:
        return self.common[0]

    def design(self, request: PadRequest) -> tuple[PadResult, tuple[float, float, float]]:
        gamma, cover, sizes, mark = self.common
        inputs = ec2_pad.EC2PadInputs(
            request.element_id,
            request.loads,
            request.soil,
            request.column_mm,
            gamma,
            cover,
            sizes,
            mark,
            request.given_mm,
            request.given_bars,
            request.strip,
            request.min_thickness_mm,
            request.min_width_mm,
        )
        d = ec2_pad.design_pad(inputs, self.materials, self.code)
        return d, (d.sizing.length_mm, d.sizing.width_mm, d.sizing.thickness_mm)

    def combined(self, inputs: CombinedInputs) -> CombinedResult:
        return ec2_combined.design_combined(inputs, self.materials, self.code)


def pad_rules(project: Project, code: DesignCode) -> PadRules:
    """The design code's pad rules with the project's materials, foundation cover and bars."""
    s = project.settings
    common = (
        unit_weight_kN_per_m3(s, code),
        s.covers.foundation_mm,
        s.foundation_detailing.bar_sizes_mm(),
        s.bar_mark,
    )
    if isinstance(code, EC2):
        return _EC2Pads(code, EC2BeamMaterials(s.ec2.fck_MPa, s.ec2.fyk_MPa), common)
    if isinstance(code, BS8110):
        return _BS8110Pads(code, BeamMaterials(s.bs8110.fcu_MPa, s.bs8110.fy_MPa), common)
    raise DesignInputError(f"no pad rules for {code.name}")
