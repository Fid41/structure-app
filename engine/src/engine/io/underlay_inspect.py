"""DXF files inspected for import (spec 11 step 2).

The import dialog inspects a file first (units, layers, warnings, preview geometry), then
imports that inspection: the file is parsed once. A few recent inspections are kept per
session, reused while the file (path, size, modified time) and the units are the same.

The parse (`parse_for_import`) runs in a child process (`underlay_jobs`); this cache lives
in the engine and has its own lock. `clear` (project closed or another opened) starts a new
generation: a parse that finishes afterwards is not added to the new project's cache.
"""

import hashlib
import threading
from collections import OrderedDict
from dataclasses import dataclass, replace
from pathlib import Path

from engine.io.dxf_import import DxfDrawing, DxfUnits, Progress, read_dxf
from engine.io.errors import DxfImportError
from engine.io.underlay_blob import encode_geometry

KEPT_INSPECTIONS = 3
# Above this the project file and every autosave get noticeably bigger (founder).
LARGE_GEOMETRY_bytes = 20_000_000

_Key = tuple[str, int, int, DxfUnits | None]


@dataclass(frozen=True)
class ParsedDrawing:
    """What a parse sends back: the drawing summary (layers, extent, counts, warnings; its
    polylines and texts are left out, they travel compressed in `geometry`)."""

    sha256: str
    drawing: DxfDrawing
    geometry: bytes  # compressed, as stored in the project file
    warnings: tuple[str, ...]  # the drawing's warnings plus the size warning


@dataclass(frozen=True)
class Inspection:
    id: str
    path: Path
    sha256: str
    drawing: DxfDrawing  # summary: polylines and texts are in `geometry`
    geometry: bytes
    warnings: tuple[str, ...]


class UnknownInspectionError(LookupError):
    """The inspection is not (or no longer) held; inspect the file again."""


def parse_for_import(
    path: Path, units: DxfUnits | None, progress: Progress | None = None
) -> ParsedDrawing:
    """Read, hash and encode a DXF. Touches only the file (run in the child process)."""
    drawing = read_dxf(path, units, progress)
    try:
        sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as error:
        raise DxfImportError(f"{path.name} could not be read ({error})") from None
    geometry = encode_geometry(drawing)
    warnings = drawing.warnings
    if len(geometry) > LARGE_GEOMETRY_bytes:
        warnings = (*warnings, large_geometry_warning(len(geometry)))
    summary = replace(drawing, polylines=(), texts=())
    return ParsedDrawing(sha256, summary, geometry, warnings)


class Inspections:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._held: OrderedDict[str, Inspection] = OrderedDict()
        self._keys: dict[str, _Key] = {}
        self._count = 0
        self._generation = 0

    def cached(self, path: Path, units: DxfUnits | None) -> tuple[Inspection | None, int]:
        """A held inspection of this unchanged file and units, and the current generation."""
        key = _key(path, units)
        with self._lock:
            if key is not None:
                for inspection_id, held_key in self._keys.items():
                    if held_key == key and inspection_id in self._held:
                        self._held.move_to_end(inspection_id)
                        return self._held[inspection_id], self._generation
            return None, self._generation

    def store(
        self, path: Path, units: DxfUnits | None, parsed: ParsedDrawing, generation: int
    ) -> Inspection:
        """Hold a finished parse, unless the project changed since it started."""
        key = _key(path, units)
        with self._lock:
            self._count += 1
            inspection = Inspection(
                f"I{self._count}",
                path,
                parsed.sha256,
                parsed.drawing,
                parsed.geometry,
                parsed.warnings,
            )
            if generation != self._generation:
                return inspection
            self._held[inspection.id] = inspection
            if key is not None:
                self._keys[inspection.id] = key
            while len(self._held) > KEPT_INSPECTIONS:
                dropped, _ = self._held.popitem(last=False)
                self._keys.pop(dropped, None)
        return inspection

    def get(self, inspection_id: str) -> Inspection:
        with self._lock:
            try:
                return self._held[inspection_id]
            except KeyError:
                raise UnknownInspectionError(
                    f"inspection {inspection_id} is no longer held; inspect the file again"
                ) from None

    def clear(self) -> None:
        with self._lock:
            self._held.clear()
            self._keys.clear()
            self._generation += 1


def _key(path: Path, units: DxfUnits | None) -> _Key | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return (str(path.resolve()), stat.st_size, stat.st_mtime_ns, units)


def large_geometry_warning(size_bytes: int) -> str:
    return (
        f"The underlay geometry is {size_bytes / 1e6:.1f} MB compressed (more than"
        f" {LARGE_GEOMETRY_bytes / 1e6:.0f} MB): the project file and every autosave get"
        " bigger; hide or purge unneeded layers in the DXF if you can"
    )
