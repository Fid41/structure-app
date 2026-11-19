"""Stand-in child processes for the inspect-job tests (spec 11 step 2a-2).

Spawned children import this module by name, so it stays small and module-level.
"""

import os
import time
from multiprocessing.connection import Connection
from pathlib import Path

from engine.io.dxf_import import DxfUnits
from engine.io.underlay_child import child_main

HOLD_LIMIT_s = 60.0


def release_file(dxf: Path) -> Path:
    """Creating this file lets a `held_child` for `dxf` go on."""
    return dxf.with_name(dxf.name + ".release")


def held_child(path_text: str, units: DxfUnits | None, conn: Connection) -> None:
    """Reports "reading", waits for the release file, then parses for real."""
    conn.send(("progress", "reading", 0))
    release = release_file(Path(path_text))
    end = time.monotonic() + HOLD_LIMIT_s
    while not release.exists() and time.monotonic() < end:
        time.sleep(0.01)
    child_main(path_text, units, conn)


def crashing_child(path_text: str, units: DxfUnits | None, conn: Connection) -> None:
    """Dies hard mid-read, as a crash or an out-of-memory kill would."""
    conn.send(("progress", "reading", 0))
    os._exit(3)


def silent_child(path_text: str, units: DxfUnits | None, conn: Connection) -> None:
    """Ends normally without sending a result."""
    conn.close()
