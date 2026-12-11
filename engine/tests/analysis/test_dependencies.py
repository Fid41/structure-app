"""Dependency graph, input hashes and out-of-date marking (spec 17 step 1).

The 4-storey building (`fixtures/building_4storey.py`, storeys L1-L4) plus a soil and a
pad under each of its 9 columns. Every element starts designed ("pass") with its current
input hash; each test makes one edit and checks exactly which results become out of date.

Expected sets from the rules (founder): load edges slab → its beam lines → their columns →
pads; design geometry edges column/wall → the lines it supports and beam/wall → the slabs it
bounds. A continuous line is stale as a whole. Bays: BL (0-6000, 0-4500), BR (6000-12000,
0-4500), TL, TR above them.
"""

import time
from collections.abc import Iterable
from pathlib import Path

import pytest
from pydantic import JsonValue

from engine.analysis.dependencies import dependency_graph, input_hashes, refresh_status
from engine.analysis.slab_distribution import distribute_slabs
from engine.codes.registry import get_code
from engine.io.project_store import create_project, save_project
from engine.io.session import ProjectSession
from engine.loads import commands as load_cmd
from engine.model import commands as cmd
from engine.model.commands import PlanPoint
from engine.model.elements import Beam, Column, Foundation, Slab
from engine.model.project import ElementResult, Project, mark_results_out_of_date, revalidated
from fixtures.building_4storey import STOREYS, build
from loads.test_self_weight import beam, empty, ok
from model.sample import CREATED
from project_files.test_session import Clock

XS, YS = (0, 6000, 12000), (0, 4500, 9000)


def with_pads(project: Project) -> Project:
    soil: dict[str, JsonValue] = {
        "name": "Laterite",
        "bearing_capacity_kPa": 150,
        "unit_weight_kN_per_m3": 19,
    }
    project = ok(cmd.add_soil(project, soil))
    columns = [e.id for e in project.elements if isinstance(e, Column)]
    return ok(cmd.add_foundation(project, "pad", columns, "SP1"))


def designed(project: Project) -> Project:
    hashes = input_hashes(project)
    results = tuple(
        ElementResult(element_id=e, status="pass", run_status="pass", input_hash=h)
        for e, h in hashes.items()
    )
    return project.model_copy(update={"results": results})


@pytest.fixture(scope="module")
def start() -> Project:
    return designed(with_pads(build()))


def stale_after(project: Project) -> set[str]:
    refreshed, marked = refresh_status(project)
    out = {r.element_id for r in refreshed.results if r.status == "out_of_date"}
    assert out == set(marked)
    return out


def node(project: Project, x: float, y: float) -> str:
    return next(n.id for n in project.nodes if (n.x_mm, n.y_mm) == (x, y))


def column(project: Project, x: float, y: float) -> str:
    at = node(project, x, y)
    return next(e.id for e in project.elements if isinstance(e, Column) and e.node == at)


def pad(project: Project, column_id: str) -> str:
    return next(
        e.id for e in project.elements if isinstance(e, Foundation) and column_id in e.supports
    )


def beams_on(project: Project, storey: str, line: str) -> set[str]:
    """Both beams of a 2-span line, e.g. "y=0" (along x) or "x=6000" (along y)."""
    axis, value = line.split("=")
    xy = {n.id: (n.x_mm, n.y_mm) for n in project.nodes}
    i = 1 if axis == "y" else 0
    return {
        e.id
        for e in project.elements
        if isinstance(e, Beam)
        and e.storey_id == storey
        and xy[e.start_node][i] == float(value) == xy[e.end_node][i]
    }


def slab(project: Project, storey: str, x: float, y: float) -> str:
    """The slab of the bay whose centre is (x, y)."""
    bays = {(3000, 2250): "BL", (9000, 2250): "BR", (3000, 6750): "TL", (9000, 6750): "TR"}
    assert (x, y) in bays
    xy = {n.id: (n.x_mm, n.y_mm) for n in project.nodes}
    beams = {e.id: e for e in project.elements if isinstance(e, Beam)}
    for e in project.elements:
        if isinstance(e, Slab) and e.storey_id == storey:
            pts = [xy[n] for b in e.boundary for n in (beams[b].start_node, beams[b].end_node)]
            cx = sum(p[0] for p in pts) / len(pts)
            cy = sum(p[1] for p in pts) / len(pts)
            if (cx, cy) == (x, y):
                return e.id
    raise AssertionError("slab not found")


