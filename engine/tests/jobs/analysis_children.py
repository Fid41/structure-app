"""Stand-in analysis children for the job tests (spec 17 step 2b-2).

Spawned children import this module by name, so it stays small and module-level.
"""

import os
import time
from multiprocessing.connection import Connection

HOLD_s = 60.0


def held_child(project_json: str, out: Connection) -> None:
    """Reports progress, then waits (until killed)."""
    out.send(("progress", 0, 2, "Analysing L1 (1/1)"))
    time.sleep(HOLD_s)


def crashing_child(project_json: str, out: Connection) -> None:
    os._exit(3)


def failing_child(project_json: str, out: Connection) -> None:
    out.send(("failed", "B1: end at N2 is not supported by a column, wall or beam"))
    out.close()
