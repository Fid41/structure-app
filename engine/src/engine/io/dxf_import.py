"""Read a DXF drawing as display geometry for a trace-over underlay (spec 11 step 1).

The result is reference geometry only: polylines and texts in mm in the drawing's
own frame (base point and rotation are applied when the underlay is placed, spec 11
step 2). Nothing here becomes structure, and no project model type is produced.

Arcs and circles are cut into straight pieces; INSERT blocks and DIMENSIONs are
exploded; polylines are simplified for display. Tolerances are display choices
(founder, unit 3.9), not engineering values.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from ezdxf import recover
from ezdxf.document import Drawing
from ezdxf.entities.dxfgfx import DXFGraphic
from ezdxf.entities.insert import Insert
from ezdxf.lldxf.const import DXFError
from ezdxf.math import OCS, Vec3, bulge_center

from engine.io.errors import DxfImportError, DxfUnitsUnknownError

type DxfUnits = Literal["mm", "cm", "m"]
type ReadPhase = Literal["reading", "processing"]
# Called with the phase and the entities processed so far; it may raise to cancel the read.
type Progress = Callable[[ReadPhase, int], None]
type Point = tuple[float, float]

MM_PER_DXF_UNIT: dict[DxfUnits, float] = {"mm": 1.0, "cm": 10.0, "m": 1000.0}
# $INSUNITS header codes (DXF reference): 4 millimetres, 5 centimetres, 6 metres.
INSUNITS_CODES: dict[int, DxfUnits] = {4: "mm", 5: "cm", 6: "m"}

SIMPLIFY_TOLERANCE_mm = 1.0
"""Ramer-Douglas-Peucker tolerance for display polylines (founder)."""
ARC_CHORD_TOLERANCE_mm = 2.0
"""Largest gap between an arc and its straight pieces (founder)."""
ARC_MIN_SEGMENTS_PER_CIRCLE = 8
ARC_MAX_SEGMENTS_PER_CIRCLE = 64
"""Pieces per full circle are clamped to 8-64; an arc gets its share of the sweep."""
LARGE_FILE_ENTITY_COUNT = 200_000
"""Above this many drawn entities the import warns (spec 11 §2)."""
MAX_BLOCK_DEPTH = 16
"""Deeper block nesting is skipped (guards against blocks that contain themselves)."""
PLAUSIBLE_WIDTH_MIN_mm = 2_000.0
PLAUSIBLE_WIDTH_MAX_mm = 1_000_000.0
"""A building drawing outside 2 m - 1 km wide probably has the wrong units (founder)."""
TYPICAL_WIDTH_mm = 30_000.0
PROGRESS_EVERY_ENTITIES = 500
"""How often the progress callback hears from the entity walk (and can cancel it)."""
"""Width used to pick the most likely unit for the sanity warning."""

_DWG_MAGIC = b"AC10"
_BINARY_DXF_MAGIC = b"AutoCAD Binary DXF"
_CURVE_TYPES = frozenset({"ELLIPSE", "SPLINE"})


@dataclass(frozen=True)
class DxfLayer:
    """A layer of the drawing; `visible_in_file` is false when it is off or frozen."""

    name: str
    entity_count: int
    visible_in_file: bool


@dataclass(frozen=True)
class DxfPolyline:
    """A simplified display polyline in mm (drawing frame)."""

    layer: str
    points: tuple[Point, ...]
    closed: bool


@dataclass(frozen=True)
class DxfText:
    """A single-line display text in mm (drawing frame); rotation anticlockwise."""

    layer: str
    insert: Point
    height_mm: float
    rotation_deg: float
    text: str


@dataclass(frozen=True)
class DxfExtent:
    min: Point
    max: Point

    @property
    def width_mm(self) -> float:
        """The larger plan side."""
        return max(self.max[0] - self.min[0], self.max[1] - self.min[1])


@dataclass(frozen=True)
class DxfDrawing:
    file_name: str
    units: DxfUnits
    units_from_file: bool
    mm_per_unit: float
    layers: tuple[DxfLayer, ...]
    polylines: tuple[DxfPolyline, ...]
    texts: tuple[DxfText, ...]
    extent: DxfExtent | None
    entity_count: int
    skipped: tuple[tuple[str, int], ...]
    warnings: tuple[str, ...]
    units_warning: str | None = None  # shown beside the units choice (spec 11 step 2b)


@dataclass(frozen=True)
class OpenedDxf:
    """A DXF read by ezdxf (the slow, units-independent part), ready to process in any
    units without reading the file again (spec 11 step 2b)."""

    path: Path
    doc: Drawing
    auditor_errors: int

    @property
    def file_units(self) -> DxfUnits | None:
        """The units the file says ($INSUNITS 4/5/6), None when it does not say."""
        return INSUNITS_CODES.get(int(self.doc.header.get("$INSUNITS", 0)))


def read_dxf(
    path: Path, units: DxfUnits | None = None, progress: Progress | None = None
) -> DxfDrawing:
    """Read `path` (model space only); `units` overrides the file's $INSUNITS.

    `progress` is told the phase and the entity count every `PROGRESS_EVERY_ENTITIES`
    entities; an exception it raises stops the read (cancel). ezdxf's own file read cannot
    be interrupted, so a cancel during "reading" takes effect when that read returns.
    """
    return process_dxf(open_dxf(path, progress), units, progress)


def open_dxf(path: Path, progress: Progress | None = None) -> OpenedDxf:
    """ezdxf's read of the file: ~94 % of the time of a parse."""
    (progress or _no_progress)("reading", 0)
    doc, auditor_errors = _open(path)
    return OpenedDxf(path, doc, auditor_errors)


