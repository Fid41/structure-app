"""Drawing sheets (spec 26 step 3, unit 6.5b) on the designed, gridded 4-storey fixture: views at
their own scale inside the frame and clear of each other, the notes and the title block; the
title block's values; scale bars; banners; tall column elevations cut at mid-storey with
numbered match lines naming the right sheet; a plan too large for the paper refused."""

from dataclasses import replace

import pytest

from drawings.fixtures import gridded_building
from engine.drawings.catalog import DrawingCatalog
from engine.drawings.scene import Box, Drawing, Polyline, Text, View, overlaps
from engine.drawings.sheet import (
    PAPERS,
    BINDING_MARGIN_mm,
    MARGIN_mm,
    Paper,
    SCALE_BAR_SEGMENT_mm,
    Sheet,
    SheetLayoutError,
    SheetTitle,
    lay_out,
    sheet_title,
)
from engine.model.drawing_edits import DrawingEdit, DrawingNote, TitleOverrides
from engine.model.project import Project


@pytest.fixture(scope="module")
def project() -> Project:
    return gridded_building()


@pytest.fixture(scope="module")
def catalog(project: Project) -> DrawingCatalog:
    return DrawingCatalog(project)


def _title(**fields: str) -> SheetTitle:
    values = {
        "company": "Acme Consulting", "project": "Office block", "title": "B1+B2",
        "number": "S-101", "revision": "A", "date": "2026-12-23", "status": "PRELIMINARY",
        "drawn_by": "AB", "checked_by": "CD", "code": "BS 8110 Amd 3",
    }  # fmt: skip
    return SheetTitle(**{**values, **fields})  # type: ignore[arg-type]


def _placed_boxes(drawing: Drawing, sheet: Sheet) -> list[tuple[str, Box]]:
    """Each placed view's drawn extent on the sheet (paper mm)."""
    out = []
    for placed in sheet.views:
        view = drawing.view(placed.view_id)
        x0, y0, x1, y1 = placed.window or view.bounds()
        ox, oy = placed.offset
        out.append((placed.view_id, (x0 + ox, y0 + oy, x1 + ox, y1 + oy)))
    return out


def _box_of(sheet: Sheet, item_id: str) -> Box:
    item = next(i for i in sheet.items if i.id == item_id)
    assert isinstance(item, Polyline)
    xs, ys = [p[0] for p in item.points], [p[1] for p in item.points]
    return min(xs), min(ys), max(xs), max(ys)


def _texts(sheet: Sheet, prefix: str) -> list[str]:
    return [i.text for i in sheet.items if isinstance(i, Text) and i.id.startswith(prefix)]


@pytest.mark.parametrize("paper", ["A3", "A4"])
def test_every_drawing_lays_out_inside_the_frame_and_clear(
    catalog: DrawingCatalog, paper: Paper
) -> None:
    spec = PAPERS[paper]
    frame = (BINDING_MARGIN_mm, MARGIN_mm, spec.width_mm - MARGIN_mm, spec.height_mm - MARGIN_mm)
    laid = 0
    for head in catalog.heads:
        if head.reason:
            continue
        drawing = catalog.drawing(head.id)
        try:
            sheets = lay_out(drawing, _title(), paper)
        except SheetLayoutError:
            assert paper == "A4" and head.kind == "slab"  # a 1:100 floor plan needs A3
            continue
        laid += 1
        for sheet in sheets:
            assert sheet.total == len(sheets)
            boxes = _placed_boxes(drawing, sheet)
            keep_out = [_box_of(sheet, "notes"), spec.block]
            for n, (view_id, box) in enumerate(boxes):
                x0, y0, x1, y1 = box
                assert frame[0] - 1e-6 <= x0 and x1 <= frame[2] + 1e-6, (head.id, view_id)
                assert frame[1] - 1e-6 <= y0 and y1 <= frame[3] + 1e-6, (head.id, view_id)
                assert not any(overlaps(box, k) for k in keep_out), (head.id, view_id)
                assert not any(overlaps(box, b) for _, b in boxes[n + 1 :]), (head.id, view_id)
    assert laid >= 15


