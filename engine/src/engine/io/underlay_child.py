"""The child process that parses a DXF for import (spec 11 step 2a-2).

It only parses: it gets a path and the units, and sends progress and one result back
through a pipe. It never touches the session or the project (this module imports only the
parser; a test checks that). Messages:

    ("progress", phase, entities)
    ("done", ParsedDrawing) | ("needs_units",) | ("failed", message)
"""

from multiprocessing.connection import Connection
from pathlib import Path

from engine.io.dxf_import import DxfUnits, ReadPhase
from engine.io.errors import DxfImportError, DxfUnitsUnknownError
from engine.io.underlay_inspect import parse_for_import


def child_main(path_text: str, units: DxfUnits | None, conn: Connection) -> None:
    """Entry point of the spawned child process."""
    path = Path(path_text)

    def progress(phase: ReadPhase, entities: int) -> None:
        conn.send(("progress", phase, entities))

    try:
        result: tuple[object, ...] = ("done", parse_for_import(path, units, progress))
    except DxfUnitsUnknownError:
        result = ("needs_units",)
    except DxfImportError as error:
        result = ("failed", str(error))
    except MemoryError:
        result = (
            "failed",
            f"{path.name} could not be read: the drawing reader ran out of memory;"
            " purge unneeded layers or blocks in the DXF and try again",
        )
    except Exception as error:
        result = ("failed", f"{path.name} could not be read ({type(error).__name__}: {error})")
    try:
        conn.send(result)
    finally:
        conn.close()
