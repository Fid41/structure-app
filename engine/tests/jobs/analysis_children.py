"""Stand-in analysis children for the job tests (spec 17 step 2b-2).

Spawned children import this module by name, so it stays small and module-level.
"""

import os
import time
from multiprocessing.connection import Connection

HOLD_s = 60.0


def held_child(project_json: str, out: Connection, design: bool = False) -> None:
    """Reports progress, then waits (until killed)."""
    out.send(("progress", 0, 2, "Analysing L1 (1/1)"))
    time.sleep(HOLD_s)


def crashing_child(project_json: str, out: Connection, design: bool = False) -> None:
    os._exit(3)


def failing_child(project_json: str, out: Connection, design: bool = False) -> None:
    out.send(("failed", "B1: end at N2 is not supported by a column, wall or beam"))
    out.close()


def echo_child(out: Connection) -> None:
    """Answers at once: proves a spawned child started."""
    out.send("started")
    out.close()


def progress_child(project_json: str, out: Connection, design: bool = False) -> None:
    """Reports a storey part-way through, then waits until cancelled (the UI progress line)."""
    out.send(("progress", 1, 5, "Analysing L3 (2/4)"))
    time.sleep(HOLD_s)


def crashing_fixes_child(project_json: str, out: Connection, orders: Connection) -> None:
    """A column-fixes child that dies before answering (spec 20 step 2c)."""
    os._exit(3)


def held_fixes_child(project_json: str, out: Connection, orders: Connection) -> None:
    """A column-fixes child that never answers (until killed)."""
    time.sleep(HOLD_s)


def held_notes_child(project_json: str, traces: object, order: object, out: Connection) -> None:
    """A Structural Notes child that reports progress, then waits (until killed)."""
    out.send(("progress", 1, 4, "Laying out pages: B1 – Beam, L1"))
    time.sleep(HOLD_s)
