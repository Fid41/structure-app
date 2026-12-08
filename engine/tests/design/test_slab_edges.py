"""Edge conditions of rectangular slab panels (spec 19 step 2a, founder rules).

Layout (hand drawn): bays x 0 / 6000 / 12000, y 0 / 4500 / 9000, a beam on every bay side
(B1, B2 along y 0; B3, B4 along y 4500; B5, B6 along y 9000; B7, B8 along x 0; B9, B10
along x 6000; B11, B12 along x 12000). Short edges are the 4500 mm sides.
"""

import pytest
from pydantic import JsonValue, ValidationError

from engine.api.v1.grids_storeys import model_view
from engine.design.slab_edges import SlabEdge, panel_case, storey_slab_edges
from engine.model import commands as cmd
from engine.model.commands import CommandError, PlanPoint
from engine.model.elements import EdgeOverride, Slab
from engine.model.grid_geometry import Point
from engine.model.project import Project, revalidated
from model.test_panels import Segment, empty, ok, with_beams


def frame() -> Project:
    segments: list[Segment] = []
    for y in (0, 4500, 9000):
        segments += [(0, y, 6000, y), (6000, y, 12000, y)]
    for x in (0, 6000, 12000):
        segments += [(x, 0, x, 4500), (x, 4500, x, 9000)]
    return with_beams(empty(), *segments)


def with_slabs(project: Project, *points: tuple[float, float]) -> Project:
    for x, y in points:
        project = ok(cmd.add_slab(project, "S1", at=PlanPoint(x, y)))
    return project


def by_members(edges: tuple[SlabEdge, ...]) -> dict[str, SlabEdge]:
    return {m: e for e in edges for m in e.members}


def test_detected_conditions_and_panel_cases() -> None:
    # S1 bottom left, S2 bottom right, S3 top left; top right bay empty
    project = with_slabs(frame(), (3000, 2000), (9000, 2000), (3000, 7000))
    edges = storey_slab_edges(project, "S1")
    s1 = by_members(edges["S1"])
    assert {m: s1[m].condition for m in ("B1", "B9", "B3", "B7")} == {
        "B1": "discontinuous",
        "B9": "continuous",
        "B3": "continuous",
        "B7": "discontinuous",
    }
    assert s1["B9"].reason == "slab S2 across" and s1["B3"].reason == "slab S3 across"
    assert s1["B1"].reason == "no slab across"
    assert {m: s1[m].is_short for m in ("B1", "B9")} == {"B1": False, "B9": True}
    assert s1["B9"].length_mm == pytest.approx(4500.0)
    assert panel_case(edges["S1"]) == "two adjacent edges discontinuous"
    # S2: S1 on its left (short, continuous); bay above empty, bottom and right open
    assert panel_case(edges["S2"]) == "three edges discontinuous (one short edge continuous)"
    assert by_members(edges["S2"])["B4"].reason == "no slab across"


def test_partly_covered_side_is_designed_as_discontinuous() -> None:
    # bottom: one 12 m bay (a beam along y 4500 from 0 to 12000); top: two bays, one slab
    segments: list[Segment] = [
        (0, 0, 12000, 0),
        (12000, 0, 12000, 4500),
        (12000, 4500, 0, 4500),
        (0, 4500, 0, 0),
        (0, 4500, 0, 9000),
        (0, 9000, 12000, 9000),
        (12000, 9000, 12000, 4500),
        (6000, 4500, 6000, 9000),
    ]
    project = with_slabs(with_beams(empty(), *segments), (3000, 2000), (3000, 7000))
    top = by_members(storey_slab_edges(project, "S1")["S1"])["B3"]
    assert top.detected == "partly continuous"
    assert top.condition == "discontinuous"
    assert top.reason == "slab S2 covers 6000 of 12000 mm: designed as discontinuous"


def test_cantilever_slab_across_is_discontinuous() -> None:
    project = with_slabs(frame(), (3000, 2000))
    project = ok(cmd.add_cantilever_slab(project, "S1", "B1", 1200.0, PlanPoint(3000, -1000)))
    edges = storey_slab_edges(project, "S1")
    assert set(edges) == {"S1"}  # the cantilever slab has no edges of its own
    bottom = by_members(edges["S1"])["B1"]
    assert bottom.condition == "discontinuous"
    assert bottom.reason == "cantilever slab S2 across: designed as discontinuous"


def test_override_replaces_the_detected_condition() -> None:
    project = with_slabs(frame(), (3000, 2000), (9000, 2000), (3000, 7000))
    override: JsonValue = [{"member_id": "B1", "condition": "continuous"}]
    project = ok(cmd.set_property(project, ["S1"], "edge_overrides", override))
    edges = storey_slab_edges(project, "S1")["S1"]
    bottom = by_members(edges)["B1"]
    assert (bottom.detected, bottom.condition, bottom.overridden) == (
        "discontinuous",
        "continuous",
        True,
    )
    assert bottom.reason == "no slab across; set continuous by the engineer"
    assert panel_case(edges) == "one short edge discontinuous"


