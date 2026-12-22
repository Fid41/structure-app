"""Editing commands (spec 10 step 1b): pure project in → project out, checked by `Project`."""

from typing import Any

import pytest
from pydantic import JsonValue, ValidationError

from engine.model import commands as cmd
from engine.model.commands import PlanPoint
from engine.model.elements import Beam, BeamFlange, Column, Foundation, Slab, Wall
from engine.model.geometry import GridLineRef, Node
from engine.model.grid_geometry import world_point
from engine.model.project import Project, revalidated
from engine.model.settings import DefaultSizes, ProjectSettings
from model.sample import full_project


def ok(applied: cmd.Applied) -> Project:
    """Every command result passes the full model check."""
    return revalidated(applied.project)


def element(project: Project, element_id: str) -> Any:
    return next(e for e in project.elements if e.id == element_id)


def node(project: Project, node_id: str) -> Node:
    return next(n for n in project.nodes if n.id == node_id)


def ids(project: Project) -> list[str]:
    return [e.id for e in project.elements]


# --- ids, grid refs, nodes ---------------------------------------------------------------


def test_next_id_takes_the_first_free_number() -> None:
    assert cmd.next_id("C", []) == "C1"
    assert cmd.next_id("C", ["C1", "C3"]) == "C2"
    assert cmd.next_id("SP", ["SP1"]) == "SP2"


def test_grid_lines_through_an_intersection_and_a_line() -> None:
    grids = full_project().grids
    assert cmd.grid_lines_through(grids, 6000, 4500.25) == (
        GridLineRef(grid_id="G1", label="B"),
        GridLineRef(grid_id="G1", label="2"),
    )
    assert cmd.grid_lines_through(grids, 6000, 2000) == (GridLineRef(grid_id="G1", label="B"),)
    assert cmd.grid_lines_through(grids, 3000, 2000) == ()


def test_grid_lines_through_uses_the_merge_tolerance() -> None:
    grids = full_project().grids
    assert cmd.grid_lines_through(grids, 6001.0, 2000) == (GridLineRef(grid_id="G1", label="B"),)
    assert cmd.grid_lines_through(grids, 6001.5, 2000) == ()


def test_grid_lines_through_a_skewed_line() -> None:
    project = full_project()
    g2 = project.grids[1]  # 17.5°, line X1 at u = 0.1 mm
    p = world_point(g2, 0.1, 2500)
    assert cmd.grid_lines_through(project.grids, p.x_mm, p.y_mm) == (
        GridLineRef(grid_id="G2", label="X1"),
    )


def test_node_at_reuses_a_node_within_1_mm() -> None:
    project = full_project()
    same, node_id = cmd.node_at(project, PlanPoint(6000.6, 0.5))
    assert node_id == "N2"
    assert same is project


def test_node_at_makes_a_new_node_with_its_grid_lines() -> None:
    project, node_id = cmd.node_at(full_project(), PlanPoint(0, 2000))
    assert node_id == "N5"
    assert node(project, "N5").grid_lines == (GridLineRef(grid_id="G1", label="A"),)


def test_node_at_a_named_node() -> None:
    project = full_project()
    assert cmd.node_at(project, "N3") == (project, "N3")
    with pytest.raises(cmd.UnknownIdError, match="no node N9"):
        cmd.node_at(project, "N9")


def test_project_rejects_a_node_ref_to_a_missing_grid_line() -> None:
    project = full_project()
    bad = Node(id="N9", x_mm=50_000, y_mm=0, grid_lines=(GridLineRef(grid_id="G1", label="Z"),))
    with pytest.raises(ValidationError, match="N9: unknown grid line G1 Z"):
        revalidated(project.model_copy(update={"nodes": (*project.nodes, bad)}))


def test_missing_grid_refs_are_dropped_and_the_node_stays() -> None:
    project = full_project()
    g1 = project.grids[0]
    lines = tuple(line for line in g1.lines if line.label != "A")
    edited = project.model_copy(
        update={"grids": (g1.model_copy(update={"lines": lines}), project.grids[1])}
    )
    fixed = revalidated(cmd.without_missing_grid_refs(edited))
    n1 = node(fixed, "N1")
    assert (n1.x_mm, n1.y_mm) == (0, 0)
    assert n1.grid_lines == (GridLineRef(grid_id="G1", label="1"),)


