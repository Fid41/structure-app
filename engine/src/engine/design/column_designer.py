"""Columns in the building (spec 20 step 2a, unit 5.3): every column at every storey it spans,
designed from the 20-1b actions with the code's `ColumnRules`.

One result per column element: status the worst of its storeys, and a calc trace of every
storey (takedown, actions, design and detailing steps, ids carrying the storey). The engineer's
bars and link size are per storey (founder: steel steps down the height); a storey not given
is Auto. The base storey's loads and moments are stored for the pad design (spec 22).
"""

from collections import defaultdict
from dataclasses import dataclass

from pydantic import JsonValue

from engine.analysis.takedown import Takedown
from engine.calc_trace import CalcStep
from engine.calc_trace.types import DesignResult
from engine.codes.base import DesignCode
from engine.design.column_actions import ColumnActions, column_actions
from engine.design.column_rules import ColumnSectionResult, column_rules
from engine.design.column_suggestions import Fix, column_suggestions
from engine.design.errors import DesignInputError
from engine.model.elements import Column
from engine.model.project import Project
from engine.units import n_to_kn, nmm_to_knm


@dataclass(frozen=True)
class StoreyColumn:
    storey_id: str
    actions: ColumnActions
    section: ColumnSectionResult


@dataclass(frozen=True)
class ColumnDesign:
    element_id: str
    b_mm: float
    h_mm: float
    storeys: tuple[StoreyColumn, ...]  # lowest first
    base: dict[str, JsonValue] | None
    result: DesignResult

    def stored(self) -> dict[str, JsonValue]:
        rows: list[JsonValue] = []
        for s in self.storeys:
            c, g = s.section, s.section.governing
            rows.append(
                {
                    "storey_id": s.storey_id,
                    "case": g.name,
                    "N_kN": n_to_kn(g.N_N),
                    "Mx_kNm": nmm_to_knm(g.Mx_Nmm),
                    "My_kNm": nmm_to_knm(g.My_Nmm),
                    "slender": c.is_slender,
                    "bars": c.bars_label,
                    "links": c.links_label,
                    "engineer_bars": c.engineer_bars,
                    "utilisation": c.utilisation,
                    "status": c.status,
                }
            )
        values = [s.section.utilisation for s in self.storeys]
        worst = None if None in values else max(v for v in values if v is not None)
        return {
            "b_mm": self.b_mm,
            "h_mm": self.h_mm,
            "max_utilisation": worst,
            "storeys": rows,
            "base": self.base,
        }


def design_columns(
    project: Project, code: DesignCode, result: Takedown, only: str | None = None
) -> tuple[ColumnDesign, ...]:
    """Every column (or only `only`), without suggestions: the Design job stores pass/fail and
    utilisation; `column_fixes` works out a failing column's fixes on demand (founder)."""
    rules = column_rules(project, code)
    by_column: dict[str, list[ColumnActions]] = defaultdict(list)
    for a in column_actions(project, code, result, only=only):
        by_column[a.column_id].append(a)
    designs = []
    for col in (e for e in project.elements if isinstance(e, Column)):
        if only is not None and col.id != only:
            continue
        storeys = []
        steps: list[CalcStep] = []
        for a in by_column[col.id]:
            given = col.bars_on(a.storey_id)
            bars = None if given is None else (given.count, given.diameter_mm)
            try:
                section = rules.design(col.b_mm, col.h_mm, a, bars, col.link_on(a.storey_id))
            except DesignInputError as error:
                raise DesignInputError(f"{col.id} ({a.storey_id}): {error}") from error
            storeys.append(StoreyColumn(a.storey_id, a, section))
            steps += [*result.section(col.id, a.storey_id).steps, *a.steps, *section.steps]
        base = next((s for s in storeys if s.actions.is_base), None)
        designs.append(
            ColumnDesign(
                col.id,
                col.b_mm,
                col.h_mm,
                tuple(storeys),
                None if base is None else _base(result, col.id, base.actions, base.section),
                DesignResult.from_steps(tuple(steps)),
            )
        )
    return tuple(designs)


def column_fixes(
    project: Project, code: DesignCode, result: Takedown, column_id: str
) -> tuple[Fix, ...]:
    """Re-checked fixes for one column, worked out when its calc is opened (spec 20 step 2b,
    founder: on demand, not in the Design job); () when it passes."""
    column = next(e for e in project.elements if isinstance(e, Column) and e.id == column_id)
    (design,) = design_columns(project, code, result, only=column_id)
    designed = tuple((s.actions, s.section) for s in design.storeys)
    rules = column_rules(project, code)
    return column_suggestions(project, code, result, rules, column, designed)


def _base(
    result: Takedown, column_id: str, a: ColumnActions, section: ColumnSectionResult
) -> dict[str, JsonValue]:
    """What the pad design (spec 22) needs: characteristic loads at the base, the ULS axial
    cases, and the base moments (½ the ground column's top moment, 20-1b) about each axis."""
    s = result.section(column_id, a.storey_id)
    return {
        "storey_id": a.storey_id,
        "gk_kN": n_to_kn(s.gk_N),
        "qk_kN": n_to_kn(s.qk_N),
        "qk_reduced_kN": n_to_kn(s.qk_reduced_N),
        "axial": [
            {"case": c.name, "combination": c.combination, "N_kN": n_to_kn(c.N_N)} for c in a.axial
        ],
        "Mx_kNm": nmm_to_knm(a.x.bottom_Nmm),
        "My_kNm": nmm_to_knm(a.y.bottom_Nmm),
        "as_min_mm2": section.min_steel_mm2,
    }
