"""Copy storey (spec 10 step 5, founder): shared nodes, every property copied, skips never
duplicate, cantilever slabs only with their back slab, foundations and loads never copied."""

from datetime import UTC, datetime
from typing import Any

import pytest

from engine.model import commands as cmd
from engine.model.copy_storey import (
    ALREADY_THERE,
    NO_BACK_SLAB,
    NO_PANEL,
    NOT_HELD,
    OVERLAPS,
    Copied,
    CopyReport,
    Skipped,
    copy_storey,
)
from engine.model.elements import (
    Beam,
    BeamFlange,
    Column,
    Element,
    Foundation,
    Slab,
    SlabCantilever,
    SoilProfile,
    Wall,
)
from engine.model.geometry import Node, Storey
from engine.model.loads import LineLoad, LoadCase, Loads
from engine.model.panels import detect_panels, slab_panel
from engine.model.project import ElementResult, Project, ProjectMeta, revalidated

NOW = datetime(2026, 11, 19, 9, 0, tzinfo=UTC)

NODES = (
    Node(id="N1", x_mm=0, y_mm=0),
    Node(id="N2", x_mm=6000, y_mm=0),
    Node(id="N3", x_mm=12000, y_mm=0),
    Node(id="N4", x_mm=0, y_mm=4500),
    Node(id="N5", x_mm=6000, y_mm=4500),
    Node(id="N6", x_mm=12000, y_mm=4500),
    Node(id="N7", x_mm=13500, y_mm=0),  # B8's free tip
    Node(id="N8", x_mm=0, y_mm=-3000),
    Node(id="N9", x_mm=6000, y_mm=-3000),
)


def _col(cid: str, node: str, **extra: Any) -> Column:
    return Column(id=cid, node=node, storey_from="GF", storey_to="GF", b_mm=300, h_mm=300, **extra)


def _beam(bid: str, a: str, b: str, **extra: Any) -> Beam:
    return Beam(id=bid, storey_id="GF", start_node=a, end_node=b, b_mm=230, h_mm=450, **extra)


GROUND: tuple[Element, ...] = (
    _col("C1", "N1", angle_deg=30),
    _col("C2", "N2"),
    _col("C3", "N3"),
    _col("C4", "N4"),
    _col("C5", "N5"),
    _col("C6", "N6"),
    Wall(
        id="W1",
        storey_from="GF",
        storey_to="GF",
        polyline=("N8", "N9"),
        thickness_mm=250,
        is_core=True,
    ),
    _beam("B1", "N1", "N2"),
    _beam("B2", "N2", "N3", flange=BeamFlange(bf_mm=900, hf_mm=150, flange_kind="L")),
    _beam("B3", "N4", "N5"),
    _beam("B4", "N5", "N6"),
    _beam("B5", "N1", "N4"),
    _beam("B6", "N2", "N5"),
    _beam("B7", "N3", "N6"),
    _beam("B8", "N3", "N7", end_condition="free"),
    Slab(id="S1", storey_id="GF", boundary=("B1", "B6", "B3", "B5"), thickness_mm=150),
    Slab(
        id="S2",
        storey_id="GF",
        boundary=("B2", "B7", "B4", "B6"),
        slab_type="one_way",
        thickness_mm=175,
    ),
    # Off B7 (N3 → N6 runs +y), on its right (+x), the back slab S2 across it.
    Slab(
        id="S3",
        storey_id="GF",
        boundary=("B7",),
        slab_type="one_way",
        thickness_mm=150,
        cantilever=SlabCantilever(projection_mm=1200, side="right"),
    ),
)
PER_STOREY = 18  # 6 columns, 1 wall, 8 beams, 2 slabs, 1 cantilever slab


def frame(*extra: Element, nodes: tuple[Node, ...] = (), **update: Any) -> Project:
    """Ground (GF) with the frame above; First (L1) and Second (L2) empty."""
    return Project(
        meta=ProjectMeta(created=NOW, modified=NOW, app_version="0.1.0"),
        storeys=(
            Storey(id="GF", name="Ground", level_mm=0, height_mm=3500),
            Storey(id="L1", name="First", level_mm=3500, height_mm=3000),
            Storey(id="L2", name="Second", level_mm=6500, height_mm=3000),
        ),
        nodes=NODES + nodes,
        elements=GROUND + extra,
        **update,
    )


def on(project: Project, storey: str) -> list[Element]:
    return [
        e
        for e in project.elements
        if getattr(e, "storey_id", None) == storey
        or (isinstance(e, Column | Wall) and storey in (e.storey_from, e.storey_to))
    ]


def by_source(report: CopyReport, storey: str) -> dict[str, str]:
    return {c.source_id: c.id for c in report.copied if c.storey_id == storey}


# --- a full copy ---------------------------------------------------------------------------


