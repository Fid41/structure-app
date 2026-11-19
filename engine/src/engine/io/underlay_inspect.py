"""DXF files inspected for import (spec 11 step 2).

The import dialog inspects a file first (units, layers, warnings, preview geometry), then
imports that inspection: the file is parsed once. A few recent inspections are kept per
session, reused while the file (path, size, modified time) and the units are the same.
"""

import hashlib
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

from engine.io.dxf_import import DxfDrawing, DxfUnits, read_dxf
from engine.io.errors import DxfImportError
from engine.io.underlay_blob import encode_geometry

KEPT_INSPECTIONS = 3
# Above this the project file and every autosave get noticeably bigger (founder).
LARGE_GEOMETRY_bytes = 20_000_000


@dataclass(frozen=True)
class Inspection:
    id: str
    path: Path
    sha256: str
    drawing: DxfDrawing
    geometry: bytes  # compressed, as stored in the project file
    warnings: tuple[str, ...]  # the drawing's warnings plus the size warning


class UnknownInspectionError(LookupError):
    """The inspection is not (or no longer) held; inspect the file again."""


class Inspections:
    def __init__(self) -> None:
        self._held: OrderedDict[str, Inspection] = OrderedDict()
        self._keys: dict[str, tuple[str, int, int, DxfUnits | None]] = {}
        self._count = 0

    def inspect(self, path: Path, units: DxfUnits | None) -> Inspection:
        try:
            stat = path.stat()
        except OSError:
            stat = None
        if stat is not None:
            key = (str(path.resolve()), stat.st_size, stat.st_mtime_ns, units)
            for inspection_id, held_key in self._keys.items():
                if held_key == key and inspection_id in self._held:
                    self._held.move_to_end(inspection_id)
                    return self._held[inspection_id]
        drawing = read_dxf(path, units)
        try:
            sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError as error:
            raise DxfImportError(f"{path.name} could not be read ({error})") from None
        geometry = encode_geometry(drawing)
        warnings = drawing.warnings
        if len(geometry) > LARGE_GEOMETRY_bytes:
            warnings = (*warnings, large_geometry_warning(len(geometry)))
        self._count += 1
        inspection = Inspection(f"I{self._count}", path, sha256, drawing, geometry, warnings)
        self._held[inspection.id] = inspection
        if stat is not None:
            self._keys[inspection.id] = key
        while len(self._held) > KEPT_INSPECTIONS:
            dropped, _ = self._held.popitem(last=False)
            self._keys.pop(dropped, None)
        return inspection

    def get(self, inspection_id: str) -> Inspection:
        try:
            return self._held[inspection_id]
        except KeyError:
            raise UnknownInspectionError(
                f"inspection {inspection_id} is no longer held; inspect the file again"
            ) from None

    def clear(self) -> None:
        self._held.clear()
        self._keys.clear()


def large_geometry_warning(size_bytes: int) -> str:
    return (
        f"The underlay geometry is {size_bytes / 1e6:.1f} MB compressed (more than"
        f" {LARGE_GEOMETRY_bytes / 1e6:.0f} MB): the project file and every autosave get"
        " bigger; hide or purge unneeded layers in the DXF if you can"
    )
