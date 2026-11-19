"""DXF underlay import (spec 11 step 1).

Sample drawings are written per test with ezdxf, plus one hand-written ASCII R12 file
so the reader is not only tested against its own writer. Expected coordinates are
worked out by hand in the comments.
"""

from __future__ import annotations

import dataclasses
import math
from pathlib import Path

import pytest
from ezdxf.document import Drawing
from ezdxf.filemanagement import new as new_drawing

from engine.io import dxf_import
from engine.io.dxf_import import (
    ARC_CHORD_TOLERANCE_mm,
    DxfDrawing,
    open_dxf,
    process_dxf,
    read_dxf,
    segments_for_arc,
    simplify,
    units_warning,
)
from engine.io.errors import DxfImportError

INSUNITS = {"mm": 4, "cm": 5, "m": 6}


def new_doc(units: str | None = "mm") -> Drawing:
    doc = new_drawing("R2010")
    doc.header["$INSUNITS"] = INSUNITS[units] if units is not None else 0
    return doc


def save(doc: Drawing, tmp_path: Path, name: str = "plan.dxf") -> Path:
    path = tmp_path / name
    doc.saveas(path)
    return path


def frame(doc: Drawing, width: float = 12000.0, depth: float = 9000.0) -> None:
    """A plausible building outline so the units sanity check stays quiet."""
    doc.modelspace().add_lwpolyline(
        [(0, 0), (width, 0), (width, depth), (0, depth)], close=True, dxfattribs={"layer": "A-WALL"}
    )


def on_layer(drawing: DxfDrawing, layer: str) -> list[dxf_import.DxfPolyline]:
    return [line for line in drawing.polylines if line.layer == layer]


def close_to(a: tuple[float, float], b: tuple[float, float], tol: float = 1e-6) -> bool:
    return math.dist(a, b) <= tol


# --- basic entities -----------------------------------------------------------


def test_line_and_closed_polyline(tmp_path: Path) -> None:
    doc = new_doc()
    frame(doc)
    doc.modelspace().add_line((0, 0), (6000, 4500), dxfattribs={"layer": "GRID"})
    drawing = read_dxf(save(doc, tmp_path))

    (line,) = on_layer(drawing, "GRID")
    assert line.points == ((0.0, 0.0), (6000.0, 4500.0))
    assert not line.closed
    (outline,) = on_layer(drawing, "A-WALL")
    assert outline.closed
    assert outline.points == ((0.0, 0.0), (12000.0, 0.0), (12000.0, 9000.0), (0.0, 9000.0))
    assert drawing.units == "mm" and drawing.units_from_file
    assert drawing.entity_count == 2
    assert drawing.warnings == ()
    assert drawing.file_name == "plan.dxf"


def test_bulge_gives_a_semicircle_within_the_chord_tolerance(tmp_path: Path) -> None:
    # (0,0) → (2000,0) with bulge 1: semicircle, centre (1000, 0), r 1000, anticlockwise
    # from 180° to 360°, so it passes through (1000, -1000).
    doc = new_doc()
    frame(doc)
    doc.modelspace().add_lwpolyline(
        [(0, 0, 1.0), (2000, 0, 0.0)], format="xyb", dxfattribs={"layer": "ARC"}
    )
    (arc,) = on_layer(read_dxf(save(doc, tmp_path)), "ARC")
    assert close_to(arc.points[0], (0, 0)) and close_to(arc.points[-1], (2000, 0))
    # r 1000: 50 pieces per circle, 25 for the half; the lowest point is within the
    # chord tolerance of (1000, -1000).
    assert len(arc.points) == 26
    assert min(p[1] for p in arc.points) == pytest.approx(-1000, abs=ARC_CHORD_TOLERANCE_mm)
    for p in arc.points:
        assert math.dist(p, (1000, 0)) == pytest.approx(1000, abs=1e-6)
        assert p[1] <= 1e-9
    for a, b in zip(arc.points, arc.points[1:], strict=False):
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        assert 1000 - math.dist(mid, (1000, 0)) <= ARC_CHORD_TOLERANCE_mm + 1e-9


