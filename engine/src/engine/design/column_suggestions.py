"""Suggested fixes for a failing column in the building (spec 20 step 2b, unit 5.3).

Each suggestion is re-checked before it is offered (founder, 2026-12-10):
- bars: for the failing storey only (steel steps down the height), the arrangement with the
  smallest area (then the fewest bars) of 4/6/8/12 bars that passes at that storey;
- b and h: per element, the smallest size in 25 mm steps up to 1000 mm with which every storey
  passes, re-checked with the column's actions worked out again at the new size (its share of
  the sub-frame moment, emin, slenderness) plus its own added self-weight;
- grade: the lowest suggested grade with which every storey passes (actions unchanged).

Never applied automatically: each comes with the one edit the engineer may apply.
"""

from pydantic import JsonValue

from engine.analysis.takedown import Takedown
from engine.calc_trace.types import Suggestion
from engine.codes.base import DesignCode
from engine.design.column_actions import ColumnActions, column_actions
from engine.design.column_rules import ColumnRules, ColumnSectionResult
from engine.detailing.bars import BAR_DIAMETERS_MM
from engine.loads.self_weight import unit_weight_kN_per_m3
from engine.model.elements import COLUMN_BAR_COUNTS, COLUMN_MIN_BAR_MM, Column
from engine.model.project import Project
from engine.units import kn_per_m3_to_n_per_mm3

# Founder practice rules (2026-12-10), not code values: sizes in 25 mm steps up to 1000 mm.
SIZE_STEP_mm = 25.0
MAX_SUGGESTED_SIZE_mm = 1000.0

Designed = tuple[tuple[ColumnActions, ColumnSectionResult], ...]
Fix = tuple[Suggestion, JsonValue]


def column_suggestions(
    project: Project,
    code: DesignCode,
    result: Takedown,
    rules: ColumnRules,
    column: Column,
    storeys: Designed,
) -> tuple[Fix, ...]:
    """Re-checked fixes for `column` designed as `storeys`; () when every storey passes."""
    failing = [(a, s) for a, s in storeys if s.status == "fail"]
    if not failing:
        return ()
    names = {s.id: s.name for s in project.storeys}
    every = tuple(i for _, s in failing for i in _failing_ids(s))
    fixes: list[Fix] = []
    for a, s in failing:
        found = _bars(rules, column, a, s)
        if found is not None:
            label = found.bars_label
            message = f"Use {label} at {names[a.storey_id]} (from {s.bars_label})"
            edit = _edit(column, "bars", {a.storey_id: label})
            fixes.append((Suggestion(message, "bars", label, _failing_ids(s)), edit))
    for field in ("b_mm", "h_mm"):
        size = _size(project, code, result, rules, column, field)
        if size is not None:
            name, now = field[0], getattr(column, field)
            message = (
                f"Increase {name} from {now:g} to {size:g} mm (re-checked with its actions "
                "and self-weight at the new size)"
            )
            fixes.append((Suggestion(message, field, size, every), _edit(column, field, size)))
    grade = _grade(rules, column, storeys)
    if grade is not None:
        now = rules.grade_label(rules.grade_MPa)
        message = f"Use concrete grade {rules.grade_label(grade)} (from {now})"
        setting: JsonValue = {"kind": "settings", "field": rules.grade_setting, "value": grade}
        fixes.append((Suggestion(message, rules.grade_setting, grade, every), setting))
    return tuple(fixes)


def _failing_ids(s: ColumnSectionResult) -> tuple[str, ...]:
    return tuple(st.id for st in s.steps if st.check is not None and st.check.status == "fail")


def _edit(column: Column, field: str, value: JsonValue) -> JsonValue:
    return {"kind": "set_property", "element_ids": [column.id], "field": field, "value": value}


def _bars(
    rules: ColumnRules, column: Column, a: ColumnActions, s: ColumnSectionResult
) -> ColumnSectionResult | None:
    """The smallest passing arrangement at this storey other than the one that failed."""
    options = sorted(
        ((n, d) for n in COLUMN_BAR_COUNTS for d in BAR_DIAMETERS_MM if d >= COLUMN_MIN_BAR_MM),
        key=lambda nd: (nd[0] * nd[1] ** 2, nd[0]),
    )
    link = column.link_on(a.storey_id)
    for bars in options:
        found = rules.design(column.b_mm, column.h_mm, a, bars, link)
        if found.status == "pass" and found.bars_label != s.bars_label:
            return found
    return None


def _size(
    project: Project,
    code: DesignCode,
    result: Takedown,
    rules: ColumnRules,
    column: Column,
    field: str,
) -> float | None:
    """The smallest b or h in 25 mm steps with which every storey of the column passes.

    Bisection over the steps (capacity grows with size), then down step by step while the
    step below still passes, so the size returned passes and one step less fails."""
    now = float(getattr(column, field))
    first = int(now // SIZE_STEP_mm) + 1
    last = int(MAX_SUGGESTED_SIZE_mm // SIZE_STEP_mm)
    seen: dict[int, bool] = {}

    def passes(step: int) -> bool:
        if step not in seen:
            bigger = column.model_copy(update={field: step * SIZE_STEP_mm})
            actions = _actions_at(project, code, result, column, bigger)
            seen[step] = _passes(rules, bigger, actions)
        return seen[step]

    if first > last or not passes(last):
        return None
    low, high = first, last  # high passes
    while low < high:
        middle = (low + high) // 2
        if passes(middle):
            high = middle
        else:
            low = middle + 1
    while high > first and passes(high - 1):
        high -= 1
    return high * SIZE_STEP_mm


def _actions_at(
    project: Project, code: DesignCode, result: Takedown, column: Column, bigger: Column
) -> tuple[ColumnActions, ...]:
    """The column's actions at its new size: worked out again on the model with the new size,
    each storey's section carrying the added self-weight of the column from it upwards."""
    elements = [bigger if e.id == column.id else e for e in project.elements]
    resized = project.model_copy(update={"elements": elements})
    weight = kn_per_m3_to_n_per_mm3(unit_weight_kN_per_m3(project.settings, code))
    added_area = bigger.b_mm * bigger.h_mm - column.b_mm * column.h_mm
    order = [s.id for s in project.storeys]
    low, high = sorted((order.index(column.storey_from), order.index(column.storey_to)))
    heights = [s.height_mm for s in project.storeys]
    added = {
        order[i]: added_area * weight * sum(heights[i : high + 1]) for i in range(low, high + 1)
    }
    return column_actions(resized, code, result, only=column.id, added_gk_N=added)


def _passes(rules: ColumnRules, column: Column, actions: tuple[ColumnActions, ...]) -> bool:
    return all(_design(rules, column, a).status == "pass" for a in actions)


def _design(rules: ColumnRules, column: Column, a: ColumnActions) -> ColumnSectionResult:
    given = column.bars_on(a.storey_id)
    bars = None if given is None else (given.count, given.diameter_mm)
    return rules.design(column.b_mm, column.h_mm, a, bars, column.link_on(a.storey_id))


def _grade(rules: ColumnRules, column: Column, storeys: Designed) -> float | None:
    for g in (g for g in rules.suggested_grades_MPa if g > rules.grade_MPa):
        if _passes(rules.with_grade(g), column, tuple(a for a, _ in storeys)):
            return g
    return None
