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

from engine.analysis.column_loads import uls_combinations
from engine.analysis.takedown import Takedown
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
from engine.design.pad import PadLoads, PadSoil, STRIP_RUN_mm
from engine.design.pad_suggestions import pad_fixes
from engine.design.strip import concentrated_reactions, strip_loads
from engine.detailing.slab_bars import BarSpacing
from engine.loads.combinations import project_combinations
from engine.loads.self_weight import unit_weight_kN_per_m3
from engine.model.elements import Column, Foundation, SpacedBars, Wall
from engine.model.project import Project
from engine.units import kn_to_n, knm_to_nmm

FOUNDATION_DESIGN_CLAUSE = "Pad and strip footing design (spec 22)"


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
    strip: bool = False  # a 1 m run of a strip footing; column_mm = (1000, wall thickness)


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
            request.strip,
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
            request.strip,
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
    kind: str = "pad"
    warnings: tuple[str, ...] = ()

    def stored(self) -> dict[str, JsonValue]:
        length, width, thickness = self.size_mm or (None, None, None)
        bars_x, bars_y = self.bars or (None, None)
        return {
            "kind": self.kind,
            "length_mm": length,
            "width_mm": width,
            "thickness_mm": thickness,
            "bars_x": bars_x,
            "bars_y": bars_y,
            "soil_id": self.soil_id,
            "max_utilisation": self.utilisation,
            "suggestions": list(self.suggestions_data),
            "warnings": list(self.warnings),
        }


def design_foundations(
    project: Project,
    code: DesignCode,
    columns: Sequence[ColumnDesign],
    takedown: Takedown | None = None,
) -> tuple[FoundationDesign, ...]:
    """Every pad under a designed column and, with the takedown, every strip footing under
    its walls (per metre, spec 22 step 2a), in model order."""
    rules = pad_rules(project, code)
    bases = {c.element_id: c.base for c in columns}
    walls = {s.element_id: s for s in takedown.bases} if takedown else {}
    by_id = {e.id: e for e in project.elements}
    combos = uls_combinations(project_combinations(code, project.loads.selected_types))
    designs = []
    for f in (e for e in project.elements if isinstance(e, Foundation)):
        soil = next(s for s in project.soils if s.id == f.soil_ref)
        pad_soil = PadSoil(
            soil.id,
            soil.name,
            soil.bearing_capacity_kPa,
            soil.allowable_basis,
            soil.unit_weight_kN_per_m3,
            soil.founding_depth_mm,
        )
        given = (
            _given_size(f),
            (_spaced(f.bars.x if f.bars else None), _spaced(f.bars.y if f.bars else None)),
        )
        requests: list[PadRequest] = []
        warnings: tuple[str, ...] = ()
        if f.foundation_type == "pad" and bases.get(f.supports[0]) is not None:
            column = by_id[f.supports[0]]
            assert isinstance(column, Column)
            loads = pad_loads(bases[f.supports[0]] or {})
            requests.append(PadRequest(f.id, loads, pad_soil, (column.b_mm, column.h_mm), *given))
        elif f.foundation_type == "strip" and takedown is not None:
            for wall_id in f.supports:
                wall = by_id[wall_id]
                assert isinstance(wall, Wall)
                section = (STRIP_RUN_mm, wall.thickness_mm)
                loads = strip_loads(walls[wall_id], combos)
                requests.append(PadRequest(f.id, loads, pad_soil, section, *given, strip=True))
                warnings += concentrated_reactions(project, takedown, wall)
        if not requests:
            continue
        designs.append(_designed(rules, f, requests, soil.id, warnings))
    return tuple(designs)


def _designed(
    rules: PadRules,
    f: Foundation,
    requests: list[PadRequest],
    soil_id: str,
    warnings: tuple[str, ...],
) -> FoundationDesign:
    """A pad, or a strip designed for each of its walls: the widest, then thickest, then
    most utilised governs (one calc), with a step naming it."""
    kind = "strip" if requests[0].strip else "pad"
    tried = []
    for request in requests:
        try:
            tried.append((request, *rules.design(request)))
        except DesignInputError as error:
            return FoundationDesign(
                f.id, _refused(f.id, str(error)), None, None, soil_id, None, kind=kind
            )
    request, pad, size = max(tried, key=lambda t: (t[2][1], t[2][2], t[1].utilisation or 0.0))
    steps = pad.steps
    if len(requests) > 1:
        wall = f.supports[requests.index(request)]
        steps = (_governing(f.id, wall, f.supports), *steps)
    fixes = pad_fixes(rules, request, pad) if kind == "pad" else ()
    return FoundationDesign(
        f.id,
        DesignResult.from_steps(steps, tuple(s for s, _ in fixes)),
        size,
        pad.bars,
        soil_id,
        pad.utilisation,
        tuple(_suggestion_data(s, edit) for s, edit in fixes),
        kind,
        warnings,
    )


def _governing(element_id: str, wall_id: str, walls: tuple[str, ...]) -> CalcStep:
    return trace.step(
        id=f"foundation.{element_id}.sizing.governing",
        group="sizing",
        title=f"Strip designed for each of {', '.join(walls)}: {wall_id} governs",
        clause=FOUNDATION_DESIGN_CLAUSE,
        formula="the widest, then thickest, then most utilised",
        template="",
        values={},
        value=wall_id,
        unit="-",
    )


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
