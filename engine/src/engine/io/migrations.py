"""Numbered project file migrations, so older files open in newer versions (spec 08 §2).

Migration N takes a file from schema version N - 1 to N. Each runs in its own transaction
and records the new version in `meta`. Version 0 is a file with no tables yet.

Elements and other records keep typed columns for ids and links plus a JSON `data` column,
so a new model field is a data migration (fill a default) rather than a table change.
"""

import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from engine.io.errors import ProjectFileError


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    apply: Callable[[sqlite3.Connection], None]


_SCHEMA_V1 = (
    "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    "CREATE TABLE settings (key TEXT PRIMARY KEY, data TEXT NOT NULL)",
    "CREATE TABLE grids (id TEXT PRIMARY KEY, position INTEGER NOT NULL, data TEXT NOT NULL)",
    "CREATE TABLE storeys (id TEXT PRIMARY KEY, position INTEGER NOT NULL, data TEXT NOT NULL)",
    "CREATE TABLE nodes (id TEXT PRIMARY KEY, position INTEGER NOT NULL, data TEXT NOT NULL)",
    "CREATE TABLE elements (id TEXT PRIMARY KEY, kind TEXT NOT NULL, storey_id TEXT,"
    " position INTEGER NOT NULL, data TEXT NOT NULL)",
    # Load cases (kind "case") and applied loads ("area", "line", "point") share this table.
    "CREATE TABLE loads (id TEXT NOT NULL, kind TEXT NOT NULL, position INTEGER NOT NULL,"
    " data TEXT NOT NULL, PRIMARY KEY (kind, id))",
    "CREATE TABLE soils (id TEXT PRIMARY KEY, position INTEGER NOT NULL, data TEXT NOT NULL)",
    "CREATE TABLE results (element_id TEXT PRIMARY KEY, status TEXT NOT NULL,"
    " input_hash TEXT NOT NULL, position INTEGER NOT NULL, data TEXT NOT NULL)",
    "CREATE TABLE overrides (id TEXT PRIMARY KEY, element_id TEXT NOT NULL,"
    " position INTEGER NOT NULL, data TEXT NOT NULL)",
    "CREATE TABLE drawing_edits (element_id TEXT PRIMARY KEY, position INTEGER NOT NULL,"
    " data TEXT NOT NULL)",
)


def _initial_schema(conn: sqlite3.Connection) -> None:
    for statement in _SCHEMA_V1:
        conn.execute(statement)


_SCHEMA_V2 = (
    # Underlays (spec 11 step 2): drawing metadata as JSON plus its compressed display
    # geometry, and one placement per storey.
    "CREATE TABLE underlay_drawings (id TEXT PRIMARY KEY, position INTEGER NOT NULL,"
    " data TEXT NOT NULL, geometry BLOB NOT NULL)",
    "CREATE TABLE underlays (id TEXT PRIMARY KEY, storey_id TEXT NOT NULL,"
    " position INTEGER NOT NULL, data TEXT NOT NULL)",
)


def _underlays(conn: sqlite3.Connection) -> None:
    for statement in _SCHEMA_V2:
        conn.execute(statement)


_SCHEMA_V3 = (
    # Calc traces of analysed elements (spec 17 step 2b): compressed steps and the input
    # hash of the run that produced them, outside the model like underlay geometry.
    "CREATE TABLE traces (element_id TEXT PRIMARY KEY, position INTEGER NOT NULL,"
    " input_hash TEXT NOT NULL, trace BLOB NOT NULL)",
)


def _traces(conn: sqlite3.Connection) -> None:
    for statement in _SCHEMA_V3:
        conn.execute(statement)


_SCHEMA_V4 = (
    # Drawing edits keyed by drawing id, not element id (spec 26 step 2, 6.4b); the old
    # table was never written by the app, so it is replaced, not converted.
    "DROP TABLE drawing_edits",
    "CREATE TABLE drawing_edits (drawing_id TEXT PRIMARY KEY, position INTEGER NOT NULL,"
    " data TEXT NOT NULL)",
)


def _drawing_edits(conn: sqlite3.Connection) -> None:
    for statement in _SCHEMA_V4:
        conn.execute(statement)


MIGRATIONS: tuple[Migration, ...] = (
    Migration(1, "initial schema", _initial_schema),
    Migration(2, "underlays", _underlays),
    Migration(3, "calc traces", _traces),
    Migration(4, "drawing edits by drawing", _drawing_edits),
)
LATEST_SCHEMA_VERSION = MIGRATIONS[-1].version


def schema_version(conn: sqlite3.Connection) -> int:
    """The file's schema version; 0 when it has no `meta` table."""
    has_meta = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'meta'"
    ).fetchone()
    if has_meta is None:
        return 0
    row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
    if row is None:
        raise ProjectFileError("project file has no schema version")
    try:
        return int(row[0])
    except ValueError:
        raise ProjectFileError(f"project file schema version {row[0]!r} is not a number") from None


def migrate(conn: sqlite3.Connection, migrations: Sequence[Migration] = MIGRATIONS) -> int:
    """Bring the file up to the latest version; return that version.

    `conn` must be in autocommit mode (`isolation_level=None`). A file newer than the
    latest migration is refused: this app cannot know what the newer tables mean.
    """
    versions = [m.version for m in migrations]
    if versions != list(range(1, len(migrations) + 1)):
        raise ValueError(f"migrations must be numbered 1, 2, 3, …; got {versions}")
    latest = len(migrations)
    current = schema_version(conn)
    if current > latest:
        raise ProjectFileError(
            f"project file schema version {current} is newer than this app supports"
            f" ({latest}); update the app to open it"
        )
    for migration in migrations[current:]:
        conn.execute("BEGIN IMMEDIATE")
        try:
            migration.apply(conn)
            conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', ?)",
                (str(migration.version),),
            )
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        conn.execute("COMMIT")
    return latest
