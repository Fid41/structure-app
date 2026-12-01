"""Column loads table (spec 17 step 4, 17b-2): each analysed column and wall base with its
characteristic loads and the ULS total for each of the code's combinations.

Read from the stored analysis results (the base reactions the last run wrote), so the table
shows what that run found, flagged where the inputs have changed since. ULS total per
combination without wind (wind comes with spec 16): γG × Gk + γQ × Qk. Which Qk: an imposed
factor without ψ means imposed load leads and Qk,reduced is used; with ψ (EC2 accompanying)
the unreduced Qk is, applying only one of ψ and αn (EN 1991-1-1 cl. 6.2.2(2), VERIFY). BS 8110
factors carry no ψ, so BS totals always use Qk,reduced (BS 6399-1 reduction in every
combination). Walls also give every value per metre of wall.
"""

from collections.abc import Callable
from dataclasses import dataclass

from pydantic import JsonValue

from engine.calc_trace.display import value_text
from engine.calc_trace.format import format_number
from engine.codes.base import DesignCode, LoadFactor
from engine.loads.combinations import CombinationRow, project_combinations
from engine.model.project import ElementResult, Project
from engine.units import mm_to_m

WIND_NOTE = "Wind combinations are added in spec 16"
QK = "Qk"
QK_REDUCED = "Qk,reduced"


@dataclass(frozen=True)
class Combination:
    name: str
    clause: str
    qk_used: str | None  # QK, QK_REDUCED, or None without imposed load
    dead: LoadFactor
    imposed: LoadFactor | None


@dataclass(frozen=True)
class Value:
    value_kN: float
    text: str  # "834.4" (kN)
    per_m_text: str | None  # walls: "139.1" (kN/m)


@dataclass(frozen=True)
class UlsTotal:
    combination: str
    qk_used: str | None
    total: Value
    working: str  # "1.4 × Gk + 1.6 × Qk,reduced = 1.4 × 834.4 + 1.6 × 238.8" (kN)


@dataclass(frozen=True)
class Row:
    element_id: str
    kind: str  # "column" | "wall"
    storey_id: str  # the lowest storey of the element (where its base is)
    out_of_date: bool
    length_text: str | None  # walls
    gk: Value
    qk: Value
    qk_reduced: Value
    uls: tuple[UlsTotal, ...]


@dataclass(frozen=True)
class ColumnLoads:
    combinations: tuple[Combination, ...]
    rows: tuple[Row, ...]
    imposed_reduction: bool
    note: str = WIND_NOTE


def uls_combinations(rows: tuple[CombinationRow, ...]) -> tuple[Combination, ...]:
    """The ULS combinations without wind, with the Qk each uses."""
    chosen = []
    for row in rows:
        factors = dict(row.factors)
        if row.limit_state != "ULS" or "wind" in factors:
            continue
        imposed = factors.get("imposed") or factors.get("roof_imposed")
        qk_used = None if imposed is None else QK if imposed.psi is not None else QK_REDUCED
        chosen.append(Combination(row.name, row.clause, qk_used, factors["dead"], imposed))
    return tuple(chosen)


def column_loads(project: Project, code: DesignCode) -> ColumnLoads:
    combos = uls_combinations(project_combinations(code, project.loads.selected_types))
    rows = tuple(row for r in project.results if (row := _row(r, combos)) is not None)
    return ColumnLoads(combos, rows, project.settings.imposed_load_reduction)


def _row(result: ElementResult, combos: tuple[Combination, ...]) -> Row | None:
    data = result.data
    base, sections = data.get("base"), data.get("sections")
    kind = data.get("kind")
    if kind not in ("column", "wall") or not isinstance(base, dict):
        return None
    lowest = sections[-1] if isinstance(sections, list) and sections else None  # top first
    length = base.get("length_mm")
    length_m = mm_to_m(_number(length)) if isinstance(length, int | float) else None

    def value(force_kN: float) -> Value:
        per_m = None if length_m is None else value_text(force_kN / length_m, "kN/m")
        return Value(force_kN, value_text(force_kN, "kN"), per_m)

    gk, qk, qk_reduced = (_number(base.get(k)) for k in ("gk_kN", "qk_kN", "qk_reduced_kN"))
    return Row(
        element_id=result.element_id,
        kind=str(kind),
        storey_id=str(lowest.get("storey_id", "")) if isinstance(lowest, dict) else "",
        out_of_date=result.status == "out_of_date",
        length_text=None if length_m is None else value_text(length_m, "m"),
        gk=value(gk),
        qk=value(qk),
        qk_reduced=value(qk_reduced),
        uls=tuple(_total(c, value(gk), value(qk), value(qk_reduced), value) for c in combos),
    )


def _total(
    c: Combination, gk: Value, qk: Value, qk_reduced: Value, value: Callable[[float], Value]
) -> UlsTotal:
    g = format_number(c.dead.adverse)
    if c.imposed is None or c.qk_used is None:
        return UlsTotal(
            c.name, None, value(c.dead.adverse * gk.value_kN), f"{g} × Gk = {g} × {gk.text}"
        )
    q = format_number(c.imposed.adverse)
    used = qk if c.qk_used == QK else qk_reduced
    total = c.dead.adverse * gk.value_kN + c.imposed.adverse * used.value_kN
    working = f"{g} × Gk + {q} × {c.qk_used} = {g} × {gk.text} + {q} × {used.text}"
    return UlsTotal(c.name, c.qk_used, value(total), working)


def _number(x: JsonValue) -> float:
    return float(x) if isinstance(x, int | float) else 0.0
