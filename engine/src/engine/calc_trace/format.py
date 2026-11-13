"""Number formatting for the `substituted` line of a calc step."""

import math

from engine.calc_trace.errors import CalcTraceError

DEFAULT_SIG_FIGS = 4
# Outside [ENG_LOWER, ENG_UPPER) numbers use engineering notation (exponent a multiple of 3),
# e.g. 185 × 10⁶. This is a display choice, not an engineering constant.
ENG_LOWER = 1e-3
ENG_UPPER = 1e6
_ENG_STEP = 3
_ENG_MANTISSA_MAX = 1000.0
_SUPERSCRIPT = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")


def _strip_zeros(text: str) -> str:
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def _fixed(x: float, sig_figs: int) -> str:
    """x rounded to sig_figs significant figures in plain decimal form, trailing zeros removed."""
    decimals = sig_figs - 1 - math.floor(math.log10(abs(x)))
    if decimals > 0:
        return _strip_zeros(f"{x:.{decimals}f}")
    return f"{round(x, decimals):.0f}"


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
