"""Foundations in the building (spec 22 step 1d): every pad designed in the Design job from its
column's stored base actions (spec 20 step 2a) and its soil profile, through the design code's
pad rules. Strip and combined footings come in step 22-2 (they keep their analysis result).

A pad whose soil has no founding depth, or whose founding depth is less than the pad, fails
with the message as its one step (founder): it is not sized.
"""

import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace

from pydantic import JsonValue

from engine.analysis.column_loads import uls_combinations
from engine.analysis.takedown import Takedown
from engine.calc_trace import CalcStep, trace
from engine.calc_trace.display import FORCES_PER_METRE, SLAB_PER_METRE, per_metre
from engine.calc_trace.types import DesignResult, Suggestion
from engine.codes.base import DesignCode
from engine.design.column_designer import ColumnDesign
from engine.design.errors import DesignInputError
from engine.design.footing_starters import Mins, StarterCheck, StarterPadRules, raise_two_column
from engine.design.pad import (
    Mat,
    PadLoads,
    PadSoil,
    STRIP_MIN_PROJECTION_mm,
    STRIP_RUN_mm,
    THICKNESS_MAX_mm,
    THICKNESS_STEP_mm,
)
from engine.design.pad_rules import PadRequest, PadRules, pad_rules
from engine.design.pad_suggestions import Size, pad_fixes
from engine.design.strip import concentrated_reactions, strip_loads
from engine.design.two_column_footings import (
    design_combined_footing,
    design_strap_footing,
    given_bars,
    given_size,
)
from engine.detailing.slab_bars import BarSpacing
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
    mats: tuple[Mat, ...] = ()  # a pad's or strip's bottom mat (spec 25 step 2d)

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
            **({"mats": [m.stored() for m in self.mats]} if self.mats else {}),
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
                least = wall.thickness_mm + 2 * STRIP_MIN_PROJECTION_mm
                requests.append(
                    PadRequest(
                        f.id, loads, pad_soil, section, *given, strip=True, min_width_mm=least
                    )
                )
                warnings += concentrated_reactions(project, takedown, wall)
        elif f.foundation_type in ("combined", "strap"):
            column_bases = [bases.get(s) for s in f.supports]
            if all(b is not None for b in column_bases):
                pair = (pad_loads(column_bases[0] or {}), pad_loads(column_bases[1] or {}))
                check = StarterCheck(project, code, f, stored)
                designs.append(_two_columns(project, code, f, pair, pad_soil, rules, check))
            continue
        if not requests:
            continue
        checked = StarterPadRules(rules, StarterCheck(project, code, f, stored))
        designs.append(_designed(checked, f, requests, soil.id, warnings))
    return tuple(designs)


def _two_columns(
    project: Project,
    code: DesignCode,
    f: Foundation,
    loads: tuple[PadLoads, PadLoads],
    soil: PadSoil,
    rules: PadRules,
    check: StarterCheck,
) -> FoundationDesign:
    """A combined or strap footing (spec 22 step 2d); refused with the reason as one step.
    The thickness the design chooses rises until the starters fit (spec 25 step 2c)."""
    strap = f.foundation_type == "strap"
    given = (given_size(f.size), given_bars(f.bars))
    interior = (given_size(f.interior_size), given_bars(f.interior_bars))
    made: dict[Mins, FoundationDesign] = {}

    def design(mins: Mins, size: Size = given[0], inner: Size = interior[0]) -> FoundationDesign:
        if strap:
            d = design_strap_footing(
                project, code, f, loads, soil, rules, (size, given[1]), (inner, interior[1]), mins
            )
        else:
            low = max((m for m in mins if m is not None), default=None)
            d = design_combined_footing(project, f, loads, soil, rules, (size, given[1]), low)
        return FoundationDesign(
            f.id, DesignResult.from_steps(d.steps, tuple(s for s, _ in d.fixes)), d.size_mm,
            d.bars, soil.soil_id, d.utilisation, kind=f.foundation_type, layout=d.layout,
            suggestions_data=tuple(_suggestion_data(s, edit) for s, edit in d.fixes),
            warnings=d.warnings,
        )  # fmt: skip

    def stored(mins: Mins) -> dict[str, JsonValue]:
        made[mins] = design(mins)
        return made[mins].stored()

    given_h = (given[0][2], interior[0][2] if strap else given[0][2])
    try:
        mins, _, steps, needs = raise_two_column(stored, check, given_h)
    except DesignInputError as error:
        refused = _refused(f.id, str(error))
        return FoundationDesign(
            f.id, refused, None, None, soil.soil_id, None, kind=f.foundation_type
        )
    found = made[mins]
    failing = tuple(s.id for s in steps if s.check and s.check.status == "fail")
    sizes = (given[0], interior[0])
    fixes = _thickness_fixes(f, check, needs, given_h, sizes, design, strap, failing)
    result = DesignResult.from_steps(
        (*found.result.steps, *steps),
        (*found.result.suggestions, *(s for s, _ in fixes)),
    )
    data = (*found.suggestions_data, *(_suggestion_data(s, edit) for s, edit in fixes))
    return replace(found, result=result, suggestions_data=data)


