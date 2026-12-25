"""Structural Notes plans (spec 24 step 24c-1): the structural layout, the module opening
plans and each element's key plan."""

import itertools
import re
from io import BytesIO

import pytest
from pypdf import PdfReader

from drawings.fixtures import GRID
from engine.drawings.scene import overlaps, segment_hits_box
from engine.io.traces import StoredTrace
from engine.model.elements import Foundation
from engine.model.geometry import GridLine
from engine.model.project import Project
from engine.reports.notes import build_notes
from engine.reports.notes.layout import (
    LANDSCAPE,
    PORTRAIT,
    KEY_BOX_mm,
    PLAN_BOX_mm,
    id_ranges,
    orientation,
    size_legend,
)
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
    # grid lines cut to the members + 6 mm (founder): 12 × 9 m fits 1:100 portrait
    assert scale in STANDARD_SCALES and scale == 100
    assert orientation(extents) == (PORTRAIT, 100)
    layout = flat(" ".join(pages[2:12]))
    for s in project.storeys:
        assert f"{s.name} plan – 1:{scale}" in layout  # one heading, scale included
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
    assert "L1 plan –" in beams and "L2 plan –" in beams
    assert "L3 plan –" not in beams and "L4 plan –" not in beams
    slabs = opening("Module 3 – Slabs")  # S1 printed; S2 excluded
    assert "L1 plan –" in slabs and "L2 plan –" not in slabs
    footings = opening("Module 7 – Foundations")
    assert "Foundation layout – 1:" in footings and " plan – 1:" not in footings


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


def test_dimensions_equal_the_grid_spacings(run: tuple[Project, dict[str, StoredTrace]]) -> None:
    """Bay and overall dimensions on both axes, from the grid's own line offsets (mm)."""
    project, _ = run
    grid = project.grids[0]
    for where, shapes in every_plan(project):
        world = extent(project, shapes)
        p = lay_out(project, shapes, fitting_scale([world], *PLAN_BOX_mm), world, dimensions=True)
        for axis in ("x", "y"):
            offsets = [ln.offset_mm for ln in grid.lines if ln.axis == axis]
            bays = [f"{b - a:g}" for a, b in itertools.pairwise(offsets)]
            figures = [f.text for f in p.figures if f.id.startswith(f"dim:{grid.id}:{axis}:")]
            assert figures == [*bays, f"{offsets[-1] - offsets[0]:g}"], (where, axis)
        assert {"6000", "12000", "4500", "9000"} <= {f.text for f in p.figures}
        names = [t.box() for t in p.texts]
        for f in p.figures:  # names stay clear of the dimension figures
            assert not any(overlaps(f.box(), n) for n in names), where
    key = lay_out(
        project, every_plan(project)[0][1], 500, extent(project, every_plan(project)[0][1])
    )
    assert key.figures == []  # key plans carry no dimensions


def test_size_legend_groups_the_model_sizes(
    run: tuple[Project, dict[str, StoredTrace]], book: bytes
) -> None:
    project, _ = run
    assert size_legend(project, "L1") == "B1–B12: 230 × 450 · C1–C9: 300 × 300 · S1–S4: 150 thk"
    assert size_legend(project, "L4").startswith("B37–B48: 230 × 450 · C1–C9: 300 × 300")
    assert id_ranges(["B1", "B2", "B3", "B7", "B10", "B11", "C1"]) == "B1–B3, B7, B10–B11, C1"
    layout = flat(" ".join(texts(book)[2:12]))
    for s in project.storeys:
        assert size_legend(project, s.id) in layout


