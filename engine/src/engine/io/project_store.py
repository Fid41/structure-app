"""Project files: one SQLite file per project, extension `.mtsd` (spec 08 §2, decision D5).

The file is always complete and self-contained: journal mode DELETE (no WAL). Every save
is atomic (spec 08 step 2): the whole project goes into a new file beside the old one, which
is flushed to disk and then renamed over it, so a crash mid-write leaves the old file intact.
"""

import json
import os
import sqlite3
import sys
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ValidationError

import engine
from engine.io.errors import ProjectFileError
from engine.io.migrations import MIGRATIONS, Migration, migrate, schema_version
from engine.io.traces import StoredTrace
from engine.model.elements import Column, Element, SoilProfile, Wall
from engine.model.geometry import Grid, Node, Storey
from engine.model.project import Project, ProjectMeta, new_project
from engine.model.settings import ProjectSettings

PROJECT_EXTENSION = ".mtsd"  # Metta Tech Structural Design (founder, D5)
FILE_FORMAT = "mtsd"  # `meta.format`: tells a project file from any other SQLite file

_REPLACE_ATTEMPTS = 5
_REPLACE_RETRY_s = 0.05

_DATA_TABLES = (
    "settings",
    "grids",
    "storeys",
    "nodes",
    "elements",
    "loads",
    "soils",
    "results",
    "overrides",
    "drawing_edits",
    "underlay_drawings",
    "underlays",
)

# Compressed underlay display geometry by drawing id (spec 11 step 2); kept outside the
# model so undo snapshots and model checks never copy it.
Geometry = Mapping[str, bytes]
Traces = Mapping[str, StoredTrace]  # calc traces by element id (spec 17 step 2b)


def create_project(
    path: Path,
    settings: ProjectSettings,
    now: datetime | None = None,
    migrations: Sequence[Migration] = MIGRATIONS,
    *,
    overwrite: bool = False,
) -> Project:
    """Create a new, empty project file at `path` and return the project.

    `path` must not exist unless `overwrite` (the user confirmed replacing it in the native
    Save dialog). The new file replaces the old one atomically, so a crash mid-write leaves
    the old file intact.
    """
    require_project_path(path)
    if path.exists() and not overwrite:
        raise ProjectFileError(f"{path.name} already exists")
    project = new_project(settings, now or datetime.now(UTC))
    _write_file(path, project, migrations, {}, {})
    return project


def open_project(path: Path, migrations: Sequence[Migration] = MIGRATIONS) -> Project:
    """Read the project in `path`, migrating the file first if it is an older version."""
    require_project_path(path)
    if not path.is_file():
        raise ProjectFileError(f"{path.name} was not found")
    with _connect(path, "rw") as conn:
        _require_project_file(conn, path)
        _migrate(conn, path, migrations)
        return _read(conn, path)


def save_project(
    path: Path,
    project: Project,
    now: datetime | None = None,
    migrations: Sequence[Migration] = MIGRATIONS,
    *,
    allow_damaged: bool = False,
    geometry: Geometry | None = None,
    traces: Traces | None = None,
) -> Project:
    """Atomically replace the existing project file `path` with `project`.

    The file must be a readable project file, unless `allow_damaged` (the project was
    recovered from a backup and the damaged file has been kept aside). `geometry` holds
    the display geometry of every underlay drawing in `project`; `traces` the stored calc
    traces by element id (spec 17 step 2b).
    Returns the project as saved: `meta.modified` = now and this engine's version.
    """
    require_project_path(path)
    if not path.is_file():
        raise ProjectFileError(f"{path.name} was not found")
    if not allow_damaged:
        with _connect(path, "ro") as conn:
            _require_project_file(conn, path)
    meta = ProjectMeta(
        created=project.meta.created,
        modified=now or datetime.now(UTC),
        app_version=engine.__version__,
    )
    saved = project.model_copy(update={"meta": meta})
    _write_file(path, saved, migrations, geometry or {}, traces or {})
    return saved


