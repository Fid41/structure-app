"""Which steps a calc sheet prints, by detail level (spec 06 step 2a, founder).

"full": every step, grouped as in the calc panel.
"standard": the design basis (analysis assumptions and steps without a location) in full; the
analysis results as compact rows; for each check group the working of its GOVERNING section
only (the location with the highest strength-check utilisation in that group, then the largest
design action M or V); and every failing step of any other location, in full. Utilisation is
the engine's (`CheckModel.utilisation` of strength checks only).
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from engine.calc_trace.display import UTILISATION_DECIMALS, format_fixed
from engine.calc_trace.schemas import CalcStepModel
from engine.reports.grouping import group_steps, id_part, location_label

Detail = Literal["standard", "full"]

ANALYSIS_GROUP = "analysis"
GEOMETRY_GROUP = "geometry"
# Geometry has no utilisation (its check is an equality): it follows the section governing
# flexure, whose d it defines.
GEOMETRY_FOLLOWS = "flexure"
ASSUMPTION_LOCATION = "assumption"


@dataclass(frozen=True)
class StepBlock:
    """Steps of one group to print. `heading` names the governing section ("" in full);
    `failures` are failing steps of other locations, printed after the block."""

    group: str
    heading: str
    steps: tuple[CalcStepModel, ...]
    failures: tuple[CalcStepModel, ...] = ()


@dataclass(frozen=True)
class SheetContent:
    """`basis`: printed in full; `results`: analysis results as compact rows; `blocks`:
    check groups. In "full" `basis` and `results` are empty and every group, analysis
    included, is a block."""

    basis: tuple[CalcStepModel, ...]
    results: tuple[CalcStepModel, ...]
    blocks: tuple[StepBlock, ...]


def raw_location(step: CalcStepModel) -> str | None:
    """Location part of `<element>.<id>.<group>.<location>.<key>`, None if there is none."""
    parts = step.id.split(".")
    if len(parts) < 5 or parts[2] != id_part(step.group):
        return None
    return parts[3]


def is_failing(step: CalcStepModel) -> bool:
    return step.check is not None and step.check.status == "fail"


def step_utilisation(step: CalcStepModel) -> float | None:
    """The step's utilisation if it is a strength check, else None (detailing and
    serviceability checks are not utilisations)."""
    check = step.check
    return None if check is None or not check.strength else check.utilisation


def max_utilisation(steps: Sequence[CalcStepModel]) -> float | None:
    rated = [u for u in map(step_utilisation, steps) if u is not None]
    return max(rated) if rated else None


def utilisation_text(value: float | None) -> str:
    """Same 2 dp text as `DesignResultModel.max_utilisation_text`; "" without a value."""
    return "" if value is None else format_fixed(value, UTILISATION_DECIMALS)


def select_content(steps: Sequence[CalcStepModel], detail: Detail) -> SheetContent:
    groups = group_steps(steps)
    if detail == "full":
        return SheetContent((), (), tuple(StepBlock(n, "", tuple(s)) for n, s in groups))
    analysis = next((s for name, s in groups if name == ANALYSIS_GROUP), [])
    checks = [(name, s) for name, s in groups if name != ANALYSIS_GROUP]
    basis = tuple(s for s in analysis if raw_location(s) in (None, ASSUMPTION_LOCATION))
    results = tuple(s for s in analysis if s not in basis)
    governing = _governing_locations(checks)
    blocks = tuple(_block(name, s, governing) for name, s in checks)
    return SheetContent(basis, results, blocks)


def _by_location(steps: Sequence[CalcStepModel]) -> dict[str | None, list[CalcStepModel]]:
    out: dict[str | None, list[CalcStepModel]] = {}
    for step in steps:
        out.setdefault(raw_location(step), []).append(step)
    return out


def _design_action(step: CalcStepModel) -> float:
    return abs(step.value) if isinstance(step.value, float | int) else 0.0


def _governing_locations(
    checks: Sequence[tuple[str, list[CalcStepModel]]],
) -> dict[str, tuple[str | None, float | None]]:
    """Group → (governing location, its utilisation). Ranked by highest utilisation, then by
    the largest design action (|value| of the location's first step: M in flexure, V in
    shear); the first location wins a remaining tie. Geometry follows flexure."""
    out: dict[str, tuple[str | None, float | None]] = {}
    for name, steps in checks:
        best: tuple[str | None, float | None] = (None, None)
        best_rank: tuple[float, float] | None = None
        for location, located in _by_location(steps).items():
            if location is None:
                continue
            value = max_utilisation(located)
            rank = (-math.inf if value is None else value, _design_action(located[0]))
            if best_rank is None or rank > best_rank:
                best, best_rank = (location, value), rank
        out[name] = best
    follows = out.get(GEOMETRY_FOLLOWS)
    if GEOMETRY_GROUP in out and follows is not None:
        geometry_steps = next(s for n, s in checks if n == GEOMETRY_GROUP)
        if any(raw_location(s) == follows[0] for s in geometry_steps):
            out[GEOMETRY_GROUP] = (follows[0], None)
    return out


def _block(
    name: str,
    steps: Sequence[CalcStepModel],
    governing: dict[str, tuple[str | None, float | None]],
) -> StepBlock:
    location, value = governing[name]
    shown = tuple(s for s in steps if raw_location(s) in (None, location))
    failures = tuple(s for s in steps if s not in shown and is_failing(s))
    if location is None:
        heading = ""
    elif name == GEOMETRY_GROUP:
        heading = f"Section: {location_label(location)} (governing {GEOMETRY_FOLLOWS} section)"
    elif value is None:
        heading = f"Governing section: {location_label(location)} (largest design action)"
    else:
        heading = (
            f"Governing section: {location_label(location)} (utilisation {utilisation_text(value)})"
        )
    return StepBlock(name, heading, shown, failures)
