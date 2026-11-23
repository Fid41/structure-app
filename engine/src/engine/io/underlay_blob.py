"""Underlay display geometry as stored in the project file (spec 11 step 2).

A zlib-compressed JSON document, written once at import and sent to the UI as it is
(decompressed): coordinates are whole multiples of `GEOMETRY_SCALE_mm` (0.1 mm, display
only) in the drawing's own frame; the engine's underlay transform maps them to world mm.

    {"format": 1, "scale_mm": 0.1, "layers": ["A-WALL", ...],
     "polylines": [[layer_index, closed 0|1, x0, y0, x1, y1, ...], ...],
     "texts": [[layer_index, x, y, height, rotation_deg, "text"], ...],
     "centres": [[layer_index, cx, cy, min_x, min_y, max_x, max_y], ...]}

`centres` (step 3b): snap centres of small closed shapes (`underlay_centres`). Drawings
imported before it have none (the field is missing; the UI reads it as empty).
"""

import json
import zlib

from engine.io.dxf_import import DxfDrawing
from engine.io.errors import ProjectFileError
from engine.io.underlay_centres import shape_centres

GEOMETRY_FORMAT = 1
GEOMETRY_SCALE_mm = 0.1
ROTATION_DECIMALS = 3
_COMPRESSION_LEVEL = 6


def encode_geometry(drawing: DxfDrawing) -> bytes:
    layers = [layer.name for layer in drawing.layers]
    index = {name: i for i, name in enumerate(layers)}
    polylines = [
        [index[line.layer], int(line.closed), *(_q(v) for point in line.points for v in point)]
        for line in drawing.polylines
    ]
    texts = [
        [
            index[text.layer],
            _q(text.insert[0]),
            _q(text.insert[1]),
            _q(text.height_mm),
            round(text.rotation_deg, ROTATION_DECIMALS),
            text.text,
        ]
        for text in drawing.texts
    ]
    centres = [
        [index[c.layer], *(_q(v) for v in c.centre), *(_q(v) for v in c.box)]
        for c in shape_centres(drawing.polylines)
    ]
    document = {
        "format": GEOMETRY_FORMAT,
        "scale_mm": GEOMETRY_SCALE_mm,
        "layers": layers,
        "polylines": polylines,
        "texts": texts,
        "centres": centres,
    }
    raw = json.dumps(document, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return zlib.compress(raw, _COMPRESSION_LEVEL)


def geometry_json(blob: bytes, drawing_id: str) -> bytes:
    """The stored geometry as JSON bytes, for the UI."""
    try:
        return zlib.decompress(blob)
    except zlib.error as error:
        raise ProjectFileError(f"underlay drawing {drawing_id} is damaged ({error})") from None


def _q(value_mm: float) -> int:
    return round(value_mm / GEOMETRY_SCALE_mm)
