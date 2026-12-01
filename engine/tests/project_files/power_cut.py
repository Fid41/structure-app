"""Simulated power cut while the project store writes a file (test helper).

The patch fails only the write of the file under test. Every other write (for example the
autosave thread of a session another test left open) runs the real code: a module-wide patch
let such a thread hit the power cut, and pytest then failed whichever test was running
(the intermittent `test_crash_mid_overwrite_leaves_the_old_file_intact`, unit 3.6).
"""

import os
import sqlite3
from pathlib import Path

import pytest

from engine.io import project_store
from engine.model.project import Project


def _same(first: str, second: Path) -> bool:
    return os.path.normcase(Path(first).resolve()) == os.path.normcase(second.resolve())


def power_cut_while_writing(monkeypatch: pytest.MonkeyPatch, path: Path) -> None:
    """Writing `path` (through its temp file) completes, then the power goes."""
    real_write = project_store._write
    temp = path.with_name(path.name + ".tmp")

    def write(
        conn: sqlite3.Connection,
        project: Project,
        geometry: project_store.Geometry,
        traces: project_store.Traces,
    ) -> None:
        real_write(conn, project, geometry, traces)
        files = [row[2] for row in conn.execute("PRAGMA database_list")]
        if any(_same(f, temp) or _same(f, path) for f in files if f):
            raise KeyboardInterrupt("power cut")

    monkeypatch.setattr(project_store, "_write", write)
