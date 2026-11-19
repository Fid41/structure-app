"""The child process that parses a DXF for import (spec 11 steps 2a-2 and 2b).

It only parses: it gets a path and the units, reads the file once with ezdxf (the slow,
units-independent ~94 %), then processes it in the units it is given and sends the result
back. It keeps the read drawing and waits for more orders, so choosing or changing the
units never reads the file again (founder). It never touches the session or the project
(this module imports only the parser; a test checks that).

Results pipe (child → engine):
    ("progress", phase, entities)
    ("done", ParsedDrawing) | ("needs_units",) | ("failed", message)
Commands pipe (engine → child):
    ("units", "mm" | "cm" | "m")   process again in these units
    ("stop",) or a closed pipe     exit
"""

from multiprocessing.connection import Connection
from pathlib import Path

from engine.io.dxf_import import DxfUnits, ReadPhase, open_dxf
from engine.io.errors import DxfImportError
from engine.io.process_memory import peak_memory_bytes
from engine.io.underlay_inspect import hash_file, parse_opened


def child_main(
    path_text: str, units: DxfUnits | None, results: Connection, commands: Connection
) -> None:
    """Entry point of the spawned child process."""
    path = Path(path_text)

    def progress(phase: ReadPhase, entities: int) -> None:
        results.send(("progress", phase, entities))

    try:
        try:
            opened = open_dxf(path, progress)
            sha256 = hash_file(path)
        except Exception as error:
            results.send(_failure(path, error))
            return
        # None: use the file's units (marked as from the file); asked for when it has none.
        wanted = units
        while True:
            if wanted is None and opened.file_units is None:
                results.send(("needs_units",))
            else:
                try:
                    parsed = parse_opened(opened, wanted, sha256, progress, peak_memory_bytes)
                except MemoryError as error:
                    results.send(_failure(path, error))
                    return  # the drawing cannot be processed here at all
                except Exception as error:
                    results.send(_failure(path, error))  # e.g. units the drawing cannot use
                else:
                    results.send(("done", parsed))
            try:
                command = commands.recv()
            except (EOFError, OSError):
                return
            if not isinstance(command, tuple) or command[:1] != ("units",):
                return
            wanted = command[1]
    finally:
        results.close()


def _failure(path: Path, error: BaseException) -> tuple[object, ...]:
    if isinstance(error, DxfImportError):
        return ("failed", str(error))
    if isinstance(error, MemoryError):
        return (
            "failed",
            f"{path.name} could not be read: the drawing reader ran out of memory; purge"
            " unneeded layers or blocks in the DXF and try again",
        )
    return ("failed", f"{path.name} could not be read ({type(error).__name__}: {error})")