# --- adding ------------------------------------------------------------------------------


def test_default_sizes_are_the_founder_practice_values() -> None:
    assert DefaultSizes() == DefaultSizes(
        column_b_mm=230,
        column_h_mm=230,
        beam_b_mm=230,
        beam_h_mm=450,
        slab_thickness_mm=150,
        wall_thickness_mm=200,
    )


def test_default_sizes_are_not_part_of_the_design_basis() -> None:
    other = ProjectSettings(default_sizes=DefaultSizes(column_b_mm=300))
    assert other.design_basis() == ProjectSettings().design_basis()


def test_add_column_uses_the_default_size_and_spans_one_storey() -> None:
    applied = cmd.add_column(full_project(), PlanPoint(0, 2000), "GF")
    project = ok(applied)
    assert applied.label == "Add column C3"
    assert applied.created == ("C3",)
    assert element(project, "C3") == Column(
        id="C3", node="N5", storey_from="GF", storey_to="GF", b_mm=230, h_mm=230
    )


def test_add_column_with_size_and_storey_range() -> None:
    project = ok(cmd.add_column(full_project(), "N3", "GF", "L1", 300, 450))
    assert element(project, "C3") == Column(
        id="C3", node="N3", storey_from="GF", storey_to="L1", b_mm=300, h_mm=450
    )
    assert len(project.nodes) == 4  # the named node was reused


def test_add_column_on_an_unknown_storey_is_refused() -> None:
    applied = cmd.add_column(full_project(), "N3", "XX")
    with pytest.raises(ValidationError, match="C3: unknown storey XX"):
        ok(applied)


def test_add_beam_defaults_and_chain_reuses_the_last_end() -> None:
    project = ok(cmd.add_beam(full_project(), "GF", PlanPoint(0, 2000), "N3"))
    assert element(project, "B3") == Beam(
        id="B3", storey_id="GF", start_node="N5", end_node="N3", b_mm=230, h_mm=450
    )
    chained = ok(cmd.add_beam(project, "GF", "N3", PlanPoint(6000, 0)))
    beam = element(chained, "B4")
    assert isinstance(beam, Beam)
    assert (beam.start_node, beam.end_node) == ("N3", "N2")


def test_add_beam_with_flange() -> None:
    flange = BeamFlange(bf_mm=900, hf_mm=150)
    project = ok(cmd.add_beam(full_project(), "GF", "N1", "N3", 250, 500, flange))
    beam = element(project, "B3")
    assert isinstance(beam, Beam) and beam.flange == flange


def test_add_beam_needs_two_different_points() -> None:
    with pytest.raises(cmd.CommandError, match="two different points"):
        cmd.add_beam(full_project(), "GF", PlanPoint(6000, 0), PlanPoint(6000.5, 0))


def test_add_slab_wall_and_foundation() -> None:
    # S1 is deleted first: B1, B2 and W1 close the only panel on L1 (unit 3.7 rule).
    without_s1 = ok(cmd.delete_elements(full_project(), ["S1"]))
    project = ok(cmd.add_slab(without_s1, "L1", ["B1", "B2", "W1"]))
    assert element(project, "S1") == Slab(
        id="S1", storey_id="L1", boundary=("B1", "B2", "W1"), slab_type="two_way", thickness_mm=150
    )
    project = ok(cmd.add_wall(project, "GF", None, [PlanPoint(0, -3000), "N1"], is_core=True))
    wall = element(project, "W2")
    assert wall == Wall(
        id="W2",
        storey_from="GF",
        storey_to="GF",
        polyline=("N5", "N1"),
        thickness_mm=200,
        is_core=True,
    )
    assert node(project, "N5").grid_lines == (GridLineRef(grid_id="G1", label="A"),)
    project = ok(cmd.add_foundation(project, "strip", ["W2"], "SOIL2"))
    assert element(project, "F4") == Foundation(
        id="F4", foundation_type="strip", supports=("W2",), soil_ref="SOIL2"
    )


