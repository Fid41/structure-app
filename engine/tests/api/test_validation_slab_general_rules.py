"""Model validation rules (spec 12 step 1), slab and general rules: a failing and a
passing model per rule, and a test at each threshold edge. Builders and fixtures from
`test_validation_rules.py`.

Grid A 0 / B 6000, 1 0 / 2 4500; storeys S1 Ground, S2 First (open_with_grid).
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app
from engine.model.elements import Slab, SlabCantilever
from engine.model.loads import AreaLoad, LineLoad, LoadCase, PointLoad
from engine.model.project import Project, revalidated

from .test_commands import call, open_with_grid
from .test_project import TOKEN
from .test_validation_rules import CORNERS, Model, issues


@pytest.fixture
def model(tmp_path: Path) -> Model:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "job.mtsd")
    return Model(client)


@pytest.fixture
def frame(model: Model) -> Model:
    """The valid one-bay frame of `test_validation_rules.py`."""
    columns = [model.column(c) for c in CORNERS]
    model.loop(*CORNERS)
    model.slab((3000, 2250))
    model.pads(columns, model.soil(founding_depth=1500))
    return model


# --- slabs ----------------------------------------------------------------------------


def test_broken_slab_boundary(frame: Model) -> None:
    frame.beam((3000, 0), (3000, 4500))  # splits S1's panel
    (found,) = issues(frame.project(), "SLAB_BOUNDARY_BROKEN")
    assert found.severity == "error"
    assert found.message == "S1: its beams and walls no longer close exactly one panel"
    assert found.fix == "Restore the beams or walls round S1, or delete it and place it again."


def with_slab_loads(project: Project, *loads: AreaLoad | LineLoad | PointLoad) -> Project:
    case = LoadCase(id="imposed", name="Imposed", load_type="imposed")
    updated = project.loads.model_copy(update={"cases": (case,), "applied": loads})
    return revalidated(project.model_copy(update={"loads": updated}))


def test_slab_line_load_is_an_error(frame: Model) -> None:
    project = with_slab_loads(
        frame.project(), LineLoad(id="L1", case_id="imposed", target_id="S1", value_N_per_mm=2.0)
    )
    (found,) = issues(project, "SLAB_LOAD_NOT_DISTRIBUTED")
    assert (found.severity, found.select_keys) == ("error", ("element:S1",))
    assert found.message == (
        "S1 has a line load that analysis can't distribute yet: move it onto a beam, or remove it"
    )
    assert found.fix == "Move the load onto a beam, or remove it."


def test_slab_line_and_point_loads_are_counted(frame: Model) -> None:
    project = with_slab_loads(
        frame.project(),
        LineLoad(id="L1", case_id="imposed", target_id="S1", value_N_per_mm=2.0),
        LineLoad(id="L2", case_id="imposed", target_id="S1", value_N_per_mm=1.0),
        PointLoad(id="L3", case_id="imposed", target_id="S1", value_N=5000.0),
    )
    (found,) = issues(project, "SLAB_LOAD_NOT_DISTRIBUTED")
    assert found.message == (
        "S1 has 2 line loads and a point load that analysis can't distribute yet: "
        "move them onto a beam, or remove them"
    )


def test_slab_area_load_is_not_an_error(frame: Model) -> None:
    project = with_slab_loads(
        frame.project(),
        AreaLoad(id="L1", case_id="imposed", target_id="S1", value_N_per_mm2=0.0025),
    )
    assert issues(project, "SLAB_LOAD_NOT_DISTRIBUTED") == []


def test_irregular_panel_is_an_error(model: Model) -> None:
    model.loop((0, 0), (6000, 0), (6000, 2000), (2000, 2000), (2000, 4500), (0, 4500))
    slab = model.slab((500, 500))
    (found,) = issues(model.project(), "SLAB_IRREGULAR")
    assert (found.severity, found.select_keys) == ("error", (f"element:{slab}",))
    assert found.message == f"{slab}: irregular panel: design not supported in v1"
    assert found.fix == "Add a beam to split it into rectangular panels."


def test_panel_with_an_opening_is_an_error(frame: Model) -> None:
    assert issues(frame.project(), "SLAB_OPENING") == []
    inner = frame.loop((2000, 1500), (4000, 1500), (4000, 3000), (2000, 3000))
    (found,) = issues(frame.project(), "SLAB_OPENING")
    assert found.severity == "error"
    assert found.select_keys[0] == "element:S1"
    assert set(found.select_keys[1:]) == {f"element:{b}" for b in inner}
    assert found.message == "S1: panel has an opening: design not supported in v1"


def test_slab_type_that_no_longer_fits(frame: Model) -> None:
    project = frame.project()
    misfit = project.model_copy(
        update={
            "elements": tuple(
                e.model_copy(update={"slab_type": "irregular"}) if isinstance(e, Slab) else e
                for e in project.elements
            )
        }
    )
    revalidated(misfit)  # the project model accepts it
    (found,) = issues(misfit, "SLAB_TYPE_MISFIT")
    assert found.message == "S1: the panel is rectangular; choose one-way or two-way"
    assert found.fix == "Set S1 to one-way or two-way."
    assert issues(project, "SLAB_TYPE_MISFIT") == []


def test_cantilever_slab_without_its_back_slab(frame: Model) -> None:
    slab = frame.cantilever_slab("B1", (3000, -1000), 1000)
    assert issues(frame.project(), "CANTILEVER_SLAB_NO_BACK_SLAB") == []
    frame.delete("S1")
    (found,) = issues(frame.project(), "CANTILEVER_SLAB_NO_BACK_SLAB")
    assert found.select_keys == (f"element:{slab}", "element:B1")
    assert found.message == f"{slab} is a cantilever slab with no back slab across B1"
    assert found.fix == f"Place a slab in the panel behind B1, or delete {slab}."


def test_panel_closed_on_a_cantilever_slab_side(frame: Model) -> None:
    slab = frame.cantilever_slab("B1", (3000, -1000), 1000)
    assert issues(frame.project(), "CANTILEVER_SLAB_OVERLAPS_PANEL") == []
    frame.beam((0, 0), (0, -3000))
    frame.beam((0, -3000), (6000, -3000))
    frame.beam((6000, -3000), (6000, 0))
    (found,) = issues(frame.project(), "CANTILEVER_SLAB_OVERLAPS_PANEL")
    assert found.message == (
        f"{slab} overlaps a panel on storey S1: place a slab inside the panel instead"
    )


def test_overlapping_cantilever_slabs(frame: Model) -> None:
    first = frame.cantilever_slab("B1", (3000, -1000), 1000)
    diagonal = frame.beam((6000, 0), (9000, -3000))
    project = frame.project()
    assert issues(project, "CANTILEVER_SLAB_OVERLAP") == []
    # a cantilever slab on the diagonal beam's right (down-left) side reaches under B1's:
    # only a later edit gets here (placement refuses it); the project model accepts it
    second = Slab(
        id="S9",
        storey_id="S1",
        boundary=(diagonal,),
        slab_type="one_way",
        thickness_mm=150,
        cantilever=SlabCantilever(projection_mm=1500, side="right"),
    )
    overlapping = revalidated(project.model_copy(update={"elements": (*project.elements, second)}))
    found = issues(overlapping, "CANTILEVER_SLAB_OVERLAP")
    assert {(i.severity, i.message) for i in found} == {
        ("error", f"{first} overlaps cantilever slab S9"),
        ("error", f"S9 overlaps cantilever slab {first}"),
    }


# --- beam along a wall, spans, height, soils --------------------------------------------


def test_beam_along_a_wall(frame: Model) -> None:
    frame.wall((0, 0), (0, -3000))  # meets B4's line end to end only
    assert issues(frame.project(), "BEAM_ALONG_WALL") == []
    wall = frame.wall((0, 0), (6000, 0))  # along B1
    (found,) = issues(frame.project(), "BEAM_ALONG_WALL")
    assert (found.severity, found.select_keys) == ("warning", ("element:B1", f"element:{wall}"))
    assert found.message == f"B1 runs along {wall}: load path ambiguous"


def _span_message(element: str, what: str, length: str, limit: str) -> str:
    return f"{element} {what} {length} m (over {limit} m)"


@pytest.mark.parametrize(("length", "warned"), [(10_000, False), (10_001, True)])
def test_beam_span_edge_10_000_vs_10_001_m(model: Model, length: float, warned: bool) -> None:
    model.column((0, 10000))
    model.column((length, 10000))
    beam = model.beam((0, 10000), (length, 10000))
    found = issues(model.project(), "LARGE_SPAN")
    assert [i.message for i in found] == (
        [_span_message(beam, "spans", "10.001", "10.000")] if warned else []
    )


def test_an_interior_column_shortens_the_span(model: Model) -> None:
    for x in (0, 7000, 14000):
        model.column((x, 10000))
    model.beam((0, 10000), (14000, 10000))  # one beam over two 7 m spans
    assert issues(model.project(), "LARGE_SPAN") == []


@pytest.mark.parametrize(
    ("lx", "ly", "kind", "limit", "warned"),
    [
        (7500, 9000, "two-way", "7.500", False),
        (7501, 9000, "two-way", "7.500", True),
        (6000, 13000, "one-way", "6.000", False),
        (6001, 13000, "one-way", "6.000", True),
    ],
)
def test_slab_short_span_edges(
    model: Model, lx: float, ly: float, kind: str, limit: str, warned: bool
) -> None:
    corners = [(0, 10000), (lx, 10000), (lx, 10000 + ly), (0, 10000 + ly)]
    for c in corners:
        model.column(c)
    model.loop(*corners)
    slab = model.slab((lx / 2, 10000 + ly / 2))
    found = [i for i in issues(model.project(), "LARGE_SPAN") if i.select_keys[0].endswith(slab)]
    expected = f"{slab} has a {kind} short span of {lx / 1000:.3f} m (over {limit} m)"
    assert [i.message for i in found] == ([expected] if warned else [])


@pytest.mark.parametrize(("length", "warned"), [(3000, False), (3001, True)])
def test_cantilever_beam_edge_3_vs_3_001_m(frame: Model, length: float, warned: bool) -> None:
    beam = frame.cantilever((6000, 4500), (7000, 5500), length)
    found = [i for i in issues(frame.project(), "LARGE_SPAN") if beam in i.message]
    assert [i.message for i in found] == (
        [_span_message(beam, "cantilevers", "3.001", "3.000")] if warned else []
    )


@pytest.mark.parametrize(("projection", "warned"), [(2000, False), (2001, True)])
def test_cantilever_slab_edge_2_vs_2_001_m(frame: Model, projection: float, warned: bool) -> None:
    slab = frame.cantilever_slab("B1", (3000, -1000), projection)
    found = issues(frame.project(), "LARGE_SPAN")
    assert [i.message for i in found] == (
        [_span_message(slab, "cantilevers", "2.001", "2.000")] if warned else []
    )


def test_tall_building_without_walls_edge_5_vs_6_storeys(frame: Model) -> None:
    for name in ("Second", "Third", "Fourth"):
        call(frame.client, "POST", "project/storeys", {"name": name, "height": 3000})
    assert issues(frame.project(), "TALL_NO_WALLS") == []  # 5 storeys
    call(frame.client, "POST", "project/storeys", {"name": "Fifth", "height": 3000})
    (found,) = issues(frame.project(), "TALL_NO_WALLS")
    assert (found.severity, found.select_keys, found.storey_id) == ("warning", (), None)
    assert found.message == "6 storeys and no shear walls or cores (over 5 storeys)"
    frame.wall((0, -2000), (3000, -2000))
    assert issues(frame.project(), "TALL_NO_WALLS") == []


def test_used_soil_without_a_founding_depth(model: Model) -> None:
    column = model.column((0, 0))
    unused = model.soil()
    used = model.soil()
    model.pads([column], used)
    (found,) = issues(model.project(), "SOIL_NO_FOUNDING_DEPTH")
    assert found.severity == "warning"
    assert found.select_keys == (f"soil:{used}", "element:F1")
    assert found.message == f"{used} is used by F1 but has no founding depth"
    assert found.fix == f"Enter the founding depth of {used} (Soils page)."
    assert unused not in found.message


@pytest.mark.parametrize(("water", "warned"), [(1200, True), (1500, False), (1800, False)])
def test_groundwater_above_the_founding_depth(model: Model, water: float, warned: bool) -> None:
    soil = model.soil(founding_depth=1500, groundwater_depth=water)
    found = issues(model.project(), "GROUNDWATER_ABOVE_FOUNDING")
    assert [i.message for i in found] == (
        [f"{soil}: groundwater at 1.200 m is above the founding depth 1.500 m"] if warned else []
    )
