"""DesignResult status always agrees with its step checks."""

import pytest

from engine.calc_trace import CalcStep, CalcTraceError, Check, DesignResult
from engine.calc_trace.types import CheckStatus


def make_step(step_id: str, status: CheckStatus | None) -> CalcStep:
    check = None if status is None else Check(limit=1.0, comparator="<=", status=status)
    return CalcStep(
        id=step_id,
        group="test",
        title="t",
        clause="c",
        formula="x = a",
        substituted="x = 1",
        value=1.0,
        unit="-",
        check=check,
    )


def test_status_is_pass_when_all_checks_pass_or_info() -> None:
    steps = (make_step("a", "pass"), make_step("b", "info"), make_step("c", None))
    assert DesignResult.from_steps(steps).status == "pass"


def test_status_is_fail_when_any_check_fails() -> None:
    steps = (make_step("a", "pass"), make_step("b", "fail"), make_step("c", "pass"))
    assert DesignResult.from_steps(steps).status == "fail"


def test_steps_without_checks_give_pass() -> None:
    assert DesignResult.from_steps((make_step("a", None),)).status == "pass"


def test_no_steps_gives_pass() -> None:
    assert DesignResult.from_steps(()).status == "pass"


def test_pass_status_with_failing_step_is_rejected() -> None:
    with pytest.raises(CalcTraceError):
        DesignResult(status="pass", steps=(make_step("a", "fail"),))


def test_fail_status_with_no_failing_step_is_rejected() -> None:
    with pytest.raises(CalcTraceError):
        DesignResult(status="fail", steps=(make_step("a", "pass"),))


def test_from_steps_copies_reinforcement() -> None:
    reinforcement: dict[str, float | str] = {"bars": "3H16"}
    result = DesignResult.from_steps((), reinforcement=reinforcement)
    reinforcement["bars"] = "changed"
    assert result.reinforcement == {"bars": "3H16"}