def process_dxf(
    opened: OpenedDxf, units: DxfUnits | None = None, progress: Progress | None = None
) -> DxfDrawing:
    """The units-dependent part: explode, convert to mm, simplify. Can run again with
    other units on the same `opened` drawing."""
    report = progress or _no_progress
    path, doc, auditor_errors = opened.path, opened.doc, opened.auditor_errors
    chosen, from_file = _units(doc, units, path.name)
    report("processing", 0)
    reader = _Reader(doc, MM_PER_DXF_UNIT[chosen], report)
    reader.walk(doc.modelspace(), inherited_layer=None, nesting=0)
    report("processing", reader.entity_count)

    polylines = tuple(reader.polylines)
    texts = tuple(reader.texts)
    extent = _extent(polylines, texts)
    warnings: list[str] = []
    if auditor_errors:
        warnings.append(
            f"{path.name} is damaged: {auditor_errors} problems were repaired while "
            "reading; check the underlay against the original drawing"
        )
    if reader.entity_count > LARGE_FILE_ENTITY_COUNT:
        warnings.append(
            f"Large drawing: {reader.entity_count} entities (more than "
            f"{LARGE_FILE_ENTITY_COUNT}); geometry was simplified and may be slow to show"
        )
    if reader.too_deep:
        warnings.append(
            f"{reader.too_deep} blocks nested deeper than {MAX_BLOCK_DEPTH} levels were skipped"
        )
    sanity = None if extent is None else units_warning(extent.width_mm, chosen)

    return DxfDrawing(
        file_name=path.name,
        units=chosen,
        units_from_file=from_file,
        mm_per_unit=MM_PER_DXF_UNIT[chosen],
        layers=_layers(doc, polylines, texts),
        polylines=polylines,
        texts=texts,
        extent=extent,
        entity_count=reader.entity_count,
        skipped=tuple(sorted(reader.skipped.items())),
        warnings=tuple(warnings),
        units_warning=sanity,
    )


def units_warning(width_mm: float, units: DxfUnits) -> str | None:
    """A warning when the drawing width is implausible for a building, else None."""
    if PLAUSIBLE_WIDTH_MIN_mm <= width_mm <= PLAUSIBLE_WIDTH_MAX_mm:
        return None
    text = f"Drawing is {_width_text(width_mm)} wide — are the units right?"
    raw = width_mm / MM_PER_DXF_UNIT[units]
    candidates = [
        (abs(math.log(raw * factor / TYPICAL_WIDTH_mm)), unit)
        for unit, factor in MM_PER_DXF_UNIT.items()
        if unit != units and PLAUSIBLE_WIDTH_MIN_mm <= raw * factor <= PLAUSIBLE_WIDTH_MAX_mm
    ]
    if candidates and raw > 0:
        likely = min(candidates)[1]
        text += f" It looks like {likely}: choose {likely} as the drawing units."
    return text