def test_copy_to_two_storeys_shares_nodes_and_maps_slab_boundaries() -> None:
    result = copy_storey(frame(), "GF", ["L2", "L1"])
    project = revalidated(result.project)  # passes every model check
    assert result.report.skipped == ()
    assert result.report.summary_text == f"{2 * PER_STOREY} copied"
    assert result.label == f"Copy Ground to First, Second ({2 * PER_STOREY} elements)"
    # targets in storey order, lowest first
    assert next(c.storey_id for c in result.report.copied) == "L1"
    for storey in ("L1", "L2"):
        new = by_source(result.report, storey)
        assert len(new) == PER_STOREY
        elements = {e.id: e for e in project.elements}
        for cid in ("C1", "C2", "C3", "C4", "C5", "C6"):
            copy = elements[new[cid]]
            assert isinstance(copy, Column)
            original = elements[cid]
            assert isinstance(original, Column)
            assert copy.node == original.node  # columns stack exactly
            assert (copy.storey_from, copy.storey_to) == (storey, storey)
        s1 = elements[new["S1"]]
        assert isinstance(s1, Slab)
        assert s1.boundary == tuple(new[b] for b in ("B1", "B6", "B3", "B5"))
        assert slab_panel(project, s1) is not None
        s3 = elements[new["S3"]]
        assert isinstance(s3, Slab)
        assert s3.boundary == (new["B7"],)
    assert project.nodes == NODES  # no new nodes


def test_sizes_and_properties_are_copied() -> None:
    result = copy_storey(frame(), "GF", ["L1"])
    elements = {e.id: e for e in result.project.elements}
    new = by_source(result.report, "L1")

    def same_but_place(source: str, *place: str) -> None:
        original, copy = elements[source], elements[new[source]]
        drop = {"id", *place}
        assert original.model_dump(exclude=drop) == copy.model_dump(exclude=drop)

    same_but_place("C1", "storey_from", "storey_to")  # 300 × 300, 30°
    same_but_place("W1", "storey_from", "storey_to")  # 250, core
    same_but_place("B2", "storey_id")  # flange L 900 × 150
    same_but_place("B8", "storey_id")  # free end, tip node shared
    same_but_place("S2", "storey_id", "boundary")  # one-way 175
    same_but_place("S3", "storey_id", "boundary")  # cantilever 1200 right


def test_foundations_loads_and_results_are_never_copied() -> None:
    soil = SoilProfile(id="SP1", name="Clay", bearing_capacity_kPa=150, unit_weight_kN_per_m3=18)
    project = frame(
        Foundation(id="F1", foundation_type="pad", supports=("C1",), soil_ref="SP1"),
        soils=(soil,),
        loads=Loads(
            cases=(LoadCase(id="DL", name="Dead", load_type="dead"),),
            applied=(LineLoad(id="L1", case_id="DL", target_id="B1", value_N_per_mm=5),),
        ),
        results=(ElementResult(element_id="B1", status="pass"),),
    )
    result = copy_storey(project, "GF", ["L1"])
    changed = revalidated(result.project)
    assert [e.id for e in changed.elements if isinstance(e, Foundation)] == ["F1"]
    assert changed.loads == project.loads
    assert changed.results == project.results
    assert len(result.report.copied) == PER_STOREY


# --- skips: never a duplicate --------------------------------------------------------------


def test_copying_again_skips_everything_and_changes_nothing() -> None:
    once = revalidated(copy_storey(frame(), "GF", ["L1"]).project)
    again = copy_storey(once, "GF", ["L1"])
    assert again.project.elements == once.elements
    assert again.report.copied == ()
    assert len(again.report.skipped) == PER_STOREY
    assert {s.reason for s in again.report.skipped} == {ALREADY_THERE}
    assert again.report.summary_text == f"0 copied, {PER_STOREY} skipped: already there"


def test_columns_and_walls_already_spanning_the_target_are_there() -> None:
    elements = list(GROUND)
    elements[0] = _col("C1", "N1", angle_deg=30).model_copy(update={"storey_to": "L1"})
    elements[6] = elements[6].model_copy(update={"storey_to": "L1"})
    project = Project.model_validate(
        {**frame().model_dump(), "elements": [e.model_dump() for e in elements]}
    )
    report = copy_storey(project, "GF", ["L1"]).report
    assert Skipped("C1", "L1", ALREADY_THERE, ALREADY_THERE) in report.skipped
    assert Skipped("W1", "L1", ALREADY_THERE, ALREADY_THERE) in report.skipped
    assert len(report.copied) == PER_STOREY - 2


def test_partial_overlap_is_reported_and_its_slab_finds_no_panel() -> None:
    # On First: B20 from N1 to (3000, 0), along B1's line.
    existing = Beam(id="B20", storey_id="L1", start_node="N1", end_node="N10", b_mm=230, h_mm=450)
    project = frame(existing, nodes=(Node(id="N10", x_mm=3000, y_mm=0),))
    result = copy_storey(project, "GF", ["L1"])
    revalidated(result.project)
    skipped = {s.source_id: s for s in result.report.skipped}
    assert skipped["B1"] == Skipped("B1", "L1", OVERLAPS, "overlaps B20")
    assert skipped["S1"] == Skipped("S1", "L1", NO_PANEL, NO_PANEL)
    assert set(skipped) == {"B1", "S1"}
    assert result.report.summary_text == (
        f"{PER_STOREY - 2} copied, 2 skipped: 1 overlaps, 1 no closed panel"
    )