def test_add_slab_on_a_column_is_refused() -> None:
    with pytest.raises(cmd.CommandError, match="no closed panel has the boundary C1 on storey L1"):
        cmd.add_slab(full_project(), "L1", ["C1"])


def test_add_wall_with_repeated_point_is_refused() -> None:
    with pytest.raises(cmd.CommandError, match="two consecutive points"):
        cmd.add_wall(full_project(), "GF", None, ["N1", PlanPoint(0.4, 0)])


def test_invalid_size_is_a_command_error() -> None:
    with pytest.raises(cmd.CommandError, match="b_mm"):
        cmd.add_column(full_project(), "N3", "GF", b_mm=-5)


# --- editing -----------------------------------------------------------------------------


def test_move_column_drops_the_unused_node() -> None:
    base = ok(cmd.add_column(full_project(), PlanPoint(0, 2000), "GF"))  # C3 at new N5
    applied = cmd.move_column(base, "C3", "N4")
    project = ok(applied)
    assert applied.label == "Move column C3"
    column = element(project, "C3")
    assert isinstance(column, Column) and column.node == "N4"
    assert "N5" not in {n.id for n in project.nodes}


def test_move_column_rejects_other_kinds() -> None:
    with pytest.raises(cmd.CommandError, match="B1 is not a column"):
        cmd.move_column(full_project(), "B1", "N3")
    with pytest.raises(cmd.UnknownIdError, match="no element C9"):
        cmd.move_column(full_project(), "C9", "N3")


def test_set_property_on_several_elements() -> None:
    applied = cmd.set_property(full_project(), ["C1", "C2"], "b_mm", 350)
    project = ok(applied)
    assert applied.label == "Edit 2 elements: b_mm"
    for column_id in ("C1", "C2"):
        column = element(project, column_id)
        assert isinstance(column, Column) and column.b_mm == 350
    other = element(project, "B1")
    assert isinstance(other, Beam) and other.b_mm == 300


def test_set_property_shared_field_across_kinds() -> None:
    project = ok(cmd.set_property(full_project(), ["C1", "B1"], "h_mm", 600))
    assert [element(project, i).h_mm for i in ("C1", "B1")] == [600, 600]


def test_set_property_single_label_and_flange() -> None:
    applied = cmd.set_property(full_project(), ["B1"], "flange", {"bf_mm": 1000, "hf_mm": 125})
    assert applied.label == "Edit B1: flange"
    beam = element(ok(applied), "B1")
    assert isinstance(beam, Beam) and beam.flange == BeamFlange(bf_mm=1000, hf_mm=125)


def test_set_property_refuses_a_field_not_editable_on_one_element() -> None:
    with pytest.raises(
        cmd.CommandError,
        match=(
            r"S1: b_mm cannot be edited here "
            r"\(allowed: cantilever, edge_overrides, slab_type, thickness_mm\)"
        ),
    ):
        cmd.set_property(full_project(), ["C1", "S1"], "b_mm", 300)
    with pytest.raises(cmd.CommandError, match="C1: id cannot be edited"):
        cmd.set_property(full_project(), ["C1"], "id", "C7")


def test_set_property_refuses_bad_values_and_lists() -> None:
    with pytest.raises(cmd.CommandError, match="C1: b_mm: Input should be greater than 0"):
        cmd.set_property(full_project(), ["C1"], "b_mm", 0)
    with pytest.raises(cmd.CommandError, match="listed once"):
        cmd.set_property(full_project(), ["C1", "C1"], "b_mm", 300)
    with pytest.raises(cmd.CommandError, match="at least one"):
        cmd.set_property(full_project(), [], "b_mm", 300)
    with pytest.raises(ValidationError, match="C1: unknown storey XX"):
        ok(cmd.set_property(full_project(), ["C1"], "storey_to", "XX"))


# --- deleting ----------------------------------------------------------------------------