def save_project_as(
    path: Path,
    project: Project,
    now: datetime | None = None,
    migrations: Sequence[Migration] = MIGRATIONS,
    *,
    overwrite: bool = False,
    geometry: Geometry | None = None,
    traces: Traces | None = None,
) -> Project:
    """Write `project` to a new file `path` (Save As), atomically as every save.

    `path` must not exist unless `overwrite` (confirmed in the native Save dialog); the old
    content of an overwritten file is not checked. Returns the project as saved.
    """
    require_project_path(path)
    if path.exists() and not overwrite:
        raise ProjectFileError(f"{path.name} already exists")
    meta = ProjectMeta(
        created=project.meta.created,
        modified=now or datetime.now(UTC),
        app_version=engine.__version__,
    )
    saved = project.model_copy(update={"meta": meta})
    _write_file(path, saved, migrations, geometry or {}, traces or {})
    return saved


def read_underlay_geometry(path: Path) -> dict[str, bytes]:
    """The compressed underlay geometry stored in `path`, by drawing id."""
    require_project_path(path)
    if not path.is_file():
        raise ProjectFileError(f"{path.name} was not found")
    with _connect(path, "ro") as conn:
        _require_project_file(conn, path)
        try:
            rows = conn.execute("SELECT id, geometry FROM underlay_drawings").fetchall()
        except sqlite3.DatabaseError as error:
            raise ProjectFileError(f"{path.name} is damaged or incomplete: {error}") from None
    return {str(id_): bytes(blob) for id_, blob in rows}


def read_traces(path: Path) -> dict[str, StoredTrace]:
    """The calc traces stored in `path`, by element id (none in files before schema 3)."""
    require_project_path(path)
    if not path.is_file():
        raise ProjectFileError(f"{path.name} was not found")
    with _connect(path, "ro") as conn:
        _require_project_file(conn, path)
        if not _has_table(conn, "traces"):
            return {}
        try:
            rows = conn.execute("SELECT element_id, input_hash, trace FROM traces").fetchall()
        except sqlite3.DatabaseError as error:
            raise ProjectFileError(f"{path.name} is damaged or incomplete: {error}") from None
    return {str(e): StoredTrace(str(h), bytes(blob)) for e, h, blob in rows}


def _has_table(conn: sqlite3.Connection, name: str) -> bool:
    found = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,))
    return found.fetchone() is not None


def is_project_file(path: Path) -> bool:
    """True when `path` opens as a project file (used to pick a valid backup)."""
    try:
        open_project(path)
    except ProjectFileError:
        return False
    return True


def _write_file(
    path: Path,
    project: Project,
    migrations: Sequence[Migration],
    geometry: Geometry,
    traces: Traces,
) -> None:
    """Write a complete new file beside `path`, flush it, then rename it over `path`."""
    temp = path.with_name(path.name + ".tmp")
    temp.unlink(missing_ok=True)
    try:
        with _connect(temp, "rwc", name=path.name) as conn:
            migrate(conn, migrations)
            _write(conn, project, geometry, traces)
        _fsync_file(temp)
        _replace(temp, path)
        _fsync_folder(path.parent)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def _replace(temp: Path, path: Path) -> None:
    """Rename `temp` over `path`. On Windows another program (antivirus, indexer, preview)
    holding the file open blocks the rename for a moment, so retry briefly."""
    for attempt in range(_REPLACE_ATTEMPTS):
        try:
            os.replace(temp, path)
            return
        except PermissionError as error:
            if attempt == _REPLACE_ATTEMPTS - 1:
                raise ProjectFileError(f"{path.name} could not be replaced: {error}") from None
            time.sleep(_REPLACE_RETRY_s)
        except OSError as error:
            raise ProjectFileError(f"{path.name} could not be replaced: {error}") from None


def _fsync_file(path: Path) -> None:
    with path.open("rb+") as file:
        os.fsync(file.fileno())


def _fsync_folder(folder: Path) -> None:
    """Make the rename durable. Windows cannot open a folder for fsync (NTFS journals it)."""
    if sys.platform == "win32":
        return
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def require_project_path(path: Path) -> None:
    """Refuse any path that is not a `.mtsd` file (founder: the engine accepts only these)."""
    if path.suffix.lower() != PROJECT_EXTENSION:
        raise ProjectFileError(f"{path.name}: project files must end in {PROJECT_EXTENSION}")


