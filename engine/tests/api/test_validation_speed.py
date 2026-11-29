"""Validation speed regression (spec 12 step 2): a 15-storey model with 6 × 6 bays (49
columns, 84 beams, 36 slabs a storey, pads under every column; 2584 elements) must validate
in under 1.5 s. It took 9.4 s before the per-storey lookups (every beam end, column and
span scanned all elements); 0.35 s after (measured on the founder's machine).

The model is built once per test session with the engine's pure command functions (the
same functions the commands endpoint calls, without its responses and autosave), then the
whole project model check runs on it once."""

import time
from datetime import UTC, datetime
from itertools import pairwise

import pytest

from engine.model import commands
from engine.model.commands import PlanPoint
from engine.model.copy_storey import copy_storey
from engine.model.geometry import Grid, GridLine, Storey, stack_storeys
from engine.model.project import Project, new_project, revalidated
from engine.model.settings import ProjectSettings
from engine.validation.rules import validate

VALIDATE_MAX_s = 1.5  # regression limit (founder); measured 0.35 s
XS = [i * 6000.0 for i in range(7)]
YS = [j * 5000.0 for j in range(7)]
STOREYS = 15


@pytest.fixture(scope="session")
def building() -> Project:
    project = new_project(ProjectSettings(), datetime(2026, 11, 29, tzinfo=UTC))
    lines = [GridLine(label=chr(65 + i), axis="x", offset_mm=x) for i, x in enumerate(XS)]
    lines += [GridLine(label=str(j + 1), axis="y", offset_mm=y) for j, y in enumerate(YS)]
    storeys = [
        Storey(id=f"S{k + 1}", name=f"L{k}", level_mm=0, height_mm=3000) for k in range(STOREYS)
    ]
    project = project.model_copy(
        update={
            "grids": (Grid(id="G1", lines=tuple(lines)),),
            "storeys": stack_storeys(0, storeys),
        }
    )
    columns: list[str] = []
    for x in XS:
        for y in YS:
            applied = commands.add_column(project, PlanPoint(x, y), "S1")
            project, columns = applied.project, [*columns, *applied.created]
    for y in YS:
        for a, b in pairwise(XS):
            project = commands.add_beam(project, "S1", PlanPoint(a, y), PlanPoint(b, y)).project
    for x in XS:
        for a, b in pairwise(YS):
            project = commands.add_beam(project, "S1", PlanPoint(x, a), PlanPoint(x, b)).project
    for x in XS[:-1]:
        for y in YS[:-1]:
            project = commands.add_slab(project, "S1", at=PlanPoint(x + 3000, y + 2500)).project
    soil = commands.add_soil(
        project,
        {
            "name": "Laterite",
            "bearing_capacity_kPa": 150,
            "unit_weight_kN_per_m3": 19,
            "founding_depth_mm": 1500,
        },
    )
    project = commands.add_foundation(soil.project, "pad", columns, soil.created[0]).project
    targets = [f"S{k + 1}" for k in range(1, STOREYS)]
    return revalidated(copy_storey(project, "S1", targets).project)


def test_a_15_storey_model_validates_in_under_1_5_s(building: Project) -> None:
    assert len(building.elements) == 2584
    validate(building)  # warm up imports and caches outside the timing
    times = []
    for _ in range(3):
        start = time.perf_counter()
        report = validate(building)
        times.append(time.perf_counter() - start)
    assert min(times) < VALIDATE_MAX_s, times
    # the model is valid apart from its height (15 storeys, no walls)
    assert [i.rule_id for i in report.issues] == ["TALL_NO_WALLS"]