def test_negative_bulge_goes_the_other_way(tmp_path: Path) -> None:
    doc = new_doc()
    frame(doc)
    doc.modelspace().add_lwpolyline(
        [(0, 0, -1.0), (2000, 0, 0.0)], format="xyb", dxfattribs={"layer": "ARC"}
    )
    (arc,) = on_layer(read_dxf(save(doc, tmp_path)), "ARC")
    assert max(p[1] for p in arc.points) == pytest.approx(1000, abs=ARC_CHORD_TOLERANCE_mm)
    assert all(p[1] >= -1e-9 for p in arc.points)


def test_circle_pieces_and_chord_tolerance(tmp_path: Path) -> None:
    doc = new_doc()
    frame(doc)
    doc.modelspace().add_circle((5000, 5000), 300, dxfattribs={"layer": "COL"})
    (circle,) = on_layer(read_dxf(save(doc, tmp_path)), "COL")
    assert circle.closed
    # r 300, tol 2: step 2 acos(1 - 2/300) = 0.23101 rad → ceil(27.20) = 28 pieces.
    assert len(circle.points) == 28
    for p in circle.points:
        assert math.dist(p, (5000, 5000)) == pytest.approx(300, abs=1e-6)


def test_small_circle_gets_at_least_8_pieces(tmp_path: Path) -> None:
    # r 50, tol 2: step 2 acos(0.96) = 0.56759 rad → ceil(11.07) = 12 (≥ 8).
    assert segments_for_arc(50, 2 * math.pi) == 12
    doc = new_doc()
    frame(doc)
    doc.modelspace().add_circle((0, 0), 50, dxfattribs={"layer": "COL"})
    (circle,) = on_layer(read_dxf(save(doc, tmp_path)), "COL")
    assert len(circle.points) >= 8
    assert len(circle.points) == 12


def test_segment_count_limits_and_arc_share() -> None:
    assert segments_for_arc(1.0, 2 * math.pi) == 8  # r below the tolerance → minimum
    assert segments_for_arc(0.0, 2 * math.pi) == 8
    assert segments_for_arc(1e6, 2 * math.pi) == 64  # huge radius → maximum
    assert segments_for_arc(1e6, math.pi / 2) == 16  # quarter arc: share of 64
    assert segments_for_arc(1e6, -math.pi) == 32  # sign ignored
    assert segments_for_arc(50, 1e-6) == 1


def test_arc_entity(tmp_path: Path) -> None:
    # Arc centre (0,0), r 1000, 0° → 90°: from (1000, 0) to (0, 1000).
    doc = new_doc()
    frame(doc)
    doc.modelspace().add_arc((0, 0), 1000, 0, 90, dxfattribs={"layer": "ARC"})
    (arc,) = on_layer(read_dxf(save(doc, tmp_path)), "ARC")
    assert close_to(arc.points[0], (1000, 0)) and close_to(arc.points[-1], (0, 1000))
    assert not arc.closed


def test_arc_across_zero_degrees(tmp_path: Path) -> None:
    # 270° → 90° anticlockwise passes through 0° (1000, 0).
    doc = new_doc()
    frame(doc)
    doc.modelspace().add_arc((0, 0), 1000, 270, 90, dxfattribs={"layer": "ARC"})
    (arc,) = on_layer(read_dxf(save(doc, tmp_path)), "ARC")
    assert close_to(arc.points[0], (0, -1000)) and close_to(arc.points[-1], (0, 1000))
    assert all(p[0] >= -1e-9 for p in arc.points)