@contextmanager
def _connect(path: Path, mode: str, name: str = "") -> Iterator[sqlite3.Connection]:
    """Autocommit connection (transactions are explicit) in journal mode DELETE.

    `name` is the file named in errors (the project file when writing its temp file).
    """
    name = name or path.name
    uri = f"{path.resolve().as_uri()}?mode={mode}"
    try:
        conn = sqlite3.connect(uri, uri=True, isolation_level=None)
    except sqlite3.Error as error:
        raise ProjectFileError(f"{name} cannot be opened: {error}") from None
    try:
        try:
            conn.execute("PRAGMA journal_mode = DELETE")
            conn.execute("PRAGMA synchronous = FULL")
        except sqlite3.DatabaseError:
            raise ProjectFileError(f"{name} is not a project file") from None
        yield conn
    finally:
        conn.close()


def _require_project_file(conn: sqlite3.Connection, path: Path) -> None:
    try:
        version = _named(path, schema_version, conn)
        row = (
            conn.execute("SELECT value FROM meta WHERE key = 'format'").fetchone()
            if version > 0
            else None
        )
    except sqlite3.DatabaseError:
        raise ProjectFileError(f"{path.name} is not a project file") from None
    if row is None or row[0] != FILE_FORMAT:
        raise ProjectFileError(f"{path.name} is not a project file")


def _migrate(conn: sqlite3.Connection, path: Path, migrations: Sequence[Migration]) -> None:
    _named(path, migrate, conn, migrations)


def _named[**P, R](path: Path, action: Callable[P, R], *args: P.args, **kwargs: P.kwargs) -> R:
    """Run `action`; a `ProjectFileError` it raises gets the file name in front."""
    try:
        return action(*args, **kwargs)
    except ProjectFileError as error:
        raise ProjectFileError(f"{path.name}: {error}") from None


def _json(model: BaseModel) -> str:
    return json.dumps(model.model_dump(mode="json"), sort_keys=True, allow_nan=False)


def _storey_column(element: Element) -> str | None:
    """Storey the element sits on (or starts on); None for foundations."""
    if isinstance(element, Column | Wall):
        return element.storey_from
    return getattr(element, "storey_id", None)