def segments_for_arc(radius_mm: float, sweep_rad: float) -> int:
    """Straight pieces for an arc: chord tolerance, 8-64 per full circle, scaled by sweep."""
    if radius_mm > ARC_CHORD_TOLERANCE_mm:
        step = 2.0 * math.acos(1.0 - ARC_CHORD_TOLERANCE_mm / radius_mm)
        full = math.ceil(2.0 * math.pi / step)
    else:
        full = ARC_MIN_SEGMENTS_PER_CIRCLE
    full = min(max(full, ARC_MIN_SEGMENTS_PER_CIRCLE), ARC_MAX_SEGMENTS_PER_CIRCLE)
    return max(1, math.ceil(full * abs(sweep_rad) / (2.0 * math.pi) - 1e-9))


def simplify(points: list[Point], tolerance_mm: float = SIMPLIFY_TOLERANCE_mm) -> list[Point]:
    """Ramer-Douglas-Peucker on an open chain; ends always kept."""
    if len(points) < 3:
        return list(points)
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        worst, worst_index = 0.0, -1
        for index in range(first + 1, last):
            gap = _distance_to_segment(points[index], points[first], points[last])
            if gap > worst:
                worst, worst_index = gap, index
        if worst > tolerance_mm:
            keep[worst_index] = True
            stack.extend(((first, worst_index), (worst_index, last)))
    return [p for p, kept in zip(points, keep, strict=True) if kept]


def _no_progress(phase: ReadPhase, entities: int) -> None:
    return None


def check_dxf_path(path: Path) -> None:
    """The quick checks done before any parsing: extension, DWG, missing, empty."""
    if path.suffix.lower() == ".dwg":
        raise DxfImportError(_dwg_message(path))
    if path.suffix.lower() != ".dxf":
        raise DxfImportError(f"{path.name}: only .dxf files can be imported")
    if not path.is_file():
        raise DxfImportError(f"{path.name} was not found")
    with path.open("rb") as file:
        head = file.read(len(_BINARY_DXF_MAGIC))
    if not head:
        raise DxfImportError(f"{path.name} is empty")
    if head.startswith(_DWG_MAGIC):
        raise DxfImportError(_dwg_message(path))


def _open(path: Path) -> tuple[Drawing, int]:
    check_dxf_path(path)
    try:
        doc, auditor = recover.readfile(path)
    except (DXFError, UnicodeDecodeError, ValueError, OSError) as error:
        raise DxfImportError(f"{path.name} is not a readable DXF file ({error})") from error
    return doc, len(auditor.errors)


def _dwg_message(path: Path) -> str:
    return f"{path.name} is a DWG file: DWG is not supported yet; use Save As DXF in AutoCAD"


def _units(doc: Drawing, units: DxfUnits | None, file_name: str) -> tuple[DxfUnits, bool]:
    if units is not None:
        if units not in MM_PER_DXF_UNIT:
            raise DxfImportError(f"unknown drawing units {units!r}: choose mm, cm or m")
        return units, False
    code = doc.header.get("$INSUNITS", 0)
    found = INSUNITS_CODES.get(int(code))
    if found is None:
        raise DxfUnitsUnknownError(f"{file_name}: drawing units unknown: choose mm, cm or m")
    return found, True


