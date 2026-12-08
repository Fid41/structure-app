"""The spec 19 step 3c verification slabs, built through the engine's own commands.

- `grid(code)`: one storey, 3 × 2 bays of 6000 (x) × 4500 (y) mm, columns at every
  intersection, 230 × 450 beams on every line, 175 mm two-way slabs, finishes 1.5 and
  imposed 2.5 kN/m². The bay at (3000, 2250) is a corner panel (Table 3.14 case 4); the bay
  at (9000, 2250) is an edge panel with one long edge discontinuous (case 3).
- `chain(code)`: three one-way bays 4000 × 10000 mm, 175 mm, finishes 1.5 (the middle bay
  3.5) and imposed 2.5: unequal loads, so the strip is analysed with pattern loading.
- `cantilever(code)`: one one-way back slab 4000 × 10000 mm (175 mm, finishes 1.5, imposed
  2.5) and a 1500 mm cantilever slab (175 mm) off its edge beam, finishes 1.5, imposed 3.0
  kN/m² and a 3 kN/m parapet (dead) along its free edge.
"""

import itertools
from typing import Literal

from design.test_slab_designer import floor
from engine.codes.registry import get_code
from engine.design.slab_designer import SlabDesign, design_slabs
from engine.loads import commands as load_cmd
from engine.model import commands as cmd
from engine.model.commands import PlanPoint
from engine.model.elements import Beam, Slab
from engine.model.geometry import Storey
from engine.model.project import Project, new_project
from engine.model.settings import ProjectSettings
from engine.units import kn_per_m2_to_n_per_mm2
from loads.test_self_weight import ok
from model.sample import CREATED

Code = Literal["BS8110", "EC2"]
H_mm = 175.0
FINISHES, QK = 1.5, 2.5
CHAIN_MIDDLE_FINISHES = 3.5
PROJECTION_mm, CANTILEVER_QK, PARAPET_kN_per_m = 1500.0, 3.0, 3.0
BACK_SPAN_mm = 4000.0


def _settings(code: Code) -> ProjectSettings:
    return ProjectSettings(name="Slab verification", code=code, concrete_unit_weight_kN_per_m3=24)


def _area(project: Project, slabs: list[str], load_type: str, value: float) -> Project:
    return ok(load_cmd.add_area_loads(project, slabs, load_type, kn_per_m2_to_n_per_mm2(value)))  # type: ignore[arg-type]


def grid(code: Code) -> Project:
    storey = Storey(id="L1", name="L1", level_mm=0, height_mm=3000)
    project = new_project(_settings(code), CREATED).model_copy(update={"storeys": (storey,)})
    xs, ys = (0.0, 6000.0, 12000.0, 18000.0), (0.0, 4500.0, 9000.0)
    for x, y in itertools.product(xs, ys):
        project = ok(cmd.add_column(project, PlanPoint(x, y), "L1", "L1", 300, 300))
    for y in ys:
        for x0, x1 in itertools.pairwise(xs):
            project = ok(cmd.add_beam(project, "L1", PlanPoint(x0, y), PlanPoint(x1, y)))
    for x in xs:
        for y0, y1 in itertools.pairwise(ys):
            project = ok(cmd.add_beam(project, "L1", PlanPoint(x, y0), PlanPoint(x, y1)))
    for x0, x1 in itertools.pairwise(xs):
        for y0, y1 in itertools.pairwise(ys):
            at = PlanPoint((x0 + x1) / 2, (y0 + y1) / 2)
            project = ok(cmd.add_slab(project, "L1", thickness_mm=H_mm, at=at, slab_type="two_way"))
    slabs = [e.id for e in project.elements if isinstance(e, Slab)]
    project = ok(load_cmd.set_load_types(project, ["dead", "superimposed_dead", "imposed"]))
    project = _area(project, slabs, "superimposed_dead", FINISHES)
    return _area(project, slabs, "imposed", QK)


def slab_at(project: Project, x: float, y: float) -> str:
    """The slab whose panel contains the point (its label point is the bay centre here)."""
    xy = {n.id: (n.x_mm, n.y_mm) for n in project.nodes}
    beams = {e.id: e for e in project.elements if isinstance(e, Beam)}
    for e in project.elements:
        if isinstance(e, Slab) and e.cantilever is None:
            pts = [xy[n] for b in e.boundary for n in (beams[b].start_node, beams[b].end_node)]
            if min(p[0] for p in pts) < x < max(p[0] for p in pts) and min(
                p[1] for p in pts
            ) < y < max(p[1] for p in pts):
                return e.id
    raise AssertionError((x, y))


def chain(code: Code) -> Project:
    project = floor(bays=3, code=code)  # finishes 1.5, imposed 2.5 on every bay
    middle = slab_at(project, 6000, 5000)
    return _area(project, [middle], "superimposed_dead", CHAIN_MIDDLE_FINISHES - FINISHES)


def cantilever(code: Code) -> Project:
    project = floor(bays=1, code=code, width_mm=BACK_SPAN_mm)
    x = {n.id: n.x_mm for n in project.nodes}
    edge = next(
        e for e in project.elements if isinstance(e, Beam) and x[e.start_node] == x[e.end_node] == 0
    )
    project = ok(
        cmd.add_cantilever_slab(
            project, "L1", edge.id, PROJECTION_mm, PlanPoint(-1000, 5000), thickness_mm=H_mm
        )
    )
    slab = cantilever_slab(project)
    project = _area(project, [slab], "superimposed_dead", FINISHES)
    project = _area(project, [slab], "imposed", CANTILEVER_QK)
    return ok(
        load_cmd.add_line_loads(
            project,
            [slab],
            "dead",
            PARAPET_kN_per_m,
            "Parapet",  # 1 kN/m = 1 N/mm
        )
    )


def cantilever_slab(project: Project) -> str:
    return next(e.id for e in project.elements if isinstance(e, Slab) and e.cantilever)


def back_slab(project: Project) -> str:
    return next(e.id for e in project.elements if isinstance(e, Slab) and not e.cantilever)


def designed(project: Project) -> dict[str, SlabDesign]:
    code = get_code(project.settings.code, project.settings.code_settings())
    return {d.slab_id: d for d in design_slabs(project, code)}


def value(design: SlabDesign, suffix: str) -> float:
    """The value of the one step whose id ends with `suffix`."""
    found = [s for s in design.result.steps if s.id.endswith(suffix)]
    assert len(found) == 1, (suffix, [s.id for s in found])
    v = found[0].value
    assert isinstance(v, int | float), (suffix, v)
    return float(v)


def text(design: SlabDesign, suffix: str) -> str:
    found = [s for s in design.result.steps if s.id.endswith(suffix)]
    assert len(found) == 1, (suffix, [s.id for s in found])
    return str(found[0].value)