def test_base_schedule_equals_the_stored_footing_designs(
    run: tuple[Project, dict[str, StoredTrace]], book: bytes
) -> None:
    project, _ = run
    layout = flat(" ".join(texts(book)[2:12]))
    footings = [e for e in project.elements if isinstance(e, Foundation)]
    assert len(footings) == 9
    for f in footings:
        design = next(r for r in project.results if r.element_id == f.id).data["design"]
        assert isinstance(design, dict)
        size = f"{design['length_mm']:g} × {design['width_mm']:g} × {design['thickness_mm']:g}"
        soil = next(s for s in project.soils if s.id == f.soil_ref)
        assert soil.founding_depth_mm is not None
        depth_m = (soil.founding_depth_mm - project.settings.base_level_mm) / 1000
        level = f"\N{MINUS SIGN}{depth_m:.3f}"  # drawing convention: true minus
        row = f"{f.id} {f.foundation_type} {size} {level} {', '.join(f.supports)}"
        assert row in layout, row


def test_plan_pages_take_the_orientation_with_the_larger_scale() -> None:
    # 15 × 12 m: at 1:100 it needs 195 × 165 mm (45 mm of overrun, bubble and dimension
    # margins): too wide for portrait, too tall for landscape; 1:200 either way, a tie
    assert orientation([(0.0, 0.0, 15000.0, 12000.0)]) == (PORTRAIT, 200)
    # a long, shallow building: landscape allows 1:100 where portrait needs 1:200
    assert orientation([(0.0, 0.0, 21000.0, 7000.0)]) == (LANDSCAPE, 100)
    # a tall, narrow one: 1:100 fits neither (243 mm > 185 portrait, > 115 landscape): a tie
    assert orientation([(0.0, 0.0, 7000.0, 21000.0)]) == (PORTRAIT, 200)


def test_landscape_plan_pages_carry_the_header_and_footer(
    run: tuple[Project, dict[str, StoredTrace]],
) -> None:
    project, traces = run
    # a 40 m long grid: portrait needs 1:500, landscape allows 1:200
    lines = [*GRID.lines, GridLine(label="D", axis="x", offset_mm=40000.0)]
    wide = project.model_copy(update={"grids": (GRID.model_copy(update={"lines": tuple(lines)}),)})
    chosen = orientation([extent(wide, storey_shapes(wide, s.id)) for s in wide.storeys])
    assert chosen == (LANDSCAPE, 200)
    pdf = build_notes(wide, HEADER, entries=ENTRIES, traces=traces)
    reader = PdfReader(BytesIO(pdf))
    turned = []
    for i, page in enumerate(reader.pages):
        box = page.mediabox
        if float(box.width) > float(box.height):
            turned.append(i)
            text = page.extract_text()
            assert "Page" in text and "SN-01" in text  # header across the landscape page
            assert "Results must be checked by a qualified engineer." in text  # footer
    plans = [
        i
        for i, t in enumerate(texts(pdf))
        if re.search(r"^L\d plan – 1:", t, re.M) and not t.startswith("Contents")
    ]
    assert turned and set(plans) <= set(turned)  # every storey plan page is landscape
    assert not any(
        float(reader.pages[i].mediabox.width) > float(reader.pages[i].mediabox.height)
        for i, t in enumerate(texts(pdf))
        if t.startswith("Module 2 – Load path")
    )  # back to portrait after the plans


def test_grid_lines_run_6_mm_past_the_outermost_member(
    run: tuple[Project, dict[str, StoredTrace]],
) -> None:
    """The book's grid lines stop 6 mm (paper) beyond the members, not the engine's 1.5 m."""
    project, _ = run
    for where, shapes in every_plan(project):
        world = extent(project, shapes)
        p = lay_out(project, shapes, fitting_scale([world], *PLAN_BOX_mm), world)
        outline = [p.paper(q) for s in shapes for o in s.outlines for q in o]
        low_y, high_y = min(y for _, y in outline), max(y for _, y in outline)
        low_x, high_x = min(x for x, _ in outline), max(x for x, _ in outline)
        grid = [pts for pts, weight, _, _ in p.lines if weight == "grid"]
        assert len(grid) == 6, where
        for (x0, y0), (x1, y1) in grid:
            if abs(x0 - x1) < 1e-9:  # a line of the x axis runs up the page
                assert y0 == pytest.approx(low_y - 6.0) and y1 == pytest.approx(high_y + 6.0)
            else:
                assert x0 == pytest.approx(low_x - 6.0) and x1 == pytest.approx(high_x + 6.0)
