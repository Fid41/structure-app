"""Validation speed regression (spec 12 step 2): a 15-storey model with 6 × 6 bays (49
columns, 84 beams, 36 slabs a storey, pads under every column; 2584 elements) must validate
in under 1.5 s. It took 9.4 s before the per-storey lookups (every beam end, column and
span scanned all elements); 0.35 s after (measured on the founder's machine)."""

import time
from itertools import pairwise
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from engine.api import create_app
from engine.validation.rules import validate

from .test_commands import call, project_of
from .test_project import TOKEN, post

VALIDATE_MAX_s = 1.5  # regression limit (founder); measured 0.35 s
XS = [i * 6000 for i in range(7)]
YS = [j * 5000 for j in range(7)]


def _command(client: TestClient, body: dict[str, Any]) -> Any:
    return call(client, "POST", "commands", body)


def _building(tmp_path: Path) -> TestClient:
    client = TestClient(create_app(TOKEN))
    assert post(client, "create", {"path": str(tmp_path / "big.mtsd")}).status_code == 200
    lines = [{"label": chr(65 + i), "axis": "x", "offset": x} for i, x in enumerate(XS)]
    lines += [{"label": str(j + 1), "axis": "y", "offset": y} for j, y in enumerate(YS)]
    call(client, "POST", "project/grids", {"lines": lines})
    for k in range(15):
        call(client, "POST", "project/storeys", {"name": f"L{k}", "height": 3000})
    columns = [
        _command(client, {"type": "add_column", "at": {"x_mm": x, "y_mm": y}, "storey_from": "S1"})[
            "created"
        ][0]
        for x in XS
        for y in YS
    ]
    beam = {"type": "add_beam", "storey_id": "S1"}
    for y in YS:
        for a, b in pairwise(XS):
            _command(
                client, beam | {"start": {"x_mm": a, "y_mm": y}, "end": {"x_mm": b, "y_mm": y}}
            )
    for x in XS:
        for a, b in pairwise(YS):
            _command(
                client, beam | {"start": {"x_mm": x, "y_mm": a}, "end": {"x_mm": x, "y_mm": b}}
            )
    for x in XS[:-1]:
        for y in YS[:-1]:
            at = {"x_mm": x + 3000, "y_mm": y + 2500}
            _command(client, {"type": "add_slab", "storey_id": "S1", "at": at})
    soil = _command(
        client,
        {
            "type": "add_soil",
            "name": "Laterite",
            "bearing_capacity_kPa": 150,
            "unit_weight_kN_per_m3": 19,
            "founding_depth": 1500,
        },
    )["created"][0]
    pads = {"type": "add_foundation", "foundation_type": "pad", "supports": columns}
    _command(client, pads | {"soil_ref": soil})
    targets = [f"S{k}" for k in range(2, 16)]
    _command(client, {"type": "copy_storey", "source": "S1", "targets": targets})
    return client


def test_a_15_storey_model_validates_in_under_1_5_s(tmp_path: Path) -> None:
    client = _building(tmp_path)
    project = project_of(call(client, "GET", "project/grids-storeys"))
    assert len(project.elements) == 2584
    validate(project)  # warm up imports and caches outside the timing
    times = []
    for _ in range(3):
        start = time.perf_counter()
        report = validate(project)
        times.append(time.perf_counter() - start)
    assert min(times) < VALIDATE_MAX_s, times
    # the model is valid apart from its height (15 storeys, no walls)
    assert [i.rule_id for i in report.issues] == ["TALL_NO_WALLS"]
    post(client, "close")
