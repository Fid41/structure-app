"""trace.step builder: substituted text and check status."""

import pytest

from engine.calc_trace import CalcStep, CalcTraceError, trace
from engine.calc_trace.types import CheckStatus, Comparator


def k_step(
    value: float, limit: float | None = None, comparator: Comparator | None = None
) -> CalcStep:
    return trace.step(
        id="beam.B1.flexure.span1.K",
        group="flexure",
        title="K",
        clause="clause",
        formula="K = M / (b d² fcu)",
        template="K = {M} / ({b} × {d}² × {fcu})",
        values={"M": 185.0e6, "b": 300, "d": 540, "fcu": 30},
        value=value,
        unit="-",
        limit=limit,
        comparator=comparator,
    )


def test_substituted_uses_consistent_formatting() -> None:
    step = trace.step(
        id="s",
        group="g",
        title="t",
        clause="c",
        formula="K = M / (b d² fcu)",
        template="K = {M} / ({b} × {d}² × {fcu})",
        values={"M": 185.0e6, "b": 300, "d": 540, "fcu": 30},
        value=0.0705,
        unit="-",
    )
    assert step.substituted == "K = 185 × 10⁶ / (300 × 540² × 30)"
    assert step.check is None
    assert step.formula == "K = M / (b d² fcu)"


@pytest.mark.parametrize(
    ("value", "comparator", "limit", "expected"),
    [
        (1.0, "<=", 1.0, "pass"),
        (1.1, "<=", 1.0, "fail"),
        (1.0, ">=", 1.0, "pass"),
        (0.9, ">=", 1.0, "fail"),
        (0.9, "<", 1.0, "pass"),
        (1.0, "<", 1.0, "fail"),
        (1.1, ">", 1.0, "pass"),
        (1.0, ">", 1.0, "fail"),
        (1.0, "==", 1.0, "pass"),
        (1.1, "==", 1.0, "fail"),
    ],
)
def test_check_status_from_value(
    value: float, comparator: Comparator, limit: float, expected: CheckStatus
) -> None:
    step = trace.step(
        id="s",
        group="g",
        title="t",
        clause="c",
        formula="x",
        template="x",
        values={},
        value=value,
        unit="-",
        limit=limit,
        comparator=comparator,
    )
    assert step.check is not None
    assert step.check.status == expected
    assert step.check.limit == limit
    assert step.check.comparator == comparator


def test_missing_template_value_raises() -> None:
    with pytest.raises(CalcTraceError):
        trace.substitute("x = {a} / {b}", {"a": 1.0})


def test_limit_without_comparator_raises() -> None:
    with pytest.raises(CalcTraceError):
        k_step(0.07, limit=0.156)


def test_comparator_without_limit_raises() -> None:
    with pytest.raises(CalcTraceError):
        k_step(0.07, comparator="<=")


def test_checked_step_needs_numeric_value() -> None:
    with pytest.raises(CalcTraceError):
        trace.step(
            id="s",
            group="g",
            title="t",
            clause="c",
            formula="x",
            template="x",
            values={},
            value="text",
            unit="-",
            limit=1.0,
            comparator="<=",
        )


def test_custom_sig_figs_in_substitute() -> None:
    assert trace.substitute("{a}", {"a": 0.070492}, sig_figs=2) == "0.07"