def test_title_block_values_scale_and_sheet_number(catalog: DrawingCatalog) -> None:
    drawing = catalog.drawing("beam:B1+B2")
    (sheet,) = lay_out(drawing, _title(), "A3")
    titles = " ".join(_texts(sheet, "title:"))
    for value in ("Acme Consulting", "Office block", "S-101", "PRELIMINARY", "AB", "CD"):
        assert value in titles
    assert "As shown" in titles  # elevation 1:50, sections 1:20
    assert "1 of 1" in titles
    assert _texts(sheet, "view-title:elevation") == ["Elevation 1:50"]


def test_long_values_are_shortened_to_their_cell(catalog: DrawingCatalog) -> None:
    drawing = catalog.drawing("beam:B1+B2")
    (sheet,) = lay_out(drawing, _title(project="A" * 200, company="Very long company " * 9))
    for key in ("project", "company"):
        text = next(i for i in sheet.items if isinstance(i, Text) and i.id == f"title:{key}:1")
        cell = _box_of(sheet, f"title-block:{key}")
        assert text.text.endswith("…")
        assert text.box()[2] <= cell[2] + 1e-6


def test_scale_bar_is_ten_times_scale_per_segment(catalog: DrawingCatalog) -> None:
    drawing = catalog.drawing("beam:B1+B2")
    (sheet,) = lay_out(drawing, _title(), "A3")
    segments = [
        i
        for i in sheet.items
        if isinstance(i, Polyline) and i.id.startswith("scale-bar:elevation:")
    ]
    assert len(segments) == 4
    for n, seg in enumerate(segments):
        xs = sorted({p[0] for p in seg.points})
        assert xs[1] - xs[0] == pytest.approx(SCALE_BAR_SEGMENT_mm)
        assert seg.solid == (n % 2 == 0)
    assert "2000 mm" in _texts(sheet, "scale-bar:elevation:end")  # 4 × 10 mm × 50


def test_notes_bar_key_and_engineer_notes_are_on_the_sheet(catalog: DrawingCatalog) -> None:
    drawing = replace(catalog.drawing("beam:B1+B2"), bar_key=(("B03", "3Y20-B03"),))
    (sheet,) = lay_out(drawing, _title(), "A3", ["Check the setting-out with the architect."])
    notes = " ".join(_texts(sheet, "note:"))
    assert notes.startswith("NOTES")
    assert "DO NOT SCALE" in notes
    assert "Check the setting-out with the architect." in notes
    assert "BAR KEY B03 = 3Y20-B03" in notes


def test_out_of_date_and_provisional_banners(catalog: DrawingCatalog) -> None:
    base = catalog.drawing("beam:B1+B2")
    (plain,) = lay_out(base, _title())
    assert not _texts(plain, "banner:")
    flagged = replace(base, out_of_date=True, provisional_marks=True)
    (sheet,) = lay_out(flagged, _title())
    assert _texts(sheet, "banner:") == [
        "OUT OF DATE: re-run Design before issuing",
        "PROVISIONAL MARKS – may change when all members are designed",
    ]