def test_mirrored_arc_is_converted_to_world(tmp_path: Path) -> None:
    # Extrusion (0,0,-1) mirrors x: OCS centre (1000, 0) is world (-1000, 0).
    doc = new_doc()
    frame(doc)
    doc.modelspace().add_circle((1000, 0), 100, dxfattribs={"layer": "M", "extrusion": (0, 0, -1)})
    (circle,) = on_layer(read_dxf(save(doc, tmp_path)), "M")
    cx = sum(p[0] for p in circle.points) / len(circle.points)
    assert cx == pytest.approx(-1000, abs=1e-6)


def test_ellipse_and_spline_are_flattened(tmp_path: Path) -> None:
    doc = new_doc()
    frame(doc)
    msp = doc.modelspace()
    msp.add_ellipse((0, 0), major_axis=(2000, 0), ratio=0.5, dxfattribs={"layer": "E"})
    msp.add_spline([(0, 0), (1000, 1000), (2000, 0), (3000, 1000)], dxfattribs={"layer": "S"})
    drawing = read_dxf(save(doc, tmp_path))
    (ellipse,) = on_layer(drawing, "E")
    xs = [p[0] for p in ellipse.points]
    ys = [p[1] for p in ellipse.points]
    assert max(xs) == pytest.approx(2000, abs=1) and max(ys) == pytest.approx(1000, abs=3)
    (spline,) = on_layer(drawing, "S")
    assert close_to(spline.points[0], (0, 0)) and close_to(spline.points[-1], (3000, 1000))


def test_old_style_polylines(tmp_path: Path) -> None:
    doc = new_doc()
    frame(doc)
    msp = doc.modelspace()
    msp.add_polyline2d([(0, 0), (1000, 0), (1000, 1000)], close=True, dxfattribs={"layer": "P2"})
    msp.add_polyline3d([(0, 0, 0), (500, 0, 300), (500, 500, 0)], dxfattribs={"layer": "P3"})
    drawing = read_dxf(save(doc, tmp_path))
    (p2,) = on_layer(drawing, "P2")
    assert p2.closed and p2.points == ((0.0, 0.0), (1000.0, 0.0), (1000.0, 1000.0))
    (p3,) = on_layer(drawing, "P3")
    assert p3.points == ((0.0, 0.0), (500.0, 0.0), (500.0, 500.0))  # z dropped


# --- units --------------------------------------------------------------------


@pytest.mark.parametrize(("units", "factor"), [("mm", 1), ("cm", 10), ("m", 1000)])
def test_header_units_convert_to_mm(tmp_path: Path, units: str, factor: float) -> None:
    doc = new_doc(units)
    doc.modelspace().add_line((0, 0), (12000 / factor, 9000 / factor))
    drawing = read_dxf(save(doc, tmp_path))
    assert drawing.units == units and drawing.units_from_file
    assert drawing.mm_per_unit == factor
    assert drawing.polylines[0].points[1] == pytest.approx((12000, 9000))
    assert drawing.warnings == ()


def test_chosen_units_override_the_header(tmp_path: Path) -> None:
    doc = new_doc("mm")
    doc.modelspace().add_line((0, 0), (12, 9))
    drawing = read_dxf(save(doc, tmp_path), units="m")
    assert drawing.units == "m" and not drawing.units_from_file
    assert drawing.polylines[0].points[1] == pytest.approx((12000, 9000))


@pytest.mark.parametrize("code", [0, 1, 2, 7, 14])
def test_unknown_units_raise(tmp_path: Path, code: int) -> None:
    doc = new_doc()
    doc.header["$INSUNITS"] = code
    frame(doc)
    with pytest.raises(DxfImportError, match="drawing units unknown: choose mm, cm or m"):
        read_dxf(save(doc, tmp_path))


def test_unknown_chosen_units_raise(tmp_path: Path) -> None:
    doc = new_doc()
    frame(doc)
    with pytest.raises(DxfImportError, match="unknown drawing units 'ft'"):
        read_dxf(save(doc, tmp_path), units="ft")  # type: ignore[arg-type]


