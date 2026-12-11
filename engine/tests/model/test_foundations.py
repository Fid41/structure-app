"""Foundations and soils (spec 10 step 4): support rules, one pad per column in one command,
nominal footprints against hand calcs, soil depths."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from engine.model import commands as cmd
from engine.model.elements import Column, Foundation, SoilProfile, Wall
from engine.model.foundation_geometry import (
    COMBINED_MARGIN_mm,
    PAD_MARGIN_mm,
    STRIP_MARGIN_mm,
    foundation_plans,
)
from engine.model.geometry import Node, Storey
from engine.model.grid_geometry import Point
from engine.model.project import Project, ProjectMeta, revalidated

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
SOIL = SoilProfile(id="SP1", name="Laterite", bearing_capacity_kPa=150, unit_weight_kN_per_m3=19)


def base(*elements: Column | Wall | Foundation, nodes: tuple[Node, ...] = ()) -> Project:
    """Two storeys GF (lowest), L1; nodes N1 (0, 0), N2 (5000, 0), N3 (6000, 0), N4 (6000,
    4000); columns C1 300 × 300 at N1 and C2 300 × 450 at N2 spanning GF-L1, C3 at N3 on L1
    only; and any extra elements."""
    nodes = nodes or (
        Node(id="N1", x_mm=0, y_mm=0),
        Node(id="N2", x_mm=5000, y_mm=0),
        Node(id="N3", x_mm=6000, y_mm=0),
        Node(id="N4", x_mm=6000, y_mm=4000),
    )
    columns = (
        Column(id="C1", node="N1", storey_from="GF", storey_to="L1", b_mm=300, h_mm=300),
        Column(id="C2", node="N2", storey_from="L1", storey_to="GF", b_mm=300, h_mm=450),
        Column(id="C3", node="N3", storey_from="L1", storey_to="L1", b_mm=300, h_mm=300),
    )
    return Project(
        meta=ProjectMeta(created=NOW, modified=NOW, app_version="0.1.0"),
        storeys=(
            Storey(id="GF", name="Ground", level_mm=0, height_mm=3500),
            Storey(id="L1", name="First", level_mm=3500, height_mm=3000),
        ),
        nodes=nodes,
        elements=(*columns, *elements),
        soils=(SOIL,),
    )


def pad(fid: str, *supports: str) -> Foundation:
    return Foundation(id=fid, foundation_type="pad", supports=supports, soil_ref="SP1")


WALL = Wall(id="W1", storey_from="GF", storey_to="L1", polyline=("N3", "N4"), thickness_mm=200)


# --- support rules -----------------------------------------------------------------------


def test_each_type_takes_its_supports() -> None:
    project = base(
        pad("F1", "C1"),
        Foundation(id="F2", foundation_type="strip", supports=("W1",), soil_ref="SP1"),
        WALL,
    )
    assert [e.id for e in project.elements][-2:] == ["F2", "W1"]
    combined = Foundation(
        id="F1", foundation_type="combined", supports=("C1", "C2"), soil_ref="SP1"
    )
    assert base(combined).elements[-1] == combined


@pytest.mark.parametrize(
    ("foundation", "message"),
    [
        (pad("F1", "C1", "C2"), r"F1: a pad sits under one column \(got 2: C1, C2\)"),
        (pad("F1", "W1"), "F1: a pad sits under one column, not W1"),
        (
            Foundation(id="F1", foundation_type="combined", supports=("C1",), soil_ref="SP1"),
            r"F1: a combined footing sits under two columns \(got 1: C1\)",
        ),
        (
            Foundation(id="F1", foundation_type="combined", supports=("C1", "W1"), soil_ref="SP1"),
            "F1: a combined footing sits under two columns, not W1",
        ),
        (
            Foundation(id="F1", foundation_type="strip", supports=("W1", "C1"), soil_ref="SP1"),
            "F1: a strip footing sits under walls, not C1",
        ),
        (
            Foundation(id="F1", foundation_type="combined", supports=("C1", "C1"), soil_ref="SP1"),
            "F1: C1 listed more than once",
        ),
    ],
)
def test_wrong_supports_are_refused(foundation: Foundation, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        base(foundation, WALL)


def test_a_support_must_reach_the_lowest_storey() -> None:
    with pytest.raises(
        ValidationError,
        match=r"F1: C3 does not reach the lowest storey \(GF\); foundations go under supports"
        " at the lowest storey",
    ):
        base(pad("F1", "C3"))


def test_a_support_sits_on_one_foundation_only() -> None:
    combined = Foundation(
        id="F2", foundation_type="combined", supports=("C2", "C1"), soil_ref="SP1"
    )
    with pytest.raises(
        ValidationError, match=r"F2: C1 already sits on F1 \(one foundation per column or wall\)"
    ):
        base(pad("F1", "C1"), combined)


# --- commands ----------------------------------------------------------------------------


def test_pad_under_several_columns_is_one_pad_each_in_one_command() -> None:
    applied = cmd.add_foundation(base(), "pad", ["C1", "C2"], "SP1")
    project = revalidated(applied.project)
    assert (applied.label, applied.created) == ("Add 2 pads (F1, F2)", ("F1", "F2"))
    assert project.elements[-2:] == (pad("F1", "C1"), pad("F2", "C2"))


def test_one_pad_keeps_the_single_label() -> None:
    applied = cmd.add_foundation(base(), "pad", ["C1"], "SP1")
    assert (applied.label, applied.created) == ("Add foundation F1", ("F1",))


def test_combined_and_strip_are_one_foundation() -> None:
    applied = cmd.add_foundation(base(), "combined", ["C1", "C2"], "SP1")
    assert applied.created == ("F1",)
    assert revalidated(applied.project).elements[-1].supports == ("C1", "C2")  # type: ignore[union-attr]


def test_pads_with_a_column_off_the_lowest_storey_are_refused() -> None:
    applied = cmd.add_foundation(base(), "pad", ["C1", "C3"], "SP1")
    with pytest.raises(ValidationError, match="F2: C3 does not reach the lowest storey"):
        revalidated(applied.project)


def test_type_change_must_fit_the_supports() -> None:
    applied = cmd.set_property(base(pad("F1", "C1")), ["F1"], "foundation_type", "combined")
    with pytest.raises(
        ValidationError, match=r"F1: a combined footing sits under two columns \(got 1: C1\)"
    ):
        revalidated(applied.project)


def test_column_lifted_off_the_lowest_storey_is_refused_while_on_a_pad() -> None:
    applied = cmd.set_property(base(pad("F1", "C1")), ["C1"], "storey_from", "L1")
    with pytest.raises(ValidationError, match="F1: C1 does not reach the lowest storey"):
        revalidated(applied.project)


def test_soil_multi_select_edit() -> None:
    other = SoilProfile(id="SP2", name="Sand", bearing_capacity_kPa=200, unit_weight_kN_per_m3=18)
    project = base(pad("F1", "C1"), pad("F2", "C2")).model_copy(update={"soils": (SOIL, other)})
    applied = cmd.set_property(project, ["F1", "F2"], "soil_ref", "SP2")
    changed = revalidated(applied.project)
    assert applied.label == "Edit 2 elements: soil_ref"
    assert [e.soil_ref for e in changed.elements if isinstance(e, Foundation)] == ["SP2", "SP2"]


# --- soils -------------------------------------------------------------------------------


def test_soil_depths_are_whole_mm_and_groundwater_may_be_zero() -> None:
    soil = SoilProfile.model_validate(
        {**SOIL.model_dump(), "founding_depth_mm": 1200, "groundwater_depth_mm": 0}
    )
    assert (soil.founding_depth_mm, soil.groundwater_depth_mm) == (1200, 0)
    with pytest.raises(ValidationError, match=r"1200\.5 mm: use whole millimetres"):
        SoilProfile.model_validate({**SOIL.model_dump(), "founding_depth_mm": 1200.5})
    with pytest.raises(ValidationError, match="greater than 0"):
        SoilProfile.model_validate({**SOIL.model_dump(), "founding_depth_mm": 0})
    with pytest.raises(ValidationError, match="greater than or equal to 0"):
        SoilProfile.model_validate({**SOIL.model_dump(), "groundwater_depth_mm": -100})


def test_soil_without_groundwater_opens() -> None:
    old = {"id": "SP1", "name": "Clay", "bearing_capacity_kPa": 100, "unit_weight_kN_per_m3": 18}
    assert SoilProfile.model_validate(old).groundwater_depth_mm is None


# --- footprints (hand calcs) ---------------------------------------------------------------


def _xy(points: tuple[Point, ...]) -> list[tuple[float, float]]:
    return [(round(p.x_mm, 3), round(p.y_mm, 3)) for p in points]


def test_margins_are_the_founder_values() -> None:
    assert (PAD_MARGIN_mm, STRIP_MARGIN_mm, COMBINED_MARGIN_mm) == (500, 200, 500)


def test_pad_footprint_grows_the_column_by_500() -> None:
    (plan,) = foundation_plans(base(pad("F1", "C1")))
    assert plan.storey_id == "GF"
    assert _xy(plan.outlines[0]) == [(-650, -650), (650, -650), (650, 650), (-650, 650)]
    # label inside, between the column face (y -150) and the edge (y -650)
    assert _xy((plan.label_point,)) == [(0, -400)]
    assert plan.text_angle_deg == 0


def test_pad_footprint_turns_with_a_30_degree_column() -> None:
    nodes = (
        Node(id="N1", x_mm=1000, y_mm=2000),
        Node(id="N2", x_mm=5000, y_mm=0),
        Node(id="N3", x_mm=6000, y_mm=0),
        Node(id="N4", x_mm=6000, y_mm=4000),
    )
    project = base(nodes=nodes)
    turned = Column(
        id="C1", node="N1", storey_from="GF", storey_to="L1", b_mm=230, h_mm=450, angle_deg=30
    )
    elements = (turned, *project.elements[1:], pad("F1", "C1"))
    (plan,) = foundation_plans(revalidated(project.model_copy(update={"elements": elements})))
    # grown 1230 × 1450; corner (-615, -725) turned 30°:
    # x = 1000 - 615 cos30 + 725 sin30 = 829.894, y = 2000 - 615 sin30 - 725 cos30 = 1064.632
    assert _xy(plan.outlines[0])[0] == (829.894, 1064.632)
    # label 225 + 250 = 475 down the column's y axis: (1000 + 475 sin30, 2000 - 475 cos30)
    assert _xy((plan.label_point,)) == [(1237.5, 1588.638)]
    assert plan.text_angle_deg == pytest.approx(30)


def test_combined_footprint_takes_in_both_columns() -> None:
    combined = Foundation(
        id="F1", foundation_type="combined", supports=("C1", "C2"), soil_ref="SP1"
    )
    (plan,) = foundation_plans(base(combined))
    # u: -150 .. 5150 (C2 b 300 about x 5000) ± 500; v: -225 .. 225 (C2 h 450) ± 500
    assert _xy(plan.outlines[0]) == [(-650, -725), (5650, -725), (5650, 725), (-650, 725)]
    assert _xy((plan.label_point,)) == [(2500, -475)]


def test_combined_footprint_along_a_sloping_line() -> None:
    nodes = (
        Node(id="N1", x_mm=0, y_mm=0),
        Node(id="N2", x_mm=3000, y_mm=4000),
        Node(id="N3", x_mm=6000, y_mm=0),
        Node(id="N4", x_mm=6000, y_mm=4000),
    )
    project = base(nodes=nodes)
    c2 = Column(id="C2", node="N2", storey_from="GF", storey_to="L1", b_mm=300, h_mm=300)
    combined = Foundation(
        id="F1", foundation_type="combined", supports=("C1", "C2"), soil_ref="SP1"
    )
    elements = (project.elements[0], c2, project.elements[2], combined)
    (plan,) = foundation_plans(revalidated(project.model_copy(update={"elements": elements})))
    # u = (0.6, 0.8): corners project to u -210 .. 5210, v -210 .. 210; grown by 500:
    # world(u, v) = (0.6u - 0.8v, 0.8u + 0.6v)
    assert _xy(plan.outlines[0]) == [(142, -994), (3994, 4142), (2858, 4994), (-994, -142)]
    assert _xy((plan.label_point,)) == [(1868, 1724)]  # world(2500, -460)
    assert plan.text_angle_deg == pytest.approx(53.130102354)


def test_strip_footprint_one_band_per_wall_segment() -> None:
    wall = Wall(
        id="W1", storey_from="GF", storey_to="L1", polyline=("N2", "N3", "N4"), thickness_mm=200
    )
    nodes = (
        Node(id="N1", x_mm=-3000, y_mm=0),
        Node(id="N2", x_mm=0, y_mm=0),
        Node(id="N3", x_mm=6000, y_mm=0),
        Node(id="N4", x_mm=6000, y_mm=4000),
    )
    strip = Foundation(id="F1", foundation_type="strip", supports=("W1",), soil_ref="SP1")
    project = base(wall, strip, nodes=nodes)
    (plan,) = foundation_plans(project)
    # thickness 200 + 2 × 200 = 600 wide, 200 past each end
    assert [_xy(o) for o in plan.outlines] == [
        [(-200, -300), (6200, -300), (6200, 300), (-200, 300)],
        [(6300, -200), (6300, 4200), (5700, 4200), (5700, -200)],
    ]
    # beside the longest segment, on its right: 100 + 100 below the middle
    assert _xy((plan.label_point,)) == [(3000, -200)]
    assert plan.text_angle_deg == 0


def test_no_storeys_no_footprints() -> None:
    project = Project(meta=ProjectMeta(created=NOW, modified=NOW, app_version="0.1.0"))
    assert foundation_plans(project) == ()


# --- engineer's size and bars (spec 22 step 1a) ------------------------------------------


def test_foundation_size_and_bars_are_set_and_read_from_labels() -> None:
    project = base(pad("F1", "C1"))
    sized = cmd.set_property(project, ["F1"], "size", {"length_mm": 2000, "thickness_mm": 450})
    f1 = next(e for e in sized.project.elements if e.id == "F1")
    assert isinstance(f1, Foundation) and f1.size is not None
    assert (f1.size.length_mm, f1.size.width_mm, f1.size.thickness_mm) == (2000, None, 450)
    barred = cmd.set_property(project, ["F1"], "bars", {"x": "Y16 @ 200", "y": None})
    f1 = next(e for e in barred.project.elements if e.id == "F1")
    assert isinstance(f1, Foundation) and f1.bars is not None and f1.bars.x is not None
    assert (f1.bars.x.diameter_mm, f1.bars.x.spacing_mm, f1.bars.y) == (16, 200, None)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("bars", {"x": "16 @ 200"}, "give e.g. Y16 @ 200"),
        ("bars", {"x": "Y14 @ 200"}, "F1"),
        ("size", {"length_mm": 2000.5}, "whole millimetres"),
    ],
)
def test_bad_foundation_size_and_bars_are_refused(
    field: str, value: dict[str, object], message: str
) -> None:
    with pytest.raises(cmd.CommandError, match=message):
        cmd.set_property(base(pad("F1", "C1")), ["F1"], field, value)  # type: ignore[arg-type]


def test_soil_allowable_basis_defaults_to_gross() -> None:
    assert SOIL.allowable_basis == "gross"
    net = SOIL.model_copy(update={"allowable_basis": "net"})
    assert SoilProfile.model_validate(net.model_dump()).allowable_basis == "net"
    with pytest.raises(ValidationError):
        SoilProfile.model_validate({**SOIL.model_dump(), "allowable_basis": "total"})