def test_overrides_must_name_boundary_members_once_and_not_on_cantilevers() -> None:
    project = with_slabs(frame(), (3000, 2000))
    bad_values: list[JsonValue] = [
        [{"member_id": "B2", "condition": "continuous"}],
        [
            {"member_id": "B1", "condition": "continuous"},
            {"member_id": "B1", "condition": "continuous"},
        ],
        [{"member_id": "B1", "condition": "fixed"}],
    ]
    for bad in bad_values:
        with pytest.raises(CommandError):
            cmd.set_property(project, ["S1"], "edge_overrides", bad)
    with pytest.raises(ValidationError, match="cantilever slab has no edge overrides"):
        Slab(
            id="S9",
            storey_id="S1",
            boundary=("B1",),
            slab_type="one_way",
            thickness_mm=150,
            cantilever={"projection_mm": 1000, "side": "left"},  # type: ignore[arg-type]
            edge_overrides=(EdgeOverride(member_id="B1", condition="continuous"),),
        )


def test_differing_overrides_on_one_side_are_refused() -> None:
    # the bottom side of the bay is two beams, B1 (0-3000) and B2 (3000-6000)
    segments: list[Segment] = [
        (0, 0, 3000, 0),
        (3000, 0, 6000, 0),
        (6000, 0, 6000, 4500),
        (6000, 4500, 0, 4500),
        (0, 4500, 0, 0),
    ]
    project = with_slabs(with_beams(empty(), *segments), (3000, 2000))
    assert by_members(storey_slab_edges(project, "S1")["S1"])["B1"].members == ("B1", "B2")
    mixed: JsonValue = [
        {"member_id": "B1", "condition": "continuous"},
        {"member_id": "B2", "condition": "discontinuous"},
    ]
    with pytest.raises(CommandError, match="differing edge overrides"):
        cmd.set_property(project, ["S1"], "edge_overrides", mixed)
    same: JsonValue = [
        {"member_id": "B1", "condition": "continuous"},
        {"member_id": "B2", "condition": "continuous"},
    ]
    edited = ok(cmd.set_property(project, ["S1"], "edge_overrides", same))
    assert by_members(storey_slab_edges(edited, "S1")["S1"])["B2"].condition == "continuous"


def test_override_undoes_with_the_project() -> None:
    project = with_slabs(frame(), (3000, 2000))
    override: JsonValue = [{"member_id": "B7", "condition": "continuous"}]
    edited = revalidated(cmd.set_property(project, ["S1"], "edge_overrides", override).project)
    slab = next(e for e in edited.elements if e.id == "S1")
    assert isinstance(slab, Slab)
    assert slab.edge_overrides == (EdgeOverride(member_id="B7", condition="continuous"),)


def _edge(short: bool, condition: str) -> SlabEdge:
    p = Point(0.0, 0.0)
    return SlabEdge(p, p, 1.0, short, (), "continuous", condition, False, "")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("short", "long_", "case"),
    [
        (0, 0, "interior panel"),
        (1, 0, "one short edge discontinuous"),
        (0, 1, "one long edge discontinuous"),
        (1, 1, "two adjacent edges discontinuous"),
        (2, 0, "two short edges discontinuous"),
        (0, 2, "two long edges discontinuous"),
        (2, 1, "three edges discontinuous (one long edge continuous)"),
        (1, 2, "three edges discontinuous (one short edge continuous)"),
        (2, 2, "four edges discontinuous"),
    ],
)
def test_the_nine_table_3_14_cases(short: int, long_: int, case: str) -> None:
    edges = [
        _edge(True, "discontinuous" if short > 0 else "continuous"),
        _edge(False, "discontinuous" if long_ > 0 else "continuous"),
        _edge(True, "discontinuous" if short > 1 else "continuous"),
        _edge(False, "discontinuous" if long_ > 1 else "continuous"),
    ]
    assert panel_case(edges) == case


def test_plan_view_carries_the_edges() -> None:
    project = with_slabs(frame(), (3000, 2000), (9000, 2000))
    project = ok(cmd.add_cantilever_slab(project, "S1", "B1", 1200.0, PlanPoint(3000, -1000)))
    slabs = {s.id: s for s in model_view(project).slabs}
    assert slabs["S3"].edges is None and slabs["S3"].panel_case_text is None
    s1 = slabs["S1"]
    assert s1.edges is not None and len(s1.edges) == 4
    right = next(e for e in s1.edges if e.members == ["B9"])
    assert (right.condition, right.detected, right.is_short, right.reason) == (
        "continuous",
        "continuous",
        True,
        "slab S2 across",
    )
    assert s1.panel_case_text == "Case 8 — three edges discontinuous (one short edge continuous)"