def test_too_small_drawing_warns_and_suggests_m(tmp_path: Path) -> None:
    # Drawn in m but read as mm: 12 × 9 → 12 mm wide; as m it is 12 000 mm.
    doc = new_doc("mm")
    frame(doc, 12, 9)
    drawing = read_dxf(save(doc, tmp_path))
    assert drawing.units_warning == (
        "Drawing is 12 mm wide — are the units right? It looks like m: choose m as the "
        "drawing units."
    )
    assert drawing.warnings == ()  # shown beside the units choice, not in the list


def test_too_large_drawing_warns_and_suggests_mm(tmp_path: Path) -> None:
    # Drawn in mm but read as m: 30 000 units → 30 000 000 mm (30 km); as mm 30 m.
    doc = new_doc("m")
    frame(doc, 30000, 20000)
    drawing = read_dxf(save(doc, tmp_path))
    assert drawing.units_warning == (
        "Drawing is 30000 m wide — are the units right? It looks like mm: choose mm as "
        "the drawing units."
    )
    assert drawing.warnings == ()


def test_one_read_processes_in_any_units(tmp_path: Path) -> None:
    """ezdxf reads the file once; processing in other units needs no second read."""
    doc = new_doc(None)
    frame(doc, 12, 9)
    opened = open_dxf(save(doc, tmp_path))
    assert opened.file_units is None
    in_m = process_dxf(opened, "m")
    in_cm = process_dxf(opened, "cm")
    assert in_m.extent is not None and in_m.extent.max == (12000, 9000)
    assert in_cm.extent is not None and in_cm.extent.max == (120, 90)
    assert in_m.units_warning is None and in_cm.units_warning is not None
    with pytest.raises(DxfImportError, match="drawing units unknown"):
        process_dxf(opened, None)


def test_units_warning_picks_the_most_likely_unit() -> None:
    assert units_warning(2000, "mm") is None
    assert units_warning(1_000_000, "mm") is None
    # 1500 cm-units read as cm = 15 000 mm: fine. Read as mm = 1500 mm: too small;
    # cm (15 000) is nearer the typical 30 m than m (1 500 000 is out of range).
    assert units_warning(1500, "mm") == (
        "Drawing is 1500 mm wide — are the units right? It looks like cm: choose cm as "
        "the drawing units."
    )
    # 5 mm-units read as mm: m gives 5000 mm, cm 50 mm (out): m.
    assert "It looks like m:" in str(units_warning(5, "mm"))
    # Nothing plausible: no suggestion.
    assert units_warning(0.001, "mm") == "Drawing is 0 mm wide — are the units right?"
    assert units_warning(5e12, "m") == "Drawing is 5000000000 m wide — are the units right?"


# --- blocks and layers --------------------------------------------------------


def test_nested_block_scaled_and_rotated(tmp_path: Path) -> None:
    # Inner block: line (0,0)-(100,0) on layer 0. Outer block inserts inner at (50, 0).
    # Model space inserts outer at (1000, 2000), scale 2, rotation 90°:
    # local (50,0) → scaled (100, 0) → rotated (0, 100) → (1000, 2100);
    # local (150,0) → (300, 0) → (0, 300) → (1000, 2300).
    doc = new_doc()
    frame(doc)
    inner = doc.blocks.new("INNER")
    inner.add_line((0, 0), (100, 0), dxfattribs={"layer": "0"})
    outer = doc.blocks.new("OUTER")
    outer.add_blockref("INNER", (50, 0), dxfattribs={"layer": "0"})
    doc.modelspace().add_blockref(
        "OUTER",
        (1000, 2000),
        dxfattribs={"layer": "A-DOOR", "xscale": 2, "yscale": 2, "rotation": 90},
    )
    drawing = read_dxf(save(doc, tmp_path))
    (line,) = on_layer(drawing, "A-DOOR")  # layer 0 inherits the insert's layer
    assert close_to(line.points[0], (1000, 2100)) and close_to(line.points[1], (1000, 2300))


