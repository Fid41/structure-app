"""Load combinations for the project (spec 14 step 1), delegating to the design code.

Each project load type is combined as its code action (`CODE_ACTION`): superimposed dead
takes the dead factors, roof imposed the imposed ones. A code combination is kept only when
every variable action in it has a selected load type; dead is always selected. When no
variable load type is selected the project gets one ULS and one SLS dead-only combination
(founder, spec 14 step 1): the code's dead factor from its combinations with dead and
imposed, the largest where several give one (EC2 6.10a/b: 1.35 from 6.10a over ξ·1.35 from
6.10b), citing the combination it came from. The rows are read-only data for the
combinations table; no factor is made here.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from engine.codes.base import (
    DesignCode,
    LimitState,
    LoadCombination,
    LoadFactor,
    LoadType,
)
from engine.codes.errors import DesignCodeError
from engine.model.loads import CODE_ACTION, PROJECT_LOAD_TYPES, ProjectLoadType


@dataclass(frozen=True)
class CombinationRow:
    name: str
    limit_state: LimitState
    clause: str
    # factor on each selected project load type in the combination, in PROJECT_LOAD_TYPES order
    factors: tuple[tuple[ProjectLoadType, LoadFactor], ...]


def project_combinations(
    code: DesignCode, selected: Sequence[ProjectLoadType]
) -> tuple[CombinationRow, ...]:
    """ULS then SLS combinations for the selected load types."""
    chosen = [t for t in PROJECT_LOAD_TYPES if t in selected]
    actions = {CODE_ACTION[t] for t in chosen}
    variable_selected = actions - {"dead"}
    rows: list[CombinationRow] = []
    sets: tuple[tuple[LimitState, tuple[LoadCombination, ...]], ...] = (
        ("ULS", code.uls_combinations()),
        ("SLS", code.sls_combinations()),
    )
    for limit_state, combos in sets:
        if not variable_selected:
            rows.append(_dead_only(limit_state, combos, chosen))
            continue
        for combo in combos:
            if set(combo.factors) <= actions:
                rows.append(_row(combo, chosen))
    return tuple(rows)


def _row(combo: LoadCombination, chosen: Sequence[ProjectLoadType]) -> CombinationRow:
    factors = tuple(
        (t, combo.factors[CODE_ACTION[t]]) for t in chosen if CODE_ACTION[t] in combo.factors
    )
    return CombinationRow(combo.name, combo.limit_state, combo.clause, factors)


def _dead_only(
    limit_state: LimitState,
    combos: Sequence[LoadCombination],
    chosen: Sequence[ProjectLoadType],
) -> CombinationRow:
    dead: LoadType = "dead"
    with_imposed = [c for c in combos if dead in c.factors and "imposed" in c.factors]
    if not with_imposed:
        raise DesignCodeError(
            f"the design code has no {limit_state} combination with dead and imposed"
        )
    source = max(with_imposed, key=lambda c: c.factors[dead].adverse)
    factor = source.factors[dead]
    return CombinationRow(
        f"{limit_state}: dead only",
        limit_state,
        source.clause,
        tuple((t, factor) for t in chosen if CODE_ACTION[t] == dead),
    )