def _thickness_fixes(
    f: Foundation,
    check: StarterCheck,
    needs: dict[int, float],
    given_h: tuple[float | None, float | None],
    sizes: tuple[Size, Size],
    design: Callable[..., FoundationDesign],
    strap: bool,
    failing: tuple[str, ...],
) -> list[tuple[Suggestion, JsonValue]]:
    """For an engineer's thickness its starters do not fit: the thinnest thickness (50 mm
    steps) at which the footing passes with its starters, re-checked; one per pad."""
    fixes: list[tuple[Suggestion, JsonValue]] = []
    indices = sorted(i for i in needs if given_h[i] is not None)
    if not strap and indices:
        indices = [indices[0]]  # one footing thickness
    for index in indices:
        pad = 1 if strap and index == 1 else 0
        size, was = sizes[pad], given_h[index]
        assert was is not None
        need = max(needs.values()) if not strap else needs[index]
        h = was + math.ceil((need - was) / THICKNESS_STEP_mm) * THICKNESS_STEP_mm
        found = None
        while found is None and h <= THICKNESS_MAX_mm:
            tried = (size[0], size[1], h)
            try:
                d = design((None, None), *((sizes[0], tried) if pad else (tried, sizes[1])))
            except DesignInputError:
                break
            steps, short = check.steps(d.stored())
            if (
                not short
                and d.result.status == "pass"
                and all(s.check is None or s.check.status == "pass" for s in steps)
            ):
                found = tried
            h += THICKNESS_STEP_mm
        if found is None:
            continue
        field = "interior_size" if pad else "size"
        message = (
            f"Increase {f.id}{' interior pad' if pad else ''} thickness from {was:g} to "
            f"{found[2]:g} mm (the starters then fit; {f.id} then passes)"
        )
        edit: JsonValue = {
            "kind": "set_property",
            "element_ids": [f.id],
            "field": field,
            "value": {"length_mm": found[0], "width_mm": found[1], "thickness_mm": found[2]},
        }
        fixes.append((Suggestion(message, field, found[2], failing), edit))
    return fixes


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
    if kind == "strip":  # designed per metre run: read per metre (label only)
        steps = tuple(per_metre(s, _strip_units(s)) for s in steps)
    if len(requests) > 1:
        wall = f.supports[requests.index(request)]
        steps = (_governing(f.id, wall, f.supports), *steps)
    fixes = pad_fixes(rules, request, pad)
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
        mats=pad.mats,
    )


# The transverse bars of a strip are per metre run; the distribution bars along the wall are
# sized on the cross-section across the strip's width B, a total (stays mm²).
_STRIP_TRANSVERSE = re.compile(r"\.(flexure|strip)\.y\.")


def _strip_units(step: CalcStep) -> dict[str, str]:
    return SLAB_PER_METRE if _STRIP_TRANSVERSE.search(step.id) else FORCES_PER_METRE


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