def test_block_entities_on_their_own_layer_keep_it(tmp_path: Path) -> None:
    doc = new_doc()
    frame(doc)
    block = doc.blocks.new("WIN")
    block.add_line((0, 0), (900, 0), dxfattribs={"layer": "A-GLAZ"})
    block.add_line((0, 100), (900, 100), dxfattribs={"layer": "0"})
    doc.modelspace().add_blockref("WIN", (0, 0), dxfattribs={"layer": "A-WALL"})
    drawing = read_dxf(save(doc, tmp_path))
    assert len(on_layer(drawing, "A-GLAZ")) == 1
    assert len(on_layer(drawing, "A-WALL")) == 2  # frame + inherited block line


def test_block_array_minsert(tmp_path: Path) -> None:
    doc = new_doc()
    frame(doc)
    block = doc.blocks.new("TILE")
    block.add_line((0, 0), (100, 0), dxfattribs={"layer": "T"})
    insert = doc.modelspace().add_blockref("TILE", (0, 0))
    insert.grid(size=(2, 3), spacing=(500, 1000))  # 2 rows × 3 columns
    lines = on_layer(read_dxf(save(doc, tmp_path)), "T")
    starts = sorted(line.points[0] for line in lines)
    assert starts == [(0, 0), (0, 500), (1000, 0), (1000, 500), (2000, 0), (2000, 500)]


def test_non_uniform_scale_turns_circle_into_ellipse(tmp_path: Path) -> None:
    doc = new_doc()
    frame(doc)
    block = doc.blocks.new("C")
    block.add_circle((0, 0), 100, dxfattribs={"layer": "C"})
    doc.modelspace().add_blockref("C", (0, 0), dxfattribs={"xscale": 3, "yscale": 1})
    (shape,) = on_layer(read_dxf(save(doc, tmp_path)), "C")
    assert max(p[0] for p in shape.points) == pytest.approx(300, abs=1)
    assert max(p[1] for p in shape.points) == pytest.approx(100, abs=3)


def test_block_attributes_are_text(tmp_path: Path) -> None:
    doc = new_doc()
    frame(doc)
    block = doc.blocks.new("TAG")
    block.add_circle((0, 0), 200)
    insert = doc.modelspace().add_blockref("TAG", (3000, 3000), dxfattribs={"layer": "A-ANNO"})
    insert.add_attrib("ROOM", "Kitchen", (3000, 3000), dxfattribs={"height": 250})
    drawing = read_dxf(save(doc, tmp_path))
    (text,) = drawing.texts
    assert text.text == "Kitchen" and text.layer == "A-ANNO" and text.height_mm == 250


def test_dimension_is_exploded(tmp_path: Path) -> None:
    doc = new_doc()
    frame(doc)
    dim = doc.modelspace().add_linear_dim(
        base=(0, -1000), p1=(0, 0), p2=(6000, 0), dxfattribs={"layer": "A-DIMS"}
    )
    dim.render()
    drawing = read_dxf(save(doc, tmp_path))
    assert on_layer(drawing, "A-DIMS")  # dimension and extension lines
    assert any(t.text == "6000" for t in drawing.texts)