def test_cantilever_slab_without_its_back_slab_is_skipped_with_the_reason() -> None:
    # On First: B21 from N5 to (9000, 4500), along B4: B4 and so S2 cannot come across.
    existing = Beam(id="B21", storey_id="L1", start_node="N5", end_node="N11", b_mm=230, h_mm=450)
    project = frame(existing, nodes=(Node(id="N11", x_mm=9000, y_mm=4500),))
    result = copy_storey(project, "GF", ["L1"])
    revalidated(result.project)
    new_b7 = by_source(result.report, "L1")["B7"]
    skipped = {s.source_id: s for s in result.report.skipped}
    assert skipped["S2"].reason == NO_PANEL
    assert skipped["S3"] == Skipped("S3", "L1", NO_BACK_SLAB, f"no back slab across {new_b7}")
    assert "S3" not in by_source(result.report, "L1")


def test_cantilever_slab_beam_not_copied() -> None:
    # B7 itself overlapped on First: the cantilever slab has no beam to hang off.
    existing = Beam(id="B22", storey_id="L1", start_node="N3", end_node="N12", b_mm=230, h_mm=450)
    project = frame(existing, nodes=(Node(id="N12", x_mm=12000, y_mm=2000),))
    skipped = {s.source_id: s for s in copy_storey(project, "GF", ["L1"]).report.skipped}
    assert skipped["S3"] == Skipped("S3", "L1", NO_BACK_SLAB, "its beam B7 was not copied")


def test_unheld_cantilever_beam_is_skipped() -> None:
    # Held on Ground only by its in-line back span B1 (no column at N2); on First an
    # existing beam along B1 stops B1 coming across, so the cantilever is not held there.
    ground = (
        Column(id="C1", node="N1", storey_from="GF", storey_to="GF", b_mm=300, h_mm=300),
        _beam("B1", "N1", "N2"),
        _beam("B2", "N2", "N3", end_condition="free"),
    )
    existing = Beam(id="B9", storey_id="L1", start_node="N1", end_node="N10", b_mm=230, h_mm=450)
    project = Project(
        meta=ProjectMeta(created=NOW, modified=NOW, app_version="0.1.0"),
        storeys=frame().storeys,
        nodes=(*NODES[:3], Node(id="N10", x_mm=3000, y_mm=0)),
        elements=(*ground, existing),
    )
    result = copy_storey(project, "GF", ["L1"])
    revalidated(result.project)
    skipped = {s.source_id: s.reason for s in result.report.skipped}
    assert skipped == {"B1": OVERLAPS, "B2": NOT_HELD}
    assert [c.source_id for c in result.report.copied] == ["C1"]


def test_copied_layout_follows_a_node_move_through_shared_nodes() -> None:
    result = copy_storey(frame(), "GF", ["L1"])
    project = revalidated(result.project)
    moved = tuple(
        n.model_copy(update={"x_mm": n.x_mm + 500}) if n.id in ("N3", "N6") else n
        for n in project.nodes
    )
    changed = revalidated(project.model_copy(update={"nodes": moved}))
    s2_copy = next(e for e in changed.elements if e.id == by_source(result.report, "L1")["S2"])
    assert isinstance(s2_copy, Slab)
    panel = slab_panel(changed, s2_copy)
    assert panel is not None
    assert max(p.x_mm for p in panel.polygon) == 12500  # the copy moved with N3, N6
    assert len(detect_panels(changed, "L1")) == 2
    columns = [e for e in changed.elements if isinstance(e, Column) and e.node == "N3"]
    assert [(c.storey_from, c.storey_to) for c in columns] == [("GF", "GF"), ("L1", "L1")]


# --- refusals ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("source", "targets", "error", "message"),
    [
        ("GF", [], cmd.CommandError, "choose at least one storey to copy to"),
        ("GF", ["GF"], cmd.CommandError, "a storey cannot be copied onto itself"),
        ("GF", ["L1", "L1"], cmd.CommandError, "each target storey may be listed once"),
        ("GF", ["L9"], cmd.UnknownIdError, "no storey L9"),
        ("X", ["L1"], cmd.UnknownIdError, "no storey X"),
    ],
)
def test_bad_requests_are_refused(
    source: str, targets: list[str], error: type[Exception], message: str
) -> None:
    with pytest.raises(error, match=message):
        copy_storey(frame(), source, targets)


def test_report_types() -> None:
    report = copy_storey(frame(), "GF", ["L1"]).report
    assert report.copied[0] == Copied(report.copied[0].id, "C1", "L1")
    assert len(on(revalidated(copy_storey(frame(), "GF", ["L1"]).project), "L1")) == PER_STOREY
