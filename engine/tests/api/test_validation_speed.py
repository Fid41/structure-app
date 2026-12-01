"""Validation speed regression (spec 12 step 2): a 15-storey model with 6 × 6 bays (49
columns, 84 beams, 36 slabs a storey, pads under every column; 2584 elements) must validate
in under 1.5 s. It took 9.4 s before the per-storey lookups (every beam end, column and
span scanned all elements); 0.35 s after (measured on the founder's machine).

The model is built once per test session with the engine's pure command functions (the
same functions the commands endpoint calls, without its responses and autosave), then the
whole project model check runs on it once."""

import time

import pytest

from engine.model.project import Project
from engine.validation.rules import validate

# Timing-sensitive (timers, child processes, time bounds): run in the serial pass.
pytestmark = pytest.mark.timing

VALIDATE_MAX_s = 1.5  # regression limit (founder); measured 0.35 s
XS = [i * 6000.0 for i in range(7)]
YS = [j * 5000.0 for j in range(7)]
STOREYS = 15


def test_a_15_storey_model_validates_in_under_1_5_s(building_15storey: Project) -> None:
    assert len(building_15storey.elements) == 2584
    validate(building_15storey)  # warm up imports and caches outside the timing
    times = []
    for _ in range(3):
        start = time.perf_counter()
        report = validate(building_15storey)
        times.append(time.perf_counter() - start)
    assert min(times) < VALIDATE_MAX_s, times
    # the model is valid apart from its height (15 storeys, no walls)
    assert [i.rule_id for i in report.issues] == ["TALL_NO_WALLS"]