def test_messy_layers(tmp_path: Path) -> None:
    doc = new_doc()
    frame(doc)
    doc.layers.add("Hidden Stuff").off()
    doc.layers.add("FROZEN#1").freeze()
    doc.layers.add("Empty layer")
    doc.layers.add("Walls")
    msp = doc.modelspace()
    msp.add_line((0, 0), (1000, 0), dxfattribs={"layer": "Hidden Stuff"})
    msp.add_line((0, 0), (0, 1000), dxfattribs={"layer": "FROZEN#1"})
    msp.add_line((0, 0), (500, 500), dxfattribs={"layer": "walls"})  # other case → table name
    msp.add_line((0, 0), (200, 0), dxfattribs={"layer": "NOT-IN-TABLE"})
    drawing = read_dxf(save(doc, tmp_path))
    layers = {layer.name: layer for layer in drawing.layers}
    assert not layers["Hidden Stuff"].visible_in_file
    assert not layers["FROZEN#1"].visible_in_file
    assert layers["Empty layer"].entity_count == 0 and layers["Empty layer"].visible_in_file
    assert layers["Walls"].entity_count == 1 and "walls" not in layers
    assert layers["NOT-IN-TABLE"].visible_in_file and layers["NOT-IN-TABLE"].entity_count == 1
    assert layers["Hidden Stuff"].entity_count == 1  # geometry still returned
    names = [layer.name for layer in drawing.layers]
    assert names == sorted(names, key=lambda n: (n.casefold(), n))


def test_text_and_mtext(tmp_path: Path) -> None:
    doc = new_doc()
    frame(doc)
    msp = doc.modelspace()
    msp.add_text(
        "LIVING ROOM",
        dxfattribs={"insert": (2000, 3000), "height": 200, "rotation": 30, "layer": "A-ANNO"},
    )
    msp.add_mtext(
        "{\\fArial|b1;Bed}\\Proom 2",
        dxfattribs={"insert": (5000, 3000), "char_height": 150, "layer": "A-ANNO"},
    )
    msp.add_text("   ", dxfattribs={"insert": (0, 0)})
    drawing = read_dxf(save(doc, tmp_path))
    texts = {t.text: t for t in drawing.texts}
    assert set(texts) == {"LIVING ROOM", "Bed room 2"}
    living = texts["LIVING ROOM"]
    assert living.insert == (2000, 3000) and living.height_mm == 200
    assert living.rotation_deg == 30 and living.layer == "A-ANNO"
    assert texts["Bed room 2"].height_mm == 150


def test_text_is_scaled_with_units(tmp_path: Path) -> None:
    doc = new_doc("m")
    frame(doc, 12, 9)
    doc.modelspace().add_text("A", dxfattribs={"insert": (2, 3), "height": 0.25})
    (text,) = read_dxf(save(doc, tmp_path)).texts
    assert text.insert == pytest.approx((2000, 3000)) and text.height_mm == pytest.approx(250)


def test_skipped_types_are_counted(tmp_path: Path) -> None:
    doc = new_doc()
    frame(doc)
    msp = doc.modelspace()
    hatch = msp.add_hatch()
    hatch.paths.add_polyline_path([(0, 0), (100, 0), (100, 100)])
    msp.add_point((5, 5))
    msp.add_point((6, 6))
    mesh = msp.add_polyface()
    mesh.append_face([(0, 0, 0), (100, 0, 0), (100, 100, 0)])
    drawing = read_dxf(save(doc, tmp_path))
    assert drawing.skipped == (("HATCH", 1), ("POINT", 2), ("POLYLINE (mesh)", 1))
    assert drawing.entity_count == 1


def test_paper_space_is_ignored(tmp_path: Path) -> None:
    doc = new_doc()
    frame(doc)
    doc.layout("Layout1").add_line((0, 0), (420, 297), dxfattribs={"layer": "TITLE"})
    drawing = read_dxf(save(doc, tmp_path))
    assert not on_layer(drawing, "TITLE")


# --- simplification, extent, large files --------------------------------------


def test_simplify_drops_points_on_a_line_and_keeps_corners() -> None:
    points = [(0.0, 0.0), (1000.0, 0.4), (2000.0, 0.0), (2000.0, 1000.0), (2000.5, 2000.0)]
    assert simplify(points) == [(0.0, 0.0), (2000.0, 0.0), (2000.5, 2000.0)]
    assert simplify(points, tolerance_mm=0.1) == points
    assert simplify([(0.0, 0.0), (1.0, 1.0)]) == [(0.0, 0.0), (1.0, 1.0)]