def columns_and_pads(project: Project, points: Iterable[tuple[float, float]]) -> set[str]:
    ids = {column(project, x, y) for x, y in points}
    return ids | {pad(project, c) for c in ids}


def lines(project: Project, storey: str, *names: str) -> set[str]:
    return set().union(*(beams_on(project, storey, n) for n in names))


ALL_BUT_TOP_RIGHT = [(x, y) for x in XS for y in YS if (x, y) != (12000, 9000)]


def test_nothing_is_stale_before_an_edit(start: Project) -> None:
    assert stale_after(start) == set()


def test_one_slab_load_marks_its_lines_their_columns_and_pads(start: Project) -> None:
    bl = slab(start, "L2", 3000, 2250)
    load = next(a for a in start.loads.applied if a.target_id == bl and a.case_id == "imposed")
    edited = ok(load_cmd.edit_loads(start, [load.id], value=3.0e-3))
    expected = {bl} | lines(start, "L2", "y=0", "y=4500", "x=0", "x=6000")
    expected |= columns_and_pads(start, ALL_BUT_TOP_RIGHT)
    # spec 19 step 3: the slabs sharing a beam with BL read its loads (edge conditions,
    # shared top steel); their own status only, nothing below them
    expected |= {slab(start, "L2", 9000, 2250), slab(start, "L2", 3000, 6750)}
    assert len(lines(start, "L2", "y=0", "y=4500", "x=0", "x=6000")) == 8
    assert stale_after(edited) == expected  # 3 slabs, 8 beams, 8 columns, 8 pads


def test_edge_beam_size_marks_its_line_columns_pads_and_the_slab_it_bounds(
    start: Project,
) -> None:
    # L2 beam (0,0)-(6000,0) bounds BL only: its line and BL; BL then passes on to its lines
    (b,) = beams_on(start, "L2", "y=0") & {
        e.id
        for e in start.elements
        if isinstance(e, Beam) and node(start, 0, 0) in (e.start_node, e.end_node)
    }
    edited = ok(cmd.set_property(start, [b], "h_mm", 500))
    expected = {slab(start, "L2", 3000, 2250)}
    expected |= lines(start, "L2", "y=0", "y=4500", "x=0", "x=6000")
    expected |= columns_and_pads(start, ALL_BUT_TOP_RIGHT)
    expected |= {slab(start, "L2", 9000, 2250), slab(start, "L2", 3000, 6750)}  # BL's neighbours
    assert stale_after(edited) == expected


def test_internal_beam_size_marks_both_slabs_it_bounds(start: Project) -> None:
    # L2 beam (6000,0)-(6000,4500) bounds BL and BR: their 5 lines, all 9 columns and pads
    (b,) = beams_on(start, "L2", "x=6000") & {
        e.id
        for e in start.elements
        if isinstance(e, Beam) and node(start, 6000, 0) in (e.start_node, e.end_node)
    }
    edited = ok(cmd.set_property(start, [b], "b_mm", 250))
    expected = {slab(start, "L2", x, y) for x in (3000, 9000) for y in (2250, 6750)}  # + TL, TR
    expected |= lines(start, "L2", "y=0", "y=4500", "x=0", "x=6000", "x=12000")
    expected |= columns_and_pads(start, [(x, y) for x in XS for y in YS])
    assert stale_after(edited) == expected


def test_column_size_marks_its_pad_and_the_lines_it_supports(start: Project) -> None:
    c = column(start, 6000, 4500)
    edited = ok(cmd.set_property(start, [c], "b_mm", 350))
    expected = set().union(*(lines(start, s, "y=4500", "x=6000") for s in STOREYS))
    points = [(6000, 4500), (0, 4500), (12000, 4500), (6000, 0), (6000, 9000)]
    expected |= columns_and_pads(start, points)  # the lines' supports, below them
    assert stale_after(edited) == expected
    assert not any(isinstance(e, Slab) and e.id in expected for e in start.elements)