def test_preview_delete_beam_lists_slabs_and_loads() -> None:
    preview = cmd.preview_delete(full_project(), ["B1"])
    # S1 (B1, B2, W1) and S2 (B1) are bounded by B1; L2 is on B1, L1 on S1.
    assert preview == cmd.DeletePreview(("B1",), ("S1", "S2"), ("L1", "L2"))


def test_preview_delete_wall_lists_slab_and_foundation() -> None:
    preview = cmd.preview_delete(full_project(), ["W1"])
    assert preview == cmd.DeletePreview(("W1",), ("S1", "F3"), ("L1",))


def test_delete_removes_dependents_and_everything_attached() -> None:
    applied = cmd.delete_elements(full_project(), ["B1"])
    project = ok(applied)
    assert applied.label == "Delete B1 (+2 dependents)"
    assert ids(project) == ["C1", "C2", "B2", "W1", "F1", "F2", "F3"]
    assert [a.id for a in project.loads.applied] == ["L3", "L4"]
    assert [r.element_id for r in project.results] == ["C1"]
    assert project.overrides == ()  # O1 on B1, O2 on S1
    # drawing edits are keyed by drawing (6.4b): a delete leaves them; the drawing drops them
    assert project.drawing_edits == full_project().drawing_edits
    assert [n.id for n in project.nodes] == ["N1", "N2", "N3", "N4"]  # all still used


def test_delete_column_with_its_foundation_and_unused_node() -> None:
    base = ok(cmd.add_column(full_project(), PlanPoint(0, 2000), "GF"))
    base = ok(cmd.add_foundation(base, "pad", ["C3"], "SOIL1"))
    applied = cmd.delete_elements(base, ["C3"])
    project = ok(applied)
    assert applied.label == "Delete C3 (+1 dependent)"
    assert "F4" not in ids(project)
    assert "N5" not in {n.id for n in project.nodes}


def test_delete_without_dependents_label() -> None:
    assert cmd.delete_elements(full_project(), ["F1"]).label == "Delete F1"


def test_delete_unknown_or_empty() -> None:
    with pytest.raises(cmd.UnknownIdError, match="no element X1"):
        cmd.preview_delete(full_project(), ["X1"])
    with pytest.raises(cmd.CommandError, match="at least one"):
        cmd.preview_delete(full_project(), [])


# --- soils -------------------------------------------------------------------------------


SOIL: dict[str, JsonValue] = {
    "name": "Laterite",
    "bearing_capacity_kPa": 175,
    "unit_weight_kN_per_m3": 20,
}


def test_add_edit_delete_soil() -> None:
    applied = cmd.add_soil(full_project(), {**SOIL, "founding_depth_mm": 1500})
    project = ok(applied)
    assert (applied.label, applied.created) == ("Add soil SP1", ("SP1",))
    soil = project.soils[-1]
    assert (soil.id, soil.founding_depth_mm) == ("SP1", 1500)
    project = ok(cmd.edit_soil(project, "SP1", {"name": "Firm laterite"}))
    assert project.soils[-1].name == "Firm laterite"
    assert project.soils[-1].founding_depth_mm == 1500  # unsent fields keep their values
    project = ok(cmd.edit_soil(project, "SP1", {"founding_depth_mm": None}))
    assert project.soils[-1].founding_depth_mm is None
    project = ok(cmd.delete_soil(project, "SP1"))
    assert [s.id for s in project.soils] == ["SOIL1", "SOIL2"]


def test_soil_in_use_cannot_be_deleted() -> None:
    with pytest.raises(cmd.CommandError, match="soil SOIL1 is used by F1, F2; change them first"):
        cmd.delete_soil(full_project(), "SOIL1")


def test_soil_errors() -> None:
    with pytest.raises(cmd.UnknownIdError, match="no soil SP9"):
        cmd.edit_soil(full_project(), "SP9", SOIL)
    with pytest.raises(cmd.CommandError, match="bearing_capacity_kPa"):
        cmd.add_soil(full_project(), {**SOIL, "bearing_capacity_kPa": -1})
