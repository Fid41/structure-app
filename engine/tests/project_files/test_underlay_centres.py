"""Snap centres of small closed shapes (spec 11 step 3b, founder): closed polylines and
circles under 1200 mm across get their centre, sent with the stored geometry."""

import json
import zlib
from pathlib import Path

import pytest
from ezdxf.filemanagement import new as new_drawing

from engine.io.dxf_import import DxfPolyline, read_dxf
from engine.io.underlay_blob import encode_geometry
from engine.io.underlay_centres import CENTRE_MAX_SIZE_mm, shape_centres


def _square(x: float, y: float, side: float, layer: str = "COL") -> DxfPolyline:
    points = ((x, y), (x + side, y), (x + side, y + side), (x, y + side))
    return DxfPolyline(layer, points, closed=True)


def test_a_230_square_has_its_centre() -> None:
    (c,) = shape_centres([_square(1000, 2000, 230)])
    assert c.layer == "COL"
    assert c.centre == pytest.approx((1115, 2115), abs=1e-9)
    assert c.box == (1000, 2000, 1230, 2230)


def test_l_shape_gets_its_area_centroid_by_hand() -> None:
    # L of a 600 × 200 bar and a 200 × 400 leg: areas 120 000 at (300, 100) and 80 000 at
    # (100, 400) → centroid (220, 220).
    points = ((0, 0), (600, 0), (600, 200), (200, 200), (200, 600), (0, 600))
    (c,) = shape_centres([DxfPolyline("COL", points, closed=True)])
    assert c.centre == pytest.approx((220, 220), abs=1e-9)


def test_the_size_limit_is_the_larger_side() -> None:
    assert CENTRE_MAX_SIZE_mm == 1200
    long_thin = DxfPolyline("W", ((0, 0), (1200, 0), (1200, 100), (0, 100)), closed=True)
    just_under = DxfPolyline("W", ((0, 0), (1199, 0), (1199, 100), (0, 100)), closed=True)
    assert shape_centres([long_thin]) == []
    assert len(shape_centres([just_under])) == 1
    assert shape_centres([_square(0, 0, 1300)]) == []


def test_open_and_flat_shapes_have_no_centre() -> None:
    open_line = DxfPolyline("W", ((0, 0), (230, 0), (230, 230), (0, 230)), closed=False)
    flat = DxfPolyline("W", ((0, 0), (100, 0), (200, 0)), closed=True)
    assert shape_centres([open_line, flat]) == []


def test_circle_and_square_through_the_reader_and_the_stored_geometry(tmp_path: Path) -> None:
    doc = new_drawing("R2010")
    doc.header["$INSUNITS"] = 4  # mm
    msp = doc.modelspace()
    msp.add_lwpolyline(
        [(5000, 5000), (5230, 5000), (5230, 5230), (5000, 5230)],
        close=True,
        dxfattribs={"layer": "A-COLS"},
    )
    msp.add_circle((8000, 3000), 150, dxfattribs={"layer": "A-COLS"})
    msp.add_circle((0, 0), 700, dxfattribs={"layer": "A-COLS"})  # 1400 across: none
    msp.add_line((0, 0), (10000, 0), dxfattribs={"layer": "A-WALL"})
    path = tmp_path / "cols.dxf"
    doc.saveas(path)
    drawing = read_dxf(path)
    centres = shape_centres(drawing.polylines)
    assert [c.centre for c in centres] == [
        pytest.approx((5115, 5115), abs=1e-6),
        pytest.approx((8000, 3000), abs=1e-6),  # flattened circle: exact centre
    ]
    stored = json.loads(zlib.decompress(encode_geometry(drawing)))
    layer = stored["layers"].index("A-COLS")
    # 0.1 mm stored units
    assert stored["centres"] == [
        [layer, 51150, 51150, 50000, 50000, 52300, 52300],
        [layer, 80000, 30000, *stored["centres"][1][3:]],
    ]
    box = stored["centres"][1][3:]
    assert box[0] == pytest.approx(78500, abs=2) and box[2] == pytest.approx(81500, abs=2)


def test_texts_never_give_centres(tmp_path: Path) -> None:
    doc = new_drawing("R2010")
    doc.header["$INSUNITS"] = 4
    doc.modelspace().add_text("C1", dxfattribs={"height": 200, "insert": (100, 100)})
    path = tmp_path / "text.dxf"
    doc.saveas(path)
    stored = json.loads(zlib.decompress(encode_geometry(read_dxf(path))))
    assert stored["centres"] == []