def test_storey_height_marks_the_columns_through_it_and_their_pads(start: Project) -> None:
    storeys = tuple(
        s.model_copy(update={"height_mm": 3200}) if s.id == "L2" else s for s in start.storeys
    )
    stacked, level = [], 0.0
    for s in storeys:
        stacked.append(s.model_copy(update={"level_mm": level}))
        level += s.height_mm
    edited = revalidated(start.model_copy(update={"storeys": tuple(stacked)}))
    assert stale_after(edited) == columns_and_pads(start, [(x, y) for x in XS for y in YS])


def test_moving_a_node_marks_what_uses_it(start: Project) -> None:
    at = node(start, 12000, 9000)
    nodes = tuple(n.model_copy(update={"y_mm": 9100}) if n.id == at else n for n in start.nodes)
    stale = stale_after(start.model_copy(update={"nodes": nodes}))
    corner = column(start, 12000, 9000)
    assert {corner, pad(start, corner)} <= stale
    for s in STOREYS:
        assert lines(start, s, "y=9000", "x=12000") <= stale
        assert slab(start, s, 9000, 6750) in stale  # bounded by beams through the node
        assert slab(start, s, 3000, 2250) not in stale
    far = column(start, 0, 0)
    assert {far, pad(start, far)}.isdisjoint(stale)


def test_view_and_name_changes_mark_nothing(start: Project) -> None:
    settings = start.settings.model_copy(update={"name": "Renamed", "skip_io_labels": False})
    view = start.view.model_copy(update={"tree_expanded": ()})
    assert stale_after(start.model_copy(update={"settings": settings, "view": view})) == set()


def test_design_code_change_marks_everything(start: Project) -> None:
    settings = start.settings.model_copy(update={"code": "EC2"})
    changed = start.model_copy(update={"settings": settings})
    assert stale_after(changed) == {r.element_id for r in start.results}
    marked, count = mark_results_out_of_date(start)
    assert count == len(start.results)
    assert {r.run_status for r in marked.results} == {"pass"}


def test_inputs_back_to_their_design_values_restore_the_status(start: Project) -> None:
    c = column(start, 0, 0)
    failing = start.model_copy(
        update={
            "results": tuple(
                r.model_copy(update={"status": "fail", "run_status": "fail"})
                if r.element_id == c
                else r
                for r in start.results
            )
        }
    )
    edited, marked = refresh_status(ok(cmd.set_property(failing, [c], "b_mm", 400)))
    assert c in marked
    back = edited.model_copy(update={"elements": failing.elements, "nodes": failing.nodes})
    restored, again = refresh_status(back)
    assert again == ()
    status = {r.element_id: r.status for r in restored.results}
    assert status[c] == "fail"  # undo gives back the design's status
    assert set(status.values()) == {"pass", "fail"}


def test_hashes_do_not_depend_on_element_order(start: Project) -> None:
    shuffled = start.model_copy(update={"elements": tuple(reversed(start.elements))})
    assert input_hashes(shuffled) == input_hashes(start)


def test_graph_order_puts_loads_before_what_carries_them(start: Project) -> None:
    graph = dependency_graph(start)
    order = {n: i for i, n in enumerate(graph.order())}
    for n, up in graph.upstream.items():
        assert all(order[u] < order[n] for u in up)
    c = column(start, 6000, 4500)
    assert order[c] < order[pad(start, c)]


# --- small frames --------------------------------------------------------------------------


def design_small(project: Project) -> Project:
    return designed(project)


