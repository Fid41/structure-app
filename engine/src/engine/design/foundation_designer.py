"""Foundations in the building (spec 22 step 1d): every pad designed in the Design job from its
column's stored base actions (spec 20 step 2a) and its soil profile, through the design code's
pad rules. Strip and combined footings come in step 22-2 (they keep their analysis result).

A pad whose soil has no founding depth, or whose founding depth is less than the pad, fails
with the message as its one step (founder): it is not sized.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from pydantic import JsonValue

from engine.analysis.column_loads import uls_combinations
from engine.analysis.takedown import Takedown
from engine.calc_trace import CalcStep, trace
from engine.calc_trace.types import DesignResult, Suggestion
from engine.codes.base import DesignCode
from engine.design.column_designer import ColumnDesign
from engine.design.errors import DesignInputError
from engine.design.pad import PadLoads, PadSoil, STRIP_RUN_mm
from engine.design.pad_rules import PadRequest, PadRules, pad_rules
from engine.design.pad_suggestions import pad_fixes
from engine.design.strip import concentrated_reactions, strip_loads
from engine.design.two_column_footings import (
    design_combined_footing,
    design_strap_footing,
    given_bars,
    given_size,
)
from engine.detailing.slab_bars import BarSpacing
from engine.detailing.starters import (
    footing_seat,
    lowest_lift_bars,
    mat_depth_mm,
    starter_anchorage,
    starter_fit,
)
from engine.loads.combinations import project_combinations
from engine.model.elements import Column, Foundation, SpacedBars, Wall
from engine.model.project import Project
from engine.units import kn_to_n, knm_to_nmm

FOUNDATION_DESIGN_CLAUSE = "Pad and strip footing design (spec 22)"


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
    layout: dict[str, JsonValue] = field(default_factory=dict)  # combined / strap placement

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
            **self.layout,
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
    stored = {c.element_id: c.stored() for c in columns}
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
        elif f.foundation_type in ("combined", "strap"):
            column_bases = [bases.get(s) for s in f.supports]
            if all(b is not None for b in column_bases):
                pair = (pad_loads(column_bases[0] or {}), pad_loads(column_bases[1] or {}))
                design = _two_columns(project, code, f, pair, pad_soil, rules)
                designs.append(_with_starters(project, code, f, design, stored))
            continue
        if not requests:
            continue
        design = _designed(rules, f, requests, soil.id, warnings)
        designs.append(_with_starters(project, code, f, design, stored))
    return tuple(designs)


def _with_starters(
    project: Project,
    code: DesignCode,
    f: Foundation,
    design: FoundationDesign,
    columns: dict[str, dict[str, JsonValue]],
) -> FoundationDesign:
    """A check per supported column that the footing anchors its starter bars (spec 25 step
    2c follow-up, founder): a short one fails the footing with the depth it needs."""
    if design.size_mm is None:
        return design
    stored = design.stored()
    cover = project.settings.covers.foundation_mm
    steps = []
    for index, column_id in enumerate(f.supports):
        column = next((e for e in project.elements if e.id == column_id), None)
        col = columns.get(column_id)
        if not isinstance(column, Column) or col is None:
            continue
        bars, base = lowest_lift_bars(project, column, col), col.get("base")
        h, mats = footing_seat(stored, index)
        if bars is None or not isinstance(base, dict) or h is None:
            continue
        need = starter_anchorage(project, code, column, base, bars)
        fit = starter_fit(need, h, cover, mats)
        short = fit.embedment_mm < need.anchorage_mm
        allowance = "+ min(4r, 12φ) (tension)" if need.tension else "(no bend in compression)"
        formula = f"h - c - mats - φ - r {allowance} ≥ anchorage; {need.text}"
        if short:
            formula += f"; starter anchorage needs h ≥ {math.ceil(fit.needs_h_mm):.0f} mm"
        steps.append(
            trace.step(
                id=f"foundation.{f.id}.detailing.starters_{column_id}",
                group="detailing",
                title=f"Starter bar anchorage, {column_id}",
                clause=need.clause,
                formula=formula,
                template="{h} - {c} - {mat} - {d} - {r} + {bend}",
                values={
                    "h": h,
                    "c": cover,
                    "mat": mat_depth_mm(mats),
                    "d": need.bar_mm,
                    "r": fit.radius_mm,
                    "bend": fit.allowance_mm,
                },
                value=fit.embedment_mm,
                unit="mm",
                limit=need.anchorage_mm,
                comparator=">=",
            )
        )
    if not steps:
        return design
    result = DesignResult.from_steps((*design.result.steps, *steps), design.result.suggestions)
    return replace(design, result=result)


def _two_columns(
    project: Project,
    code: DesignCode,
    f: Foundation,
    loads: tuple[PadLoads, PadLoads],
    soil: PadSoil,
    rules: PadRules,
) -> FoundationDesign:
    """A combined or strap footing (spec 22 step 2d); refused with the reason as one step."""
    given = (given_size(f.size), given_bars(f.bars))
    try:
        if f.foundation_type == "strap":
            interior = (given_size(f.interior_size), given_bars(f.interior_bars))
            d = design_strap_footing(project, code, f, loads, soil, rules, given, interior)
        else:
            d = design_combined_footing(project, f, loads, soil, rules, given)
    except DesignInputError as error:
        refused = _refused(f.id, str(error))
        return FoundationDesign(
            f.id, refused, None, None, soil.soil_id, None, kind=f.foundation_type
        )
    return FoundationDesign(
        f.id,
        DesignResult.from_steps(d.steps),
        d.size_mm,
        d.bars,
        soil.soil_id,
        d.utilisation,
        kind=f.foundation_type,
        layout=d.layout,
    )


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
