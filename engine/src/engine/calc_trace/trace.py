"""Builder for calc steps: fills the substituted line and works out the check status."""

import operator
from collections.abc import Callable, Mapping

from engine.calc_trace.display import decimals_for
from engine.calc_trace.errors import CalcTraceError
from engine.calc_trace.format import DEFAULT_SIG_FIGS, format_number
from engine.calc_trace.types import CalcStep, Check, CheckStatus, Comparator

_COMPARE: dict[Comparator, Callable[[float, float], bool]] = {
    "<=": operator.le,
    ">=": operator.ge,
    "<": operator.lt,
    ">": operator.gt,
    "==": operator.eq,
}


def check_status(value: float, limit: float, comparator: Comparator) -> CheckStatus:
    """ "pass" if `value <comparator> limit` holds, else "fail". `==` is exact."""
    return "pass" if _COMPARE[comparator](value, limit) else "fail"


def substitute(template: str, values: Mapping[str, float], sig_figs: int = DEFAULT_SIG_FIGS) -> str:
    """Fill `{name}` placeholders in template with consistently formatted numbers."""
    formatted = {name: format_number(number, sig_figs) for name, number in values.items()}
    try:
        return template.format_map(formatted)
    except (KeyError, IndexError, ValueError) as error:
        raise CalcTraceError(f"Cannot fill template {template!r}: {error!r}") from error


def step(
    *,
    id: str,
    group: str,
    title: str,
    clause: str,
    formula: str,
    template: str,
    values: Mapping[str, float],
    value: float | str,
    unit: str,
    limit: float | None = None,
    comparator: Comparator | None = None,
    sig_figs: int = DEFAULT_SIG_FIGS,
    decimals: int | None = None,
    is_strength: bool = False,
) -> CalcStep:
    """Build a CalcStep. With `limit` and `comparator`, the check status comes from `value`;
    `is_strength` marks it as a strength check (counted in utilisation, see `Check`).

    `decimals` overrides the unit's display decimals; a numeric value needs a unit the display
    formatter knows, so every step can be printed."""
    if not isinstance(value, str) or decimals is not None:
        decimals_for(unit, decimals)
    check: Check | None = None
    if limit is not None and comparator is not None:
        if isinstance(value, str):
            raise CalcTraceError(f"Step {id!r}: a checked step needs a numeric value")
        status = check_status(value, limit, comparator)
        check = Check(limit=limit, comparator=comparator, status=status, strength=is_strength)
    elif limit is not None or comparator is not None:
        raise CalcTraceError(f"Step {id!r}: give both limit and comparator, or neither")
    elif is_strength:
        raise CalcTraceError(f"Step {id!r}: a strength step needs a check")
    return CalcStep(
        id=id,
        group=group,
        title=title,
        clause=clause,
        formula=formula,
        substituted=substitute(template, values, sig_figs),
        value=value,
        unit=unit,
        check=check,
        decimals=decimals,
    )