def test_transfer_column_load_marks_the_line_it_lands_on() -> None:
    # 12 m primary B1 on S1 between C1 and C2; C3 on S2 only at mid-span with 100 kN (L1)
    project = ok(cmd.add_column(empty(), PlanPoint(0, 0), "S1"))
    project = ok(cmd.add_column(project, PlanPoint(12000, 0), "S1"))
    project = beam(project, 0, 0, 12000, 0)
    project = ok(cmd.add_column(project, PlanPoint(6000, 0), "S2"))
    project = design_small(ok(load_cmd.add_point_load(project, "C3", "dead", 1e5, storey_id="S2")))
    edited = ok(load_cmd.edit_loads(project, ["L1"], value=1.2e5))
    assert stale_after(edited) == {"C3", "B1", "C1", "C2"}


def test_secondary_beam_marks_the_primary_it_rests_on() -> None:
    project = ok(cmd.add_column(empty(), PlanPoint(0, 0), "S1"))
    project = ok(cmd.add_column(project, PlanPoint(12000, 0), "S1"))
    project = ok(cmd.add_column(project, PlanPoint(6000, 4500), "S1"))
    project = beam(beam(project, 0, 0, 12000, 0), 6000, 0, 6000, 4500)
    project = design_small(project)
    edited = ok(cmd.set_property(project, ["B2"], "h_mm", 500))
    assert stale_after(edited) == {"B2", "B1", "C1", "C2", "C3"}
    # and the primary's size reaches the secondary through its support geometry
    assert stale_after(ok(cmd.set_property(project, ["B1"], "b_mm", 300))) == {
        "B1",
        "B2",
        "C1",
        "C2",
        "C3",
    }


def test_an_unresolvable_storey_still_hashes_conservatively() -> None:
    # B1 has a free end with no support: beam lines cannot be formed on S1
    project = design_small(beam(ok(cmd.add_column(empty(), PlanPoint(0, 0), "S1")), 0, 0, 6000, 0))
    assert set(input_hashes(project)) == {"C1", "B1"}
    assert stale_after(ok(cmd.set_property(project, ["B1"], "h_mm", 500))) == {"B1", "C1"}


def test_no_designed_results_skips_the_work() -> None:
    project = build()
    assert refresh_status(project) == (project, ())


@pytest.mark.timing
def test_a_15_storey_model_hashes_quickly(building_15storey: Project) -> None:
    best = min(_timed(building_15storey) for _ in range(3))
    print(f"input hashes, 15 storeys: {best:.3f} s")
    assert best < 1.0


def _timed(project: Project) -> float:
    started = time.perf_counter()
    input_hashes(project)
    return time.perf_counter() - started