def test_collinear_polyline_points_are_simplified(tmp_path: Path) -> None:
    doc = new_doc()
    frame(doc)
    doc.modelspace().add_lwpolyline(
        [(0, 0), (1000, 0), (2000, 0), (3000, 0), (3000, 3000)], dxfattribs={"layer": "W"}
    )
    (line,) = on_layer(read_dxf(save(doc, tmp_path)), "W")
    assert line.points == ((0.0, 0.0), (3000.0, 0.0), (3000.0, 3000.0))


def test_zero_length_pieces_are_dropped(tmp_path: Path) -> None:
    doc = new_doc()
    frame(doc)
    msp = doc.modelspace()
    msp.add_line((500, 500), (500, 500), dxfattribs={"layer": "Z"})
    msp.add_lwpolyline([(0, 0), (0, 0)], dxfattribs={"layer": "Z"})
    msp.add_lwpolyline([(0, 0), (0, 0), (1000, 0)], dxfattribs={"layer": "Y"})
    drawing = read_dxf(save(doc, tmp_path))
    assert not on_layer(drawing, "Z")
    assert on_layer(drawing, "Y")[0].points == ((0.0, 0.0), (1000.0, 0.0))


def test_extent(tmp_path: Path) -> None:
    doc = new_doc()
    frame(doc)
    doc.modelspace().add_text("N", dxfattribs={"insert": (-500, 9500), "height": 100})
    drawing = read_dxf(save(doc, tmp_path))
    assert drawing.extent is not None
    assert drawing.extent.min == (-500, 0) and drawing.extent.max == (12000, 9500)
    assert drawing.extent.width_mm == 12500


def test_empty_drawing_has_no_extent_and_no_units_warning(tmp_path: Path) -> None:
    drawing = read_dxf(save(new_doc(), tmp_path))
    assert drawing.extent is None and drawing.polylines == () and drawing.warnings == ()
    assert [layer.name for layer in drawing.layers] == ["0", "Defpoints"]


def test_large_file_warning(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dxf_import, "LARGE_FILE_ENTITY_COUNT", 5)
    doc = new_doc()
    frame(doc)
    for i in range(5):
        doc.modelspace().add_line((0, i * 100), (1000, i * 100))
    drawing = read_dxf(save(doc, tmp_path))
    assert drawing.entity_count == 6
    assert drawing.warnings == (
        "Large drawing: 6 entities (more than 5); geometry was simplified and may be slow to show",
    )


def test_deep_block_nesting_is_cut_off(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dxf_import, "MAX_BLOCK_DEPTH", 2)
    doc = new_doc()
    frame(doc)
    doc.blocks.new("L3").add_line((0, 0), (100, 0), dxfattribs={"layer": "DEEP"})
    doc.blocks.new("L2").add_blockref("L3", (0, 0))
    doc.blocks.new("L1").add_blockref("L2", (0, 0))
    doc.modelspace().add_blockref("L1", (0, 0))
    drawing = read_dxf(save(doc, tmp_path))
    assert not on_layer(drawing, "DEEP")
    assert "nested deeper than 2 levels were skipped" in drawing.warnings[0]


# --- hand-written file and errors ----------------------------------------------

R12_TEXT = "\n".join(
    [
        "0", "SECTION", "2", "ENTITIES",
        "0", "LINE", "8", "WALLS", "10", "0.0", "20", "0.0", "30", "0.0",
        "11", "15.0", "21", "0.0", "31", "0.0",
        "0", "LINE", "8", "WALLS", "10", "15.0", "20", "0.0", "30", "0.0",
        "11", "15.0", "21", "10.0", "31", "0.0",
        "0", "ENDSEC", "0", "EOF", "",
    ]
)  # fmt: skip


