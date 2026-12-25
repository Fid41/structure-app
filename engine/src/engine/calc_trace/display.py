"""Display text for a calc step's result: the one formatter shared by the calc panel and PDF.

The engine sends finished strings (`value_text`, `unit_text`, `limit_text`) so the UI never
rounds a number. Decimals are fixed per unit and trailing zeros are kept; a step may override
the unit default with its own `decimals` (e.g. z and x 1 dp, span/d 1 dp, MF 2 dp).
These are display choices (founder, spec 05 step 2), not engineering constants.
"""

from dataclasses import replace

from engine.calc_trace.errors import CalcTraceError
from engine.calc_trace.format import round_half_away
from engine.calc_trace.types import CalcStep, CheckStatus, Comparator

# Decimals shown for a step's value, by the step's unit.
DEFAULT_DECIMALS: dict[str, int] = {
    "kN·m": 1,
    "kN·m/m": 1,  # slabs, per metre width (spec 24 step 24b)
    "kN": 1,
    "kN/m": 1,
    "kN/m²": 2,  # area loads (spec 14)
    "m²": 2,  # tributary and slab areas (spec 15)
    "MPa": 2,
    "mm²": 0,
    "mm²/m": 0,  # slab steel, per metre width (spec 24 step 24b)
    "mm": 0,
    "mm²/mm": 3,
    "m": 2,
    "%": 3,
    "-": 3,
}

# Per metre labels for elements designed per metre width or run (slabs, strip footings):
# label only, the value is already per metre.
FORCES_PER_METRE = {"kN·m": "kN·m/m", "kN": "kN/m"}
SLAB_PER_METRE = {**FORCES_PER_METRE, "mm²": "mm²/m"}


def per_metre(step: CalcStep, units: dict[str, str]) -> CalcStep:
    """The step with its unit read per metre where `units` names it."""
    unit = units.get(step.unit)
    return step if unit is None else replace(step, unit=unit)


# Step overrides of the unit default (founder, spec 05 step 2).
LEVER_ARM_DECIMALS = 1  # z and x, in mm
SPAN_DEPTH_DECIMALS = 1  # span/effective depth ratios
MODIFICATION_FACTOR_DECIMALS = 2  # deflection MFt, MFc
REINFORCEMENT_RATIO_DECIMALS = 6  # EC2 ρ, ρ0, ρ' as fractions (0.005477)

# Unit labels shown to the engineer where they differ from the engine's unit string.
_UNIT_TEXT: dict[str, str] = {"MPa": "N/mm²", "-": ""}

MAX_DECIMALS = 6
# Extra decimals allowed when a check's value and limit would otherwise print the same.
EXTRA_CHECK_DECIMALS = 2


def unit_text(unit: str) -> str:
    """The unit as printed: MPa shows as N/mm², a dimensionless "-" as nothing."""
    return _UNIT_TEXT.get(unit, unit)


def decimals_for(unit: str, decimals: int | None = None) -> int:
    """Decimals for a value in `unit`: the step's own `decimals`, else the unit default."""
    if decimals is not None:
        if not 0 <= decimals <= MAX_DECIMALS:
            raise CalcTraceError(f"decimals must be 0..{MAX_DECIMALS}, got {decimals}")
        return decimals
    try:
        return DEFAULT_DECIMALS[unit]
    except KeyError:
        raise CalcTraceError(f"No display decimals for unit {unit!r}") from None


def format_fixed(x: float, decimals: int) -> str:
    """x to a fixed number of decimals, ties away from zero on its decimal value, zeros kept.

    1.1475 -> "1.148" at 3 dp (binary rounding would give "1.147"); -148.75 -> "-148.8" and
    148.75 -> "148.8" at 1 dp, also from solver output such as -148.74999999986647;
    -0.04 -> "0.0" at 1 dp.
    """
    return f"{round_half_away(x, decimals):f}"


# Plan lengths and levels (spec 09 step 2b, founder): lengths in the project length unit,
# whole mm or m to 3 decimals; levels always in m to 3 decimals.
PLAN_DECIMALS_m = 3
LENGTH_DECIMALS = {"mm": 0, "m": PLAN_DECIMALS_m}
MINUS_SIGN = "\N{MINUS SIGN}"  # true minus, as on drawings
PLUS_MINUS_SIGN = "\N{PLUS-MINUS SIGN}"


def length_text(value: float, unit: str) -> str:
    """A plan length, offset or origin in the length unit: "6000" (mm), "6.000" (m)."""
    return format_fixed(value, LENGTH_DECIMALS[unit])


def level_text_m(level_m: float) -> str:
    """A level in m in drawing convention: "±0.000", "+3.500", and below zero a
    true minus sign (U+2212) before the digits."""
    text = format_fixed(level_m, PLAN_DECIMALS_m)
    if text.startswith("-"):
        return MINUS_SIGN + text[1:]
    if text.strip("0.") == "":
        return PLUS_MINUS_SIGN + text
    return "+" + text


def check_texts(
    value: float, limit: float, unit: str, decimals: int | None = None
) -> tuple[str, str]:
    """Value and limit of a check as printed, with the same decimals.

    If both print the same but differ, decimals are added (up to `EXTRA_CHECK_DECIMALS`) until
    they print differently, so a failing check never reads "21.6 ≤ 21.6"."""
    base = decimals_for(unit, decimals)
    for places in range(base, base + EXTRA_CHECK_DECIMALS + 1):
        value_str, limit_str = format_fixed(value, places), format_fixed(limit, places)
        if value_str != limit_str or value == limit:
            break
    return value_str, limit_str


def value_text(value: float | str, unit: str, decimals: int | None = None) -> str:
    """A step's value as printed (without the unit). Text values pass through unchanged."""
    if isinstance(value, str):
        return value
    return format_fixed(value, decimals_for(unit, decimals))


# How a check reads. A failing check shows the relation that actually holds: "<=" that fails
# reads ">", so the text says "21.57 > 21.52 ✗", never "21.57 ≤ 21.52 ✗".
_RELATION: dict[Comparator, str] = {"<=": "≤", ">=": "≥", "<": "<", ">": ">", "==": "="}
_RELATION_FAILED: dict[Comparator, str] = {"<=": ">", ">=": "<", "<": "≥", ">": "≤", "==": "≠"}

UTILISATION_DECIMALS = 2


def relation_symbol(comparator: Comparator, status: CheckStatus) -> str:
    """The comparator as printed: the required one, or its negation when the check fails."""
    return (_RELATION_FAILED if status == "fail" else _RELATION)[comparator]


def relation_text(
    value_str: str, comparator: Comparator, status: CheckStatus, limit_str: str, unit: str
) -> str:
    """ "0.93 ≤ 4.38 N/mm²" for a pass, "21.57 > 21.52" for a fail (no glyph)."""
    text = f"{value_str} {relation_symbol(comparator, status)} {limit_str}"
    shown_unit = unit_text(unit)
    return f"{text} {shown_unit}" if shown_unit else text


def utilisation(
    value: float, comparator: Comparator, status: CheckStatus, limit: float
) -> float | None:
    """Demand over capacity for a pass/fail check: value/limit for an upper limit (≤, <),
    limit/value for a lower limit (≥, >). None for "==", info checks, or a zero or negative
    value or limit, where the ratio means nothing. A display ratio, not a code check."""
    if status == "info" or comparator == "==" or value <= 0 or limit <= 0:
        return None
    return value / limit if comparator in ("<=", "<") else limit / value
