"""Calc trace records survive a round trip through the Pydantic API models and JSON."""

import pytest

from engine.calc_trace import CalcTraceError, DesignResult, Suggestion, trace
from engine.calc_trace.schemas import DesignResultModel


def sample_result() -> DesignResult:
    checked = trace.step(
        id="a",
        group="flexure",
        title="K",
        clause="clause",
        formula="K = M / (b d² fcu)",
        template="K = {M} / ({b} × {d}² × {fcu})",
        values={"M": 185.0e6, "b": 300, "d": 540, "fcu": 30},
        value=0.0705,
        unit="-",
        limit=0.05,
        comparator="<=",
    )
    unchecked = trace.step(
        id="b",
        group="detailing",
        title="Bars",
        clause="clause",
        formula="bars",
        template="bars",
        values={},
        value="3H16",
        unit="",
    )
    suggestion = Suggestion(message="Increase h to 525 mm", field="h_mm", proposed_value=525.0)
    return DesignResult.from_steps(
        (checked, unchecked), (suggestion,), {"bars": "3H16", "As_mm2": 603.0}
    )


def test_round_trip_through_json_is_lossless() -> None:
    original = sample_result()
    text = DesignResultModel.from_domain(original).model_dump_json()
    restored = DesignResultModel.model_validate_json(text).to_domain()
    assert restored == original
    assert restored.status == "fail"


def test_string_and_number_values_keep_their_type() -> None:
    text = DesignResultModel.from_domain(sample_result()).model_dump_json()
    restored = DesignResultModel.model_validate_json(text).to_domain()
    assert restored.steps[0].value == 0.0705
    assert restored.steps[1].value == "3H16"
    assert restored.suggestions[0].proposed_value == 525.0


def test_inconsistent_status_from_json_is_rejected() -> None:
    model = DesignResultModel.from_domain(sample_result())
    tampered = model.model_copy(update={"status": "pass"})
    with pytest.raises(CalcTraceError):
        tampered.to_domain()