def test_hand_written_r12_file(tmp_path: Path) -> None:
    path = tmp_path / "old.DXF"
    path.write_text(R12_TEXT, encoding="ascii")
    with pytest.raises(DxfImportError, match="drawing units unknown"):  # R12 has no $INSUNITS
        read_dxf(path)
    drawing = read_dxf(path, units="m")
    assert [line.points for line in drawing.polylines] == [
        ((0.0, 0.0), (15000.0, 0.0)),
        ((15000.0, 0.0), (15000.0, 10000.0)),
    ]
    assert [(layer.name, layer.entity_count) for layer in drawing.layers if layer.entity_count] == [
        ("WALLS", 2)
    ]
    assert drawing.warnings == ()


def test_dwg_extension_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "plan.dwg"
    path.write_bytes(b"AC1032" + b"\0" * 100)
    with pytest.raises(DxfImportError) as error:
        read_dxf(path)
    assert str(error.value) == (
        "plan.dwg is a DWG file: DWG is not supported yet; use Save As DXF in AutoCAD"
    )


def test_dwg_renamed_to_dxf_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "plan.dxf"
    path.write_bytes(b"AC1027" + b"\0" * 100)
    with pytest.raises(DxfImportError, match="is a DWG file"):
        read_dxf(path)


def test_other_extensions_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "plan.pdf"
    path.write_bytes(b"%PDF-1.7")
    with pytest.raises(DxfImportError, match=r"only .dxf files can be imported"):
        read_dxf(path)


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(DxfImportError, match=r"nothere.dxf was not found"):
        read_dxf(tmp_path / "nothere.dxf")


def test_empty_file(tmp_path: Path) -> None:
    path = tmp_path / "empty.dxf"
    path.write_bytes(b"")
    with pytest.raises(DxfImportError, match=r"empty.dxf is empty"):
        read_dxf(path)


def test_text_file_is_not_a_dxf(tmp_path: Path) -> None:
    path = tmp_path / "notes.dxf"
    path.write_text("Shopping list\nmilk\neggs\n", encoding="utf-8")
    with pytest.raises(DxfImportError, match=r"notes.dxf is not a readable DXF file"):
        read_dxf(path)


def damaged(tmp_path: Path, bad_value: str) -> Path:
    """The R12 file without EOF, with the y of the second line's end replaced."""
    lines = R12_TEXT.split("\n")
    lines = lines[: lines.index("ENDSEC") + 1]
    lines[lines.index("10.0")] = bad_value
    path = tmp_path / "cut.dxf"
    path.write_text("\n".join(lines), encoding="ascii")
    return path


def test_damaged_file_is_recovered_with_a_warning(tmp_path: Path) -> None:
    drawing = read_dxf(damaged(tmp_path, "10.0mm"), units="m")
    assert [line.points for line in drawing.polylines] == [
        ((0.0, 0.0), (15000.0, 0.0)),
        ((15000.0, 0.0), (15000.0, 10000.0)),
    ]
    assert drawing.warnings == (
        "cut.dxf is damaged: 3 problems were repaired while reading; check the underlay "
        "against the original drawing",
    )


def test_unrecoverable_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(DxfImportError, match=r"cut.dxf is not a readable DXF file"):
        read_dxf(damaged(tmp_path, "ten"), units="m")


def test_result_is_display_data_only(tmp_path: Path) -> None:
    """The underlay holds no project model types, so it cannot reach analysis."""
    doc = new_doc()
    frame(doc)
    drawing = read_dxf(save(doc, tmp_path))
    assert dataclasses.is_dataclass(drawing)
    modules = {
        type(value).__module__
        for field in dataclasses.fields(drawing)
        for value in [getattr(drawing, field.name)]
    }
    assert not any(module.startswith("engine.model") for module in modules)
    with pytest.raises(dataclasses.FrozenInstanceError):
        drawing.units = "m"  # type: ignore[misc]