def test_tall_column_elevation_is_cut_at_mid_storey_with_match_lines(
    catalog: DrawingCatalog,
) -> None:
    drawing = catalog.drawing("column:C2", {"elevation": 20})
    elevation = drawing.view("elevation")
    # one storey at 1:20 is 150 mm on paper: taller than A4's drawing area, so A4 refuses
    with pytest.raises(SheetLayoutError, match="Elevation at 1:20"):
        lay_out(drawing, _title(), "A4")
    sheets = lay_out(drawing, _title(), "A3")
    parts = [(s.number, p) for s in sheets for p in s.views if p.view_id == "elevation"]
    assert len(parts) >= 2
    windows = [p.window for _, p in parts]
    assert all(w is not None for w in windows)
    # Top part first; parts meet at mid-storey cuts and cover the whole height.
    lows = [w[1] for w in windows if w is not None]
    highs = [w[3] for w in windows if w is not None]
    assert highs[0] == pytest.approx(elevation.bounds()[3])
    assert lows[-1] == pytest.approx(elevation.bounds()[1])
    for low, high in zip(lows, highs[1:], strict=False):
        assert low == pytest.approx(high)
        assert any(low == pytest.approx(c) for c in elevation.cuts)
    # Match line n sits between part n and n + 1 and names the other part's sheet.
    sheet_of = [number for number, _ in parts]
    for n in range(1, len(parts)):
        above = next(s for s in sheets if s.number == sheet_of[n - 1])
        below = next(s for s in sheets if s.number == sheet_of[n])
        assert f"MATCH LINE {n} – continued on sheet {sheet_of[n]}" in _texts(above, "match:")
        assert f"MATCH LINE {n} – continued on sheet {sheet_of[n - 1]}" in _texts(below, "match:")
    assert all(f"of {len(sheets)}" in " ".join(_texts(s, "title:sheet")) for s in sheets)


def test_long_beam_elevation_is_cut_at_mid_span(catalog: DrawingCatalog) -> None:
    drawing = catalog.drawing("beam:B1+B2", {"elevation": 20})
    elevation = drawing.view("elevation")
    assert elevation.cut_axis == "x"
    assert elevation.cuts == pytest.approx((150.0, 450.0))  # mid-span of 6 m spans at 1:20
    sheets = lay_out(drawing, _title(), "A3")
    parts = [p for s in sheets for p in s.views if p.view_id == "elevation"]
    windows = [p.window for p in parts]
    assert len(windows) >= 2 and all(w is not None for w in windows)
    lefts = [w[0] for w in windows if w is not None]
    rights = [w[2] for w in windows if w is not None]
    assert lefts[0] == pytest.approx(elevation.bounds()[0])
    assert rights[-1] == pytest.approx(elevation.bounds()[2])
    for right, left in zip(rights, lefts[1:], strict=False):  # left to right, meeting at cuts
        assert right == pytest.approx(left)
        assert any(right == pytest.approx(c) for c in elevation.cuts)


def test_a_plan_too_large_is_refused_with_the_reason(catalog: DrawingCatalog) -> None:
    slab = next(h for h in catalog.heads if h.kind == "slab" and not h.reason)
    drawing = catalog.drawing(slab.id, {"plan": 50})
    with pytest.raises(SheetLayoutError, match=r"Plan at 1:50 \(\d+ × \d+ mm\) does not fit on A4"):
        lay_out(drawing, _title(), "A4")


def test_sheet_title_from_the_project_and_the_edit(
    project: Project, catalog: DrawingCatalog
) -> None:
    drawing = catalog.drawing("beam:B1+B2")
    generated = sheet_title(project, drawing, None)
    assert generated.status == "PRELIMINARY"
    assert generated.title == drawing.title
    assert generated.project == project.settings.name
    assert generated.code == project.settings.code_label()
    edit = DrawingEdit(
        drawing_id=drawing.id,
        notes=(DrawingNote(id="N1", text="note"),),
        title=TitleOverrides(number="S-7", status="FOR APPROVAL"),
    )
    given = sheet_title(project, drawing, edit)
    assert (given.number, given.status) == ("S-7", "FOR APPROVAL")


def test_views_are_never_scaled_to_fit(catalog: DrawingCatalog) -> None:
    drawing = catalog.drawing("beam:B1+B2")
    for paper in ("A3", "A4"):
        for sheet in lay_out(drawing, _title(), paper):
            for placed in sheet.views:
                view: View = drawing.view(placed.view_id)
                assert f"1:{view.scale}" in " ".join(_texts(sheet, f"view-title:{view.id}"))
