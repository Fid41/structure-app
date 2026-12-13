"""Foundations in the building (spec 22 step 1d): every pad designed in the Design job from its
column's stored base actions (spec 20 step 2a) and its soil profile, through the design code's
pad rules. Strip and combined footings come in step 22-2 (they keep their analysis result).

A pad whose soil has no founding depth, or whose founding depth is less than the pad, fails
with the message as its one step (founder): it is not sized.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from pydantic import JsonValue

from engine.calc_trace import CalcStep, trace
from engine.calc_trace.types import DesignResult, Suggestion
from engine.codes.base import DesignCode
from engine.codes.bs8110 import pad as bs_pad
from engine.codes.bs8110.beam import BeamMaterials
from engine.codes.bs8110.code import BS8110
from engine.codes.ec2 import pad as ec2_pad
from engine.codes.ec2.beam import EC2BeamMaterials
from engine.codes.ec2.code import EC2
from engine.design.column_designer import ColumnDesign
from engine.design.errors import DesignInputError
from engine.design.pad import PadLoads, PadSoil
from engine.design.pad_suggestions import pad_fixes
from engine.detailing.slab_bars import BarSpacing
from engine.loads.self_weight import unit_weight_kN_per_m3
from engine.model.elements import Column, Foundation, SpacedBars
from engine.model.project import Project
from engine.units import kn_to_n, knm_to_nmm

FOUNDATION_DESIGN_CLAUSE = "Pad footing design (spec 22)"


class PadResult(Protocol):
    @property
    def steps(self) -> tuple[CalcStep, ...]: ...
    @property
    def bars(self) -> tuple[str, str]: ...
    @property
    def utilisation(self) -> float | None: ...


@dataclass(frozen=True)
class PadRequest:
    element_id: str
    loads: PadLoads
    soil: PadSoil
    column_mm: tuple[float, float]
    given_mm: tuple[float | None, float | None, float | None]
    given_bars: tuple[BarSpacing | None, BarSpacing | None]


class PadRules(Protocol):
    @property
    def bar_sizes_mm(self) -> tuple[float, ...]: ...
    def design(self, request: PadRequest) -> tuple[PadResult, tuple[float, float, float]]: ...


@dataclass(frozen=True)
class _BS8110Pads:
    code: BS8110
    materials: BeamMaterials
    common: tuple[float, float, tuple[float, ...], str]  # γc, cover, bar sizes, bar mark

    @property
    def bar_sizes_mm(self) -> tuple[float, ...]:
        return self.common[2]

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
        )
        d = bs_pad.design_pad(inputs, self.materials, self.code)
        return d, (d.sizing.length_mm, d.sizing.width_mm, d.sizing.thickness_mm)


@dataclass(frozen=True)
class _EC2Pads:
    code: EC2
    materials: EC2BeamMaterials
    common: tuple[float, float, tuple[float, ...], str]

    @property
    def bar_sizes_mm(self) -> tuple[float, ...]:
        return self.common[2]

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
        )
        d = ec2_pad.design_pad(inputs, self.materials, self.code)
        return d, (d.sizing.length_mm, d.sizing.width_mm, d.sizing.thickness_mm)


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


@dataclass(frozen=True)
class FoundationDesign:
    element_id: str
    result: DesignResult
    size_mm: tuple[float, float, float] | None
    bars: tuple[str, str] | None
    soil_id: str
    utilisation: float | None
    suggestions_data: tuple[JsonValue, ...] = ()

    def stored(self) -> dict[str, JsonValue]:
        length, width, thickness = self.size_mm or (None, None, None)
        bars_x, bars_y = self.bars or (None, None)
        return {
            "kind": "pad",
            "length_mm": length,
            "width_mm": width,
            "thickness_mm": thickness,
            "bars_x": bars_x,
            "bars_y": bars_y,
            "soil_id": self.soil_id,
            "max_utilisation": self.utilisation,
            "suggestions": list(self.suggestions_data),
        }


def design_foundations(
    project: Project, code: DesignCode, columns: Sequence[ColumnDesign]
) -> tuple[FoundationDesign, ...]:
    """Every pad under a designed column, in model order."""
    rules = pad_rules(project, code)
    bases = {c.element_id: c.base for c in columns}
    column_of = {e.id: e for e in project.elements if isinstance(e, Column)}
    soils = {s.id: s for s in project.soils}
    designs = []
    for f in (e for e in project.elements if isinstance(e, Foundation)):
        base = bases.get(f.supports[0]) if f.foundation_type == "pad" else None
        if base is None:
            continue
        soil = soils[f.soil_ref]
        pad_soil = PadSoil(
            soil.id,
            soil.name,
            soil.bearing_capacity_kPa,
            soil.allowable_basis,
            soil.unit_weight_kN_per_m3,
            soil.founding_depth_mm,
        )
        column = column_of[f.supports[0]]
        request = PadRequest(
            f.id,
            pad_loads(base),
            pad_soil,
            (column.b_mm, column.h_mm),
            _given_size(f),
            (_spaced(f.bars.x if f.bars else None), _spaced(f.bars.y if f.bars else None)),
        )
        try:
            pad, size = rules.design(request)
        except DesignInputError as error:
            designs.append(
                FoundationDesign(f.id, _refused(f.id, str(error)), None, None, soil.id, None)
            )
            continue
        fixes = pad_fixes(rules, request, pad)
        designs.append(
            FoundationDesign(
                f.id,
                DesignResult.from_steps(pad.steps, tuple(s for s, _ in fixes)),
                size,
                pad.bars,
                soil.id,
                pad.utilisation,
                tuple(_suggestion_data(s, edit) for s, edit in fixes),
            )
        )
    return tuple(designs)


def _suggestion_data(s: Suggestion, edit: JsonValue) -> JsonValue:
    check_ids: list[JsonValue] = list(s.check_ids)
    return {
        "message": s.message,
        "field": s.field,
        "proposed_value": s.proposed_value,
        "check_ids": check_ids,
        "action": edit,
    }


def pad_loads(base: dict[str, JsonValue]) -> PadLoads:
    def number(key: str) -> float:
        value = base[key]
        assert isinstance(value, int | float)
        return float(value)

    axial = base["axial"]
    assert isinstance(axial, list)
    cases = []
    for case in axial:
        assert isinstance(case, dict)
        name, n = case["case"], case["N_kN"]
        assert isinstance(name, str) and isinstance(n, int | float)
        cases.append((name, kn_to_n(float(n))))
    return PadLoads(
        kn_to_n(number("gk_kN")),
        kn_to_n(number("qk_reduced_kN")),
        tuple(cases),
        knm_to_nmm(number("Mx_kNm")),
        knm_to_nmm(number("My_kNm")),
    )


def _given_size(f: Foundation) -> tuple[float | None, float | None, float | None]:
    if f.size is None:
        return (None, None, None)
    return (f.size.length_mm, f.size.width_mm, f.size.thickness_mm)


def _spaced(bars: SpacedBars | None) -> BarSpacing | None:
    return None if bars is None else BarSpacing(bars.diameter_mm, bars.spacing_mm)


def _refused(element_id: str, message: str) -> DesignResult:
    """One failing step carrying the reason the pad could not be designed."""
    step = trace.step(
        id=f"foundation.{element_id}.sizing.refused",
        group="sizing",
        title=message,
        clause=FOUNDATION_DESIGN_CLAUSE,
        formula="",
        template="",
        values={},
        value=1.0,
        unit="-",
        limit=0.0,
        comparator="<=",
    )
    return DesignResult.from_steps((step,))
