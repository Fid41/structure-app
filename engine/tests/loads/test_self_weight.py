"""Self-weight (spec 14 step 1), against hand calculations beside each test. Two 6 × 4.5 m
bays of 230 × 450 beams on a 3.5 m storey; γ 24 kN/m³ (BS 8110 default) unless stated.
Beam rule (founder): (b·h - covered width × hs)·γ, covered width b/2 per side with a slab."""

import pytest

from engine.codes import get_code
from engine.loads.self_weight import SelfWeights, self_weights, unit_weight_kN_per_m3
from engine.model import commands as cmd
from engine.model.commands import PlanPoint
from engine.model.elements import Beam
from engine.model.geometry import Storey
from engine.model.project import Project, new_project, revalidated
from engine.model.settings import ProjectSettings
from model.sample import CREATED

KN = 1e3


def empty(settings: ProjectSettings | None = None) -> Project:
    storeys = (
        Storey(id="S1", name="Ground", level_mm=0, height_mm=3500),
        Storey(id="S2", name="First", level_mm=3500, height_mm=3000),
    )
    project = new_project(settings or ProjectSettings(), CREATED)
    return project.model_copy(update={"storeys": storeys})


def ok(applied: cmd.Applied) -> Project:
    return revalidated(applied.project)


def beam(project: Project, x1: float, y1: float, x2: float, y2: float) -> Project:
    return ok(cmd.add_beam(project, "S1", PlanPoint(x1, y1), PlanPoint(x2, y2), 230, 450))


def two_bays(project: Project, right_thickness_mm: float = 150) -> Project:
    """Bays 0-6000 and 6000-12000 by 0-4500, a slab in each (left 150 mm)."""
    for x in (0, 6000, 12000):
        project = beam(project, x, 0, x, 4500)
    for y in (0, 4500):
        project = beam(project, 0, y, 6000, y)
        project = beam(project, 6000, y, 12000, y)
    project = ok(cmd.add_slab(project, "S1", thickness_mm=150, at=PlanPoint(3000, 2000)))
    return ok(
        cmd.add_slab(project, "S1", thickness_mm=right_thickness_mm, at=PlanPoint(9000, 2000))
    )


def beam_at(project: Project, x1: float, y1: float, x2: float, y2: float) -> str:
    nodes = {n.id: (n.x_mm, n.y_mm) for n in project.nodes}
    for e in project.elements:
        if isinstance(e, Beam) and {nodes[e.start_node], nodes[e.end_node]} == {(x1, y1), (x2, y2)}:
            return e.id
    raise AssertionError("beam not found")


def line_kN_per_m(weights: SelfWeights, beam_id: str) -> float:
    return next(b.line_N_per_mm for b in weights.beams if b.beam_id == beam_id)  # N/mm = kN/m


def test_slab_pressure_and_total() -> None:
    # 0.150 m × 24 = 3.6 kN/m²; 6 × 4.5 m panel (centrelines) = 27 m² → 97.2 kN
    w = self_weights(two_bays(empty()), 24)
    slab = w.slabs[0]
    assert slab.area_mm2 == pytest.approx(27e6)
    assert slab.pressure_N_per_mm2 * KN == pytest.approx(3.6)  # N/mm² × 1000 = kN/m²
    assert slab.total_N / KN == pytest.approx(97.2)


def test_internal_edge_and_bare_beams() -> None:
    project = beam(two_bays(empty()), 20000, 0, 26000, 0)  # a beam with no slab
    w = self_weights(project, 24)
    # internal (slab both sides): (0.23 × 0.45 - 0.23 × 0.15) × 24 = 1.656 kN/m
    assert line_kN_per_m(w, beam_at(project, 6000, 0, 6000, 4500)) == pytest.approx(1.656)
    # edge (one side): (0.23 × 0.45 - 0.115 × 0.15) × 24 = 2.070 kN/m
    for edge in ((0, 0, 0, 4500), (0, 0, 6000, 0), (6000, 4500, 12000, 4500)):
        assert line_kN_per_m(w, beam_at(project, *edge)) == pytest.approx(2.0700)
    # no slab: 0.23 × 0.45 × 24 = 2.484 kN/m
    assert line_kN_per_m(w, beam_at(project, 20000, 0, 26000, 0)) == pytest.approx(2.484)


def test_internal_beam_between_slabs_of_different_thickness() -> None:
    # 0.23 × 0.45 - 0.115 × 0.15 - 0.115 × 0.20 = 0.06325 m² × 24 = 1.518 kN/m
    project = two_bays(empty(), right_thickness_mm=200)
    w = self_weights(project, 24)
    assert line_kN_per_m(w, beam_at(project, 6000, 0, 6000, 4500)) == pytest.approx(1.518)