class _Reader:
    """Walks entities, exploding blocks, and collects display geometry in mm."""

    def __init__(self, doc: Drawing, scale: float, report: Progress) -> None:
        self._doc = doc
        self._scale = scale
        self._report = report
        self.polylines: list[DxfPolyline] = []
        self.texts: list[DxfText] = []
        self.skipped: Counter[str] = Counter()
        self.entity_count = 0
        self.too_deep = 0

    def walk(self, entities: Iterable[Any], inherited_layer: str | None, nesting: int) -> None:
        for entity in entities:
            if not isinstance(entity, DXFGraphic):
                continue
            layer = self._layer(entity, inherited_layer)
            kind = entity.dxftype()
            if kind == "INSERT":
                assert isinstance(entity, Insert)
                self._insert(entity, layer, nesting)
            elif kind == "DIMENSION":
                self._explode(entity, layer, nesting)
            else:
                self._primitive(entity, kind, layer)

    def _insert(self, insert: Insert, layer: str, nesting: int) -> None:
        if nesting >= MAX_BLOCK_DEPTH:
            self.too_deep += 1
            return
        for attrib in insert.attribs:
            self._primitive(attrib, "ATTRIB", self._layer(attrib, layer))
        for copy in insert.multi_insert():
            self._explode(copy, layer, nesting)

    def _explode(self, entity: Any, layer: str, nesting: int) -> None:
        if nesting >= MAX_BLOCK_DEPTH:
            self.too_deep += 1
            return
        try:
            children = list(entity.virtual_entities())
        except (DXFError, ValueError, ArithmeticError, RecursionError):
            self.skipped[entity.dxftype()] += 1
            return
        self.walk(children, layer, nesting + 1)

    def _primitive(self, entity: Any, kind: str, layer: str) -> None:
        handler = _PRIMITIVES.get(kind)
        if handler is None and kind not in _CURVE_TYPES:
            self.skipped[kind] += 1
            return
        if kind == "POLYLINE" and not (entity.is_2d_polyline or entity.is_3d_polyline):
            self.skipped["POLYLINE (mesh)"] += 1
            return
        self.entity_count += 1
        if self.entity_count % PROGRESS_EVERY_ENTITIES == 0:
            self._report("processing", self.entity_count)
        if kind in _CURVE_TYPES:
            tolerance = ARC_CHORD_TOLERANCE_mm / self._scale
            self._add(layer, [(v.x, v.y) for v in entity.flattening(tolerance)], closed=False)
        elif handler is not None:
            handler(self, entity, layer)

    def _layer(self, entity: Any, inherited: str | None) -> str:
        name = str(entity.dxf.get("layer", "0"))
        if inherited is not None and name == "0":
            return inherited
        table_layer = self._doc.layers.get(name) if self._doc.layers.has_entry(name) else None
        return str(table_layer.dxf.name) if table_layer is not None else name

    def _add(self, layer: str, raw: list[Point], closed: bool) -> None:
        points = _dedupe([(x * self._scale, y * self._scale) for x, y in raw])
        if closed and len(points) > 1 and points[0] == points[-1]:
            points.pop()
        if len(points) < 2:
            return
        if closed and len(points) > 2:
            ring = simplify([*points, points[0]])
            points = ring[:-1]
        else:
            points = simplify(points)
        if len(points) < 2:
            return
        self.polylines.append(DxfPolyline(layer, tuple(points), closed and len(points) > 2))

    def _arc_points(
        self, center: Vec3, radius: float, start_rad: float, sweep_rad: float
    ) -> list[Point]:
        count = segments_for_arc(radius * self._scale, sweep_rad)
        return [
            (
                center.x + radius * math.cos(start_rad + sweep_rad * k / count),
                center.y + radius * math.sin(start_rad + sweep_rad * k / count),
            )
            for k in range(count + 1)
        ]

    def _line(self, entity: Any, layer: str) -> None:
        start, end = entity.dxf.start, entity.dxf.end
        self._add(layer, [(start.x, start.y), (end.x, end.y)], closed=False)

    def _circle(self, entity: Any, layer: str) -> None:
        center = Vec3(entity.dxf.center)
        points = self._arc_points(center, float(entity.dxf.radius), 0.0, 2.0 * math.pi)
        self._add(layer, _to_wcs(entity.ocs(), points, center.z)[:-1], closed=True)

    def _arc(self, entity: Any, layer: str) -> None:
        center = Vec3(entity.dxf.center)
        start = math.radians(float(entity.dxf.start_angle))
        sweep = math.radians((float(entity.dxf.end_angle) - float(entity.dxf.start_angle)) % 360.0)
        points = self._arc_points(center, float(entity.dxf.radius), start, sweep or 2.0 * math.pi)
        self._add(layer, _to_wcs(entity.ocs(), points, center.z), closed=False)

    def _lwpolyline(self, entity: Any, layer: str) -> None:
        vertices = [(x, y, b) for x, y, b in entity.get_points("xyb")]
        points = self._bulged(vertices, bool(entity.closed))
        elevation = float(entity.dxf.get("elevation", 0.0))
        self._add(layer, _to_wcs(entity.ocs(), points, elevation), closed=bool(entity.closed))

    def _polyline(self, entity: Any, layer: str) -> None:
        closed = bool(entity.is_closed)
        if entity.is_2d_polyline:
            vertices = [
                (v.dxf.location.x, v.dxf.location.y, float(v.dxf.get("bulge", 0.0)))
                for v in entity.vertices
            ]
            elevation = float(Vec3(entity.dxf.get("elevation", (0, 0, 0))).z)
            points = _to_wcs(entity.ocs(), self._bulged(vertices, closed), elevation)
            self._add(layer, points, closed=closed)
        else:
            self._add(layer, [(p.x, p.y) for p in entity.points()], closed=closed)

    def _bulged(self, vertices: list[tuple[float, float, float]], closed: bool) -> list[Point]:
        points: list[Point] = []
        pairs = len(vertices) if closed else len(vertices) - 1
        for index in range(max(pairs, 0)):
            x0, y0, bulge = vertices[index]
            x1, y1, _ = vertices[(index + 1) % len(vertices)]
            if abs(bulge) < 1e-12 or (x0, y0) == (x1, y1):
                points.extend([(x0, y0), (x1, y1)])
                continue
            center = Vec3(bulge_center((x0, y0), (x1, y1), bulge))
            radius = math.hypot(x0 - center.x, y0 - center.y)
            start = math.atan2(y0 - center.y, x0 - center.x)
            points.extend(self._arc_points(center, radius, start, 4.0 * math.atan(bulge)))
        if not points and vertices:
            points = [(vertices[0][0], vertices[0][1])]
        return points

    def _text(self, entity: Any, layer: str) -> None:
        insert = entity.ocs().to_wcs(Vec3(entity.dxf.insert))
        self._add_text(
            layer,
            insert,
            float(entity.dxf.get("height", 0.0)) * self._scale,
            entity.dxf.get("rotation", 0.0),
            entity.plain_text(),
        )

    def _mtext(self, entity: Any, layer: str) -> None:
        self._add_text(
            layer,
            Vec3(entity.dxf.insert),
            float(entity.dxf.get("char_height", 0.0)) * self._scale,
            entity.get_rotation(),
            entity.plain_text(split=False),
        )

    def _add_text(
        self, layer: str, insert: Vec3, height_mm: float, rotation: float, text: str
    ) -> None:
        text = " ".join(str(text).split())
        if not text:
            return
        self.texts.append(
            DxfText(
                layer=layer,
                insert=(insert.x * self._scale, insert.y * self._scale),
                height_mm=height_mm,
                rotation_deg=float(rotation) % 360.0,
                text=text,
            )
        )


