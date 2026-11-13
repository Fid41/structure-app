"""Number formatting for the `substituted` line of a calc step."""

import math
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal

from engine.calc_trace.errors import CalcTraceError

DEFAULT_SIG_FIGS = 4
# Outside [ENG_LOWER, ENG_UPPER) numbers use engineering notation (exponent a multiple of 3),
# e.g. 185 × 10⁶. This is a display choice, not an engineering constant.
ENG_LOWER = 1e-3
ENG_UPPER = 1e6
_ENG_STEP = 3
_ENG_MANTISSA_MAX = 1000.0
_SUPERSCRIPT = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")
# Significant figures kept before display rounding. The beam solver returns e.g.
# -148.74999999986647 for an exact -148.75; trimming to 10 s.f. removes that floating-point
# noise so a true half rounds away from zero instead of down. A display choice only.
NOISE_SIG_FIGS = 10


def round_half_away(x: float, decimals: int) -> Decimal:
    """x rounded to `decimals` places (negative = tens, hundreds, ...), ties away from zero,
    on its decimal value after float noise is trimmed: 148.75 -> 148.8, -148.75 -> -148.8,
    1.1475 -> 1.148 at 3 dp. Negative zero becomes zero. The one rounding rule for display."""
    number = Decimal(repr(float(x)))
    if not number.is_finite():
        raise CalcTraceError(f"Cannot format non-finite number {x!r}")
    if number != 0:
        noise_exponent = number.adjusted() - (NOISE_SIG_FIGS - 1)
        number = number.quantize(Decimal(1).scaleb(noise_exponent), rounding=ROUND_HALF_EVEN)
    # Decimal's ROUND_HALF_UP rounds ties away from zero (-0.125 -> -0.13), not towards +inf.
    rounded = number.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    return abs(rounded) if rounded == 0 else rounded


def _strip_zeros(text: str) -> str:
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def _fixed(x: float, sig_figs: int) -> str:
    """x rounded to sig_figs significant figures in plain decimal form, trailing zeros removed."""
    decimals = sig_figs - 1 - math.floor(math.log10(abs(x)))
    return _strip_zeros(f"{round_half_away(x, decimals):f}")


def format_number(x: float, sig_figs: int = DEFAULT_SIG_FIGS) -> str:
    """Format x to `sig_figs` significant figures, trailing zeros removed.

    Examples (4 s.f.): 300 -> "300", 0.070492 -> "0.07049", 185e6 -> "185 × 10⁶",
    0.0004 -> "400 × 10⁻⁶".
    """
    if sig_figs < 1:
        raise CalcTraceError(f"sig_figs must be at least 1, got {sig_figs}")
    if not math.isfinite(x):
        raise CalcTraceError(f"Cannot format non-finite number {x!r}")
    if x == 0:
        return "0"
    if ENG_LOWER <= abs(x) < ENG_UPPER:
        return _fixed(x, sig_figs)
    exponent = math.floor(math.log10(abs(x)) / _ENG_STEP) * _ENG_STEP
    mantissa = _fixed(x / 10.0**exponent, sig_figs)
    if abs(float(mantissa)) >= _ENG_MANTISSA_MAX:  # rounding carried into the next group
        exponent += _ENG_STEP
        mantissa = _fixed(x / 10.0**exponent, sig_figs)
    return f"{mantissa} × 10{str(exponent).translate(_SUPERSCRIPT)}"