def test_a_cantilever_slab_does_not_cover_its_beam() -> None:
    project = two_bays(empty())
    edge = beam_at(project, 0, 0, 6000, 0)
    project = ok(cmd.add_cantilever_slab(project, "S1", edge, 1500, PlanPoint(3000, -500), 150))
    w = self_weights(project, 24)
    # the cantilever starts at the beam's outer face: still an edge beam, 2.070 kN/m
    assert line_kN_per_m(w, edge) == pytest.approx(2.0700)
    cantilever = next(s for s in w.slabs if s.area_mm2 == pytest.approx(9e6))
    # 6.0 m beam × 1.5 m projection = 9 m² × 3.6 kN/m² = 32.4 kN
    assert cantilever.total_N / KN == pytest.approx(32.4)


def test_beam_cantilever_and_back_slab_add_up_to_the_concrete_with_no_gap_or_overlap() -> None:
    project = two_bays(empty())
    edge = beam_at(project, 0, 0, 6000, 0)
    project = ok(cmd.add_cantilever_slab(project, "S1", edge, 1500, PlanPoint(3000, -500), 150))
    w = self_weights(project, 24)
    beam_kN = line_kN_per_m(w, edge) * 6.0
    cantilever_kN = next(s.total_N for s in w.slabs if s.area_mm2 == pytest.approx(9e6)) / KN
    back_kN = w.slabs[0].total_N / KN  # the left bay, to its beams' centrelines
    # Concrete by hand, along the 6 m edge beam:
    #   whole beam 0.23 × 0.45 × 6 = 0.621 m³
    #   cantilever from the outer face 1.5 × 0.15 × 6 = 1.350 m³
    #   back slab to the centrelines 6 × 4.5 × 0.15 = 4.050 m³, less its 0.115 m strip over
    #   this beam 0.115 × 0.15 × 6 = 0.1035 m³ (counted once, here in the whole beam)
    # (the back slab's strips over its other three beams are taken off those beams instead)
    volume_m3 = 0.621 + 1.350 + 4.050 - 0.1035  # 5.9175 m³ × 24 = 142.02 kN
    assert beam_kN + cantilever_kN + back_kN == pytest.approx(volume_m3 * 24)
    assert volume_m3 * 24 == pytest.approx(142.02)


def test_columns_over_every_storey_they_span() -> None:
    project = ok(cmd.add_column(empty(), PlanPoint(0, 0), "S1", "S2", 300, 300))
    w = self_weights(project, 24)
    # 0.3 × 0.3 × 3.5 × 24 = 7.56 kN; 0.3 × 0.3 × 3.0 × 24 = 6.48 kN
    assert [(c.storey_id, round(c.total_N / KN, 6)) for c in w.columns] == [
        ("S1", 7.56),
        ("S2", 6.48),
    ]


def test_walls_t_by_length_by_storey_height() -> None:
    project = ok(
        cmd.add_wall(
            empty(), "S1", None, [PlanPoint(0, 0), PlanPoint(0, 3000), PlanPoint(2000, 3000)], 200
        )
    )
    (wall,) = self_weights(project, 24).walls
    # L = 3 + 2 = 5 m; 0.2 × 3.5 × 24 = 16.8 kN/m; × 5 m = 84 kN
    assert wall.length_mm == pytest.approx(5000)
    assert wall.line_N_per_mm == pytest.approx(16.8)
    assert wall.total_N / KN == pytest.approx(84.0)


def test_unit_weight_from_the_code_or_the_project() -> None:
    bs = ProjectSettings()
    ec2 = ProjectSettings(code="EC2")
    assert unit_weight_kN_per_m3(bs, get_code("BS8110", bs.code_settings())) == 24
    assert unit_weight_kN_per_m3(ec2, get_code("EC2", ec2.code_settings())) == 25
    given = ProjectSettings(code="EC2", concrete_unit_weight_kN_per_m3=23.5)
    assert unit_weight_kN_per_m3(given, get_code("EC2", given.code_settings())) == 23.5


def test_ec2_default_25_kn_per_m3() -> None:
    project = two_bays(empty(ProjectSettings(code="EC2")))
    settings = project.settings
    w = self_weights(
        project, unit_weight_kN_per_m3(settings, get_code("EC2", settings.code_settings()))
    )
    # 0.15 × 25 = 3.75 kN/m²; internal beam 0.069 × 25 = 1.725 kN/m; edge 0.08625 × 25 = 2.15625
    assert w.slabs[0].pressure_N_per_mm2 * KN == pytest.approx(3.75)
    assert line_kN_per_m(w, beam_at(project, 6000, 0, 6000, 4500)) == pytest.approx(1.725)
    assert line_kN_per_m(w, beam_at(project, 0, 0, 0, 4500)) == pytest.approx(2.15625)


def test_a_broken_slab_is_skipped() -> None:
    project = two_bays(empty())
    gone = beam_at(project, 12000, 0, 12000, 4500)
    elements = tuple(e for e in project.elements if e.id != gone)
    # a slab whose boundary no longer closes (kept by the model, reported by spec 12)
    broken = project.model_copy(update={"elements": elements})
    w = self_weights(broken, 24)
    assert len(w.slabs) == 1


def test_empty_project() -> None:
    w = self_weights(empty(), 24)
    assert (w.slabs, w.beams, w.columns, w.walls) == ((), (), (), ())