_PRIMITIVES: dict[str, Any] = {
    "LINE": _Reader._line,
    "CIRCLE": _Reader._circle,
    "ARC": _Reader._arc,
    "LWPOLYLINE": _Reader._lwpolyline,
    "POLYLINE": _Reader._polyline,
    "TEXT": _Reader._text,
    "ATTRIB": _Reader._text,
    "MTEXT": _Reader._mtext,
}


def _to_wcs(ocs: OCS, points: list[Point], elevation: float) -> list[Point]:
    if not ocs.transform:
        return points
    return [(p.x, p.y) for p in ocs.points_to_wcs(Vec3(x, y, elevation) for x, y in points)]


def _dedupe(points: list[Point]) -> list[Point]:
    out: list[Point] = []
    for point in points:
        if not out or math.dist(out[-1], point) > 1e-9:
            out.append(point)
    return out


def _distance_to_segment(point: Point, start: Point, end: Point) -> float:
    dx, dy = end[0] - start[0], end[1] - start[1]
    length2 = dx * dx + dy * dy
    if length2 == 0.0:
        return math.dist(point, start)
    t = ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / length2
    t = max(0.0, min(1.0, t))
    return math.dist(point, (start[0] + t * dx, start[1] + t * dy))


def _extent(polylines: Iterable[DxfPolyline], texts: Iterable[DxfText]) -> DxfExtent | None:
    points: Iterator[Point] = (p for line in polylines for p in line.points)
    xs: list[float] = []
    ys: list[float] = []
    for x, y in points:
        xs.append(x)
        ys.append(y)
    for text in texts:
        xs.append(text.insert[0])
        ys.append(text.insert[1])
    if not xs:
        return None
    return DxfExtent((min(xs), min(ys)), (max(xs), max(ys)))


def _layers(
    doc: Drawing, polylines: Iterable[DxfPolyline], texts: Iterable[DxfText]
) -> tuple[DxfLayer, ...]:
    counts: Counter[str] = Counter(line.layer for line in polylines)
    counts.update(text.layer for text in texts)
    visible: dict[str, bool] = {}
    for layer in doc.layers:
        visible[str(layer.dxf.name)] = not (layer.is_off() or layer.is_frozen())
    for name in counts:
        visible.setdefault(name, True)
    return tuple(
        DxfLayer(name, counts.get(name, 0), visible[name])
        for name in sorted(visible, key=lambda n: (n.casefold(), n))
    )


def _width_text(width_mm: float) -> str:
    if width_mm >= 10_000:
        return f"{width_mm / 1000:.0f} m"
    return f"{width_mm:.0f} mm"
