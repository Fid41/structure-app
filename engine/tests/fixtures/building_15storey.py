"""The 15-storey test building: 6 × 6 bays (49 columns, 84 beams, 36 slabs a storey, pads
under every column; 2584 elements), built with the engine's pure command functions. Used by
the validation, dependency and takedown speed tests through the session fixture
`building_15storey` (`tests/conftest.py`)."""

from datetime import UTC, datetime
from itertools import pairwise

from engine.model import commands
from engine.model.commands import PlanPoint
from engine.model.copy_storey import copy_storey
from engine.model.geometry import Grid, GridLine, Storey, stack_storeys
from engine.model.project import Project, new_project, revalidated
from engine.model.settings import ProjectSettings

XS = [i * 6000.0 for i in range(7)]
YS = [j * 5000.0 for j in range(7)]
STOREYS = 15


def build() -> Project:
    """The 15-storey model (2584 elements); built once per test session (`tests/conftest.py`)."""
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
