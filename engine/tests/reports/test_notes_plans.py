"""Structural Notes plans (spec 24 step 24c-1): the structural layout, the module opening
plans and each element's key plan."""

import itertools
import re

import pytest

from engine.drawings.scene import overlaps, segment_hits_box
from engine.io.traces import StoredTrace
from engine.model.elements import Foundation
from engine.model.project import Project
from engine.reports.notes import build_notes
from engine.reports.notes.layout import KEY_BOX_mm, PLAN_BOX_mm
from engine.reports.notes.plans import (
    STANDARD_SCALES,
    Shape,
    extent,
    fitting_scale,
    foundation_shapes,
    lay_out,
    storey_shapes,
)
from reports.test_notes_elements import (
    ENTRIES,
    HEADER,
    designed_run,
    flat,
    notes_book,
    section,
    texts,
)


@pytest.fixture(scope="module")
def run() -> tuple[Project, dict[str, StoredTrace]]:
    return designed_run()


@pytest.fixture(scope="module")
def book(run: tuple[Project, dict[str, StoredTrace]]) -> bytes:
    return notes_book(run)


def every_plan(project: Project) -> list[tuple[str, list[Shape]]]:
    out = [(s.id, storey_shapes(project, s.id)) for s in project.storeys]
    return [*out, ("foundations", foundation_shapes(project))]


def test_every_element_is_named_on_its_plan_clear_of_outlines_and_other_names(
    run: tuple[Project, dict[str, StoredTrace]],
) -> None:
    project, _ = run
    named: set[str] = set()
    for where, shapes in every_plan(project):
        world = extent(project, shapes)
        p = lay_out(project, shapes, fitting_scale([world], *PLAN_BOX_mm), world)
        assert sorted(t.text for t in p.texts) == sorted(s.element_id for s in shapes), where
        boxes = [t.box() for t in p.texts]
        for a, b in itertools.combinations(boxes, 2):
            assert not overlaps(a, b), where  # no two names overlap
        for t in p.texts:  # no name sits on an outline or a grid line
            for points, _, closed, _ in p.lines:
                ring = [*points, *(points[:1] if closed else ())]
                for segment in itertools.pairwise(ring):
                    assert not segment_hits_box(segment, t.box()), (where, t.text)
        for s in shapes:  # each name is at its element: on the label point or led from it
            t = next(t for t in p.texts if t.text == s.element_id)
            at = p.paper(s.label_at)
            leader = next((ln for ln in p.leaders if ln.id == f"leader:{s.element_id}"), None)
            if leader is not None:
                assert leader.points[0] == at, where
            else:
                x0, y0, x1, y1 = t.box()
                assert x0 <= at[0] <= x1 and y0 <= at[1] <= y1, where
        named |= {s.element_id for s in shapes}
    assert named == {e.id for e in project.elements}  # every element is on a plan


def test_storey_plans_share_one_standard_scale_and_state_it(
    run: tuple[Project, dict[str, StoredTrace]], book: bytes
) -> None:
    project, _ = run
    pages = texts(book)
    extents = [extent(project, storey_shapes(project, s.id)) for s in project.storeys]
    scale = fitting_scale(extents, *PLAN_BOX_mm)
    assert scale in STANDARD_SCALES and scale == 100
    layout = flat(" ".join(pages[2:12]))
    for s in project.storeys:
        assert f"{s.name} – plan, 1:{scale}" in layout
    found = re.search(r"Foundation layout – 1:(\d+)", layout)
    assert found and int(found[1]) in STANDARD_SCALES
    contents = flat(pages[1])
    order = [
        contents.index(x)
        for x in ("Structural layout", "L1 plan", "Foundation layout", "Module 2 – Load path")
    ]
    assert order == sorted(order)
    for e in project.elements:  # every name in the book is on the layout plans' pages
        assert re.search(rf"\b{e.id}\b", layout), e.id


def test_module_plans_show_only_storeys_with_its_elements(book: bytes) -> None:
    pages = texts(book)

    def opening(module: str) -> str:
        start = next(i for i, t in enumerate(pages) if t.startswith(module))
        end = next(
            i for i in range(start, len(pages)) if re.search(r"^[SBCF]\d+ – ", pages[i], re.M)
        )
        return flat(" ".join(pages[start:end]))

    beams = opening("Module 4 – Beams")  # B1 printed (L1), B13 typical of it (L2)
    assert "L1 – plan" in beams and "L2 – plan" in beams
    assert "L3 – plan" not in beams and "L4 – plan" not in beams
    slabs = opening("Module 3 – Slabs")  # S1 printed; S2 excluded
    assert "L1 – plan" in slabs and "L2 – plan" not in slabs
    footings = opening("Module 7 – Foundations")
    assert "Foundation layout – 1:" in footings and "– plan" not in footings


def test_key_plans_hatch_the_element_and_its_group(
    run: tuple[Project, dict[str, StoredTrace]], book: bytes
) -> None:
    project, _ = run
    shapes = storey_shapes(project, "L1")
    world = extent(project, shapes)
    scale = fitting_scale([world], *KEY_BOX_mm)
    p = lay_out(project, shapes, scale, world, highlight=["B1"], named=["B1"], faint=True)
    heavy = [pts for pts, weight, closed, _ in p.lines if weight == "highlight"]
    b1 = next(s for s in shapes if s.element_id == "B1")
    assert heavy == [tuple(p.paper(q) for q in b1.outlines[0])]  # only B1's outline
    assert [t.text for t in p.texts] == ["B1"]
    assert {w for _, w, _, _ in p.lines} <= {"highlight", "faint", "grid"}
    pages = texts(book)
    beam = section(pages, "B1 – Beam, L1")
    assert f"Key plan – L1, 1:{scale}" in beam
    footing = section(pages, "F1 – Foundation, Foundations")
    assert re.search(r"Key plan – foundations, 1:\d+", footing)
    assert any(isinstance(e, Foundation) for e in project.elements)


def test_rebuild_gives_identical_bytes(run: tuple[Project, dict[str, StoredTrace]]) -> None:
    project, traces = run
    one = build_notes(project, HEADER, entries=ENTRIES, traces=traces)
    two = build_notes(project, HEADER, entries=ENTRIES, traces=traces)
    assert one == two
