"""The 4-storey test building of spec 15 §6 (unit 4.3), built through the model commands.

Grid 2 × 6 m (x) by 2 × 4.5 m (y); 9 columns 300 × 300 through all four storeys of 3 m;
beams 230 × 450 on every grid line on every storey; a 150 mm two-way slab in each bay.
Loads per slab: superimposed dead 1.5 kN/m²; imposed 2.5 kN/m² on L1-L3; roof imposed
0.75 kN/m² on the roof (L4). Concrete 24 kN/m³ (BS 8110 default; set for EC2 runs too).

`building_4storey.mtsd` beside this file is the same project saved, to open in the app;
regenerate it with `UPDATE_FIXTURES=1` (see `tests/analysis/test_takedown.py`).
"""

import itertools
from pathlib import Path

from engine.io.project_store import create_project, save_project
from engine.loads import commands as load_cmd
from engine.model import commands as cmd
from engine.model.commands import PlanPoint
from engine.model.geometry import Storey
from engine.model.loads import ProjectLoadType
from engine.model.project import Project, new_project, revalidated
from engine.model.settings import ProjectSettings
from engine.units import kn_per_m2_to_n_per_mm2
from model.sample import CREATED

MTSD = Path(__file__).with_name("building_4storey.mtsd")
XS = (0, 6000, 12000)
YS = (0, 4500, 9000)
STOREYS = ("L1", "L2", "L3", "L4")  # L4 is the roof
STOREY_HEIGHT_mm = 3000
COLUMN_mm = 300


def _ok(applied: cmd.Applied) -> Project:
    return revalidated(applied.project)


def build(settings: ProjectSettings | None = None) -> Project:
    base = settings or ProjectSettings(name="Building 4 storey", concrete_unit_weight_kN_per_m3=24)
    storeys = tuple(
        Storey(id=s, name=s, level_mm=i * STOREY_HEIGHT_mm, height_mm=STOREY_HEIGHT_mm)
        for i, s in enumerate(STOREYS)
    )
    project = new_project(base, CREATED).model_copy(update={"storeys": storeys})
    for x in XS:
        for y in YS:
            project = _ok(
                cmd.add_column(project, PlanPoint(x, y), "L1", "L4", COLUMN_mm, COLUMN_mm)
            )
    slabs: dict[str, list[str]] = {}
    for storey in STOREYS:
        for y in YS:
            for x0, x1 in itertools.pairwise(XS):
                project = _ok(cmd.add_beam(project, storey, PlanPoint(x0, y), PlanPoint(x1, y)))
        for x in XS:
            for y0, y1 in itertools.pairwise(YS):
                project = _ok(cmd.add_beam(project, storey, PlanPoint(x, y0), PlanPoint(x, y1)))
        before = {e.id for e in project.elements}
        for x in (3000, 9000):
            for y in (2250, 6750):
                project = _ok(cmd.add_slab(project, storey, thickness_mm=150, at=PlanPoint(x, y)))
        slabs[storey] = sorted({e.id for e in project.elements} - before)
    types: list[ProjectLoadType] = ["dead", "superimposed_dead", "imposed", "roof_imposed"]
    project = _ok(load_cmd.set_load_types(project, types))
    every = [s for ids in slabs.values() for s in ids]
    project = _area(project, every, "superimposed_dead", 1.5)
    project = _area(project, [s for k in STOREYS[:3] for s in slabs[k]], "imposed", 2.5)
    return _area(project, slabs["L4"], "roof_imposed", 0.75)


def _area(
    project: Project, slab_ids: list[str], load_type: ProjectLoadType, kn_per_m2: float
) -> Project:
    value = kn_per_m2_to_n_per_mm2(kn_per_m2)
    return _ok(load_cmd.add_area_loads(project, slab_ids, load_type, value))


def write_mtsd(path: Path = MTSD) -> None:
    """Save `build()` as a project file (replacing any earlier one)."""
    path.unlink(missing_ok=True)
    project = build()
    create_project(path, project.settings, CREATED)
    save_project(path, project, CREATED)