def test_session_marks_on_edit_and_undo_redo_restore(start: Project, tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    create_project(path, start.settings, CREATED)
    save_project(path, start, CREATED)
    session = ProjectSession(clock=Clock(), autosave_delay_s=3600, autosave_max_wait_s=3600)
    session.open(path)
    c = column(start, 0, 0)

    def status() -> str:
        project = session.current().project
        return next(r.status for r in project.results if r.element_id == c)

    session.apply("Edit column", ok(cmd.set_property(session.current().project, [c], "b_mm", 400)))
    assert status() == "out_of_date"
    session.undo()
    assert status() == "pass"  # inputs back to the design's: status restored
    session.redo()
    assert status() == "out_of_date"
    session.close()


def test_analysis_only_results_go_stale_and_come_back(start: Project) -> None:
    analysed = start.model_copy(
        update={
            "results": tuple(
                r.model_copy(update={"status": "not_designed", "run_status": "not_designed"})
                for r in start.results
            )
        }
    )
    c = column(start, 0, 0)
    edited, marked = refresh_status(ok(cmd.set_property(analysed, [c], "b_mm", 400)))
    assert c in marked
    back, again = refresh_status(edited.model_copy(update={"elements": analysed.elements}))
    assert again == ()
    assert {r.status for r in back.results} == {"not_designed"}


def test_a_design_basis_change_marks_analysed_results_too(start: Project) -> None:
    analysed = start.model_copy(
        update={
            "results": tuple(
                r.model_copy(update={"status": "not_designed", "run_status": "not_designed"})
                for r in start.results
            )
        }
    )
    marked, count = mark_results_out_of_date(analysed)
    assert count == len(start.results)
    assert {(r.status, r.run_status) for r in marked.results} == {("out_of_date", "not_designed")}
    assert mark_results_out_of_date(marked)[1] == 0  # already out of date: not counted again


# --- design-only slab inputs (founder, spec 19 step 3b) ---------------------------------


def _internal_beam(project: Project, storey: str) -> str:
    (b,) = beams_on(project, storey, "x=6000") & {
        e.id
        for e in project.elements
        if isinstance(e, Beam) and node(project, 6000, 0) in (e.start_node, e.end_node)
    }
    return b


def _override(project: Project, slab_id: str, member: str) -> Project:
    value: JsonValue = [{"member_id": member, "condition": "discontinuous"}]
    return ok(cmd.set_property(project, [slab_id], "edge_overrides", value))


def test_an_edge_override_marks_only_the_slab_and_its_slab_neighbours(start: Project) -> None:
    bl = slab(start, "L2", 3000, 2250)
    edited = _override(start, bl, _internal_beam(start, "L2"))
    # BL's own design and its neighbours' (shared top steel, two-way conditions); no beam,
    # column or pad: the loads BL passes down do not change
    assert stale_after(edited) == {bl, slab(start, "L2", 9000, 2250), slab(start, "L2", 3000, 6750)}


def test_edge_overrides_do_not_change_the_load_distribution(start: Project) -> None:
    """Guard for DESIGN_ONLY_SLAB_FIELDS: slab loads reach the beams by the 45° method, which
    does not read edge conditions. If beam loading ever uses BS 8110 Table 3.15 (edge-dependent
    shear coefficients), this fails: edge overrides must then become load inputs."""
    code = get_code("BS8110")
    bl = slab(start, "L2", 3000, 2250)
    edited = _override(start, bl, _internal_beam(start, "L2"))
    assert distribute_slabs(edited, code) == distribute_slabs(start, code)


def test_slab_detailing_marks_only_slabs(start: Project, tmp_path: Path) -> None:
    detailing = start.settings.slab_detailing.model_copy(update={"max_bar_mm": 20.0})
    settings = start.settings.model_copy(update={"slab_detailing": detailing})
    slabs = {e.id for e in start.elements if isinstance(e, Slab)}
    assert stale_after(start.model_copy(update={"settings": settings})) == slabs
    # through the session's settings change, too (no edit replay)
    path = tmp_path / "job.mtsd"
    create_project(path, start.settings, CREATED)
    save_project(path, start, CREATED)
    session = ProjectSession(clock=Clock(), autosave_delay_s=3600, autosave_max_wait_s=3600)
    session.open(path)
    assert session.update_settings(settings) == len(slabs)
    out = {r.element_id for r in session.current().project.results if r.status == "out_of_date"}
    assert out == slabs
    session.close()


# --- foundations (spec 22 step 1a) -------------------------------------------------------


def test_pad_size_bars_and_detailing_mark_the_pad_alone(start: Project) -> None:
    c1 = column(start, 0, 0)
    p = pad(start, c1)
    sized = ok(cmd.set_property(start, [p], "size", {"length_mm": 2000, "thickness_mm": 500}))
    assert stale_after(sized) == {p}
    barred = ok(cmd.set_property(start, [p], "bars", {"x": "Y16 @ 200"}))
    assert stale_after(barred) == {p}
    detailing = start.settings.foundation_detailing.model_copy(update={"max_bar_mm": 20.0})
    settings = start.settings.model_copy(update={"foundation_detailing": detailing})
    changed = start.model_copy(update={"settings": settings})
    pads = {e.id for e in start.elements if isinstance(e, Foundation)}
    assert stale_after(changed) == pads


def test_removing_a_pad_marks_its_column_base_condition() -> None:
    """A column's base end condition depends on the pad under it (BS 8110 cl. 3.8.1.6.2)."""
    project = with_pads(build())
    c1 = column(project, 0, 0)
    before = input_hashes(project)[c1]
    removed = ok(cmd.delete_elements(project, [pad(project, c1)]))
    assert input_hashes(removed)[c1] != before