def _write(conn: sqlite3.Connection, project: Project, geometry: Geometry, traces: Traces) -> None:
    missing = [d.id for d in project.underlay_drawings if d.id not in geometry]
    if missing:
        raise ProjectFileError(f"underlay drawing {', '.join(missing)} has no geometry to save")
    rows = conn.executemany
    conn.execute("BEGIN IMMEDIATE")
    try:
        for table in _DATA_TABLES:
            conn.execute(f"DELETE FROM {table}")  # fixed table names only
        meta = project.meta
        rows(
            "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
            [
                ("format", FILE_FORMAT),
                ("app_version", meta.app_version),
                ("created", meta.created.isoformat()),
                ("modified", meta.modified.isoformat()),
            ],
        )
        load_types = json.dumps(list(project.loads.selected_types))
        rows(
            "INSERT INTO settings (key, data) VALUES (?, ?)",
            [
                ("project", _json(project.settings)),
                ("load_types", load_types),
                ("view", _json(project.view)),
                ("title_block", _json(project.title_block)),
                # the wall-load helper's last inputs (spec 14 step 1b); no row when none
                *(
                    [("wall_helper", _json(project.loads.wall_helper_last))]
                    if project.loads.wall_helper_last is not None
                    else []
                ),
            ],
        )
        id_tables: tuple[tuple[str, Sequence[Grid | Storey | Node | SoilProfile]], ...] = (
            ("grids", project.grids),
            ("storeys", project.storeys),
            ("nodes", project.nodes),
            ("soils", project.soils),
        )
        for table, items in id_tables:
            rows(
                f"INSERT INTO {table} (id, position, data) VALUES (?, ?, ?)",
                [(item.id, i, _json(item)) for i, item in enumerate(items)],
            )
        rows(
            "INSERT INTO elements (id, kind, storey_id, position, data) VALUES (?, ?, ?, ?, ?)",
            [
                (e.id, e.kind, _storey_column(e), i, _json(e))
                for i, e in enumerate(project.elements)
            ],
        )
        loads = [("case", c.id, _json(c)) for c in project.loads.cases]
        loads += [(a.kind, a.id, _json(a)) for a in project.loads.applied]
        loads += [("preset", p.id, _json(p)) for p in project.loads.library]
        rows(
            "INSERT INTO loads (kind, id, position, data) VALUES (?, ?, ?, ?)",
            [(kind, id_, i, data) for i, (kind, id_, data) in enumerate(loads)],
        )
        rows(
            "INSERT INTO results (element_id, status, input_hash, position, data)"
            " VALUES (?, ?, ?, ?, ?)",
            [
                # native serialiser: result rows are many and large (spec 17 step 2b);
                # field and insertion order keep it deterministic
                (r.element_id, r.status, r.input_hash, i, r.model_dump_json())
                for i, r in enumerate(project.results)
            ],
        )
        rows(
            "INSERT INTO overrides (id, element_id, position, data) VALUES (?, ?, ?, ?)",
            [(o.id, o.element_id, i, _json(o)) for i, o in enumerate(project.overrides)],
        )
        rows(
            "INSERT INTO drawing_edits (drawing_id, position, data) VALUES (?, ?, ?)",
            [(d.drawing_id, i, _json(d)) for i, d in enumerate(project.drawing_edits)],
        )
        rows(
            "INSERT INTO underlay_drawings (id, position, data, geometry) VALUES (?, ?, ?, ?)",
            [
                (d.id, i, _json(d), sqlite3.Binary(geometry[d.id]))
                for i, d in enumerate(project.underlay_drawings)
            ],
        )
        rows(
            "INSERT INTO underlays (id, storey_id, position, data) VALUES (?, ?, ?, ?)",
            [(u.id, u.storey_id, i, _json(u)) for i, u in enumerate(project.underlays)],
        )
        if _has_table(conn, "traces"):  # absent only under test-only migration lists
            conn.execute("DELETE FROM traces")
            rows(
                "INSERT INTO traces (element_id, position, input_hash, trace) VALUES (?, ?, ?, ?)",
                [
                    (element_id, i, t.input_hash, sqlite3.Binary(t.blob))
                    for i, (element_id, t) in enumerate(sorted(traces.items()))
                ],
            )
        elif traces:
            raise ProjectFileError("this file has no calc traces table")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def _read(conn: sqlite3.Connection, path: Path) -> Project:
    def data(table: str, where: str = "") -> list[object]:
        query = f"SELECT data FROM {table} {where} ORDER BY position"
        return [json.loads(row[0]) for row in conn.execute(query)]

    try:
        meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
        settings = dict(conn.execute("SELECT key, data FROM settings").fetchall())
        document = {
            "meta": {k: meta[k] for k in ("created", "modified", "app_version")},
            "settings": json.loads(settings["project"]),
            "grids": data("grids"),
            "storeys": data("storeys"),
            "nodes": data("nodes"),
            "elements": data("elements"),
            "loads": {
                "selected_types": json.loads(settings["load_types"]),
                "cases": data("loads", "WHERE kind = 'case'"),
                "applied": data("loads", "WHERE kind IN ('area', 'line', 'point')"),
                # Files saved before spec 14 step 1b have no presets and no wall helper row.
                "library": data("loads", "WHERE kind = 'preset'"),
                "wall_helper_last": (
                    json.loads(settings["wall_helper"]) if "wall_helper" in settings else None
                ),
            },
            "soils": data("soils"),
            "results": data("results"),
            "overrides": data("overrides"),
            "drawing_edits": data("drawing_edits"),
            # Files saved before 6.4b have no title block row: the empty block.
            "title_block": json.loads(settings["title_block"]) if "title_block" in settings else {},
            "underlay_drawings": data("underlay_drawings"),
            "underlays": data("underlays"),
            # Files saved before unit 3.5c have no view row: nothing hidden.
            "view": json.loads(settings["view"]) if "view" in settings else {},
        }
        return Project.model_validate(document)
    except (sqlite3.DatabaseError, KeyError, ValueError, ValidationError) as error:
        raise ProjectFileError(f"{path.name} is damaged or incomplete: {error}") from None
