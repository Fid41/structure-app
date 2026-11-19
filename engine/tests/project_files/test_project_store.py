"""Project file store: round trip, self-contained file, migrations, bad files (spec 08 step 1)."""

import shutil
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

import engine
from engine.io.errors import ProjectFileError
from engine.io.migrations import MIGRATIONS, Migration, migrate, schema_version
from engine.io.project_store import (
    PROJECT_EXTENSION,
    create_project,
    open_project,
    save_project,
)
from engine.model.project import Project
from engine.model.settings import ProjectSettings
from model.sample import CREATED, full_project

SAVED_AT = datetime(2026, 11, 16, 12, 4, 0, tzinfo=UTC)


def saved_full_project(path: Path) -> Project:
    create_project(path, ProjectSettings(), now=CREATED)
    return save_project(path, full_project(), now=SAVED_AT)


def files_in(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir())


def test_extension_is_mtsd() -> None:
    assert PROJECT_EXTENSION == ".mtsd"


def test_save_then_open_restores_everything(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    saved = saved_full_project(path)
    opened = open_project(path)
    assert opened == saved
    assert opened.model_dump() == saved.model_dump()
    # Every element type and every table came back, in order.
    assert [e.id for e in opened.elements] == [e.id for e in full_project().elements]
    assert opened.nodes[3].x_mm == 0.1 + 0.2
    assert opened.overrides[0].timestamp == full_project().overrides[0].timestamp


def test_save_keeps_created_and_sets_modified_and_version(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    saved = saved_full_project(path)
    assert saved.meta.created == CREATED
    assert saved.meta.modified == SAVED_AT
    assert saved.meta.app_version == engine.__version__
    assert saved.model_copy(update={"meta": full_project().meta}) == full_project()


def test_saving_twice_gives_the_same_project(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    first = saved_full_project(path)
    second = save_project(path, open_project(path), now=SAVED_AT)
    assert second == first == open_project(path)


def test_save_replaces_removed_records(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    saved = saved_full_project(path)
    fewer = saved.model_copy(update={"results": (), "drawing_edits": (), "overrides": ()})
    save_project(path, fewer, now=SAVED_AT)
    assert open_project(path) == fewer


def test_create_returns_the_empty_project_on_disk(tmp_path: Path) -> None:
    path = tmp_path / "new.mtsd"
    created = create_project(path, ProjectSettings(name="New job", code="EC2"), now=CREATED)
    assert open_project(path) == created
    assert created.settings.name == "New job"
    assert created.meta.created == created.meta.modified == CREATED


def test_file_is_self_contained_after_save(tmp_path: Path) -> None:
    """Founder: journal mode DELETE, no -wal/-shm/-journal; the .mtsd alone holds the job."""
    folder = tmp_path / "jobs"
    folder.mkdir()
    path = folder / "job.mtsd"
    saved = saved_full_project(path)
    assert files_in(folder) == ["job.mtsd"]
    open_project(path)
    assert files_in(folder) == ["job.mtsd"]
    conn = sqlite3.connect(path)
    try:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    finally:
        conn.close()

    elsewhere = tmp_path / "copy"
    elsewhere.mkdir()
    copy = elsewhere / "job.mtsd"
    shutil.copyfile(path, copy)
    assert open_project(copy) == saved


def test_typed_columns_match_the_records(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    saved_full_project(path)
    conn = sqlite3.connect(path)
    try:
        rows = conn.execute("SELECT id, kind, storey_id FROM elements ORDER BY position")
        assert rows.fetchall()[:3] == [
            ("C1", "column", "GF"),
            ("C2", "column", "GF"),
            ("B1", "beam", "L1"),
        ]
        foundation = conn.execute("SELECT storey_id FROM elements WHERE id = 'F1'").fetchone()
        assert foundation == (None,)
        kinds = conn.execute("SELECT kind, id FROM loads ORDER BY position").fetchall()
        assert kinds[:4] == [("case", "DL"), ("case", "LL"), ("case", "WX"), ("area", "L1")]
        status = conn.execute("SELECT element_id, status FROM results ORDER BY position")
        assert status.fetchall() == [("B1", "fail"), ("C1", "out_of_date")]
        assert schema_version(conn) == MIGRATIONS[-1].version
    finally:
        conn.close()


def test_paths_with_spaces_and_symbols(tmp_path: Path) -> None:
    """The path goes into a file: URI, so URI characters must be escaped."""
    folder = tmp_path / "Jobs 2026 #1 (draft) 50% & co"
    folder.mkdir()
    path = folder / "Block A.MTSD"
    saved = saved_full_project(path)
    assert open_project(path) == saved
    assert files_in(folder) == ["Block A.MTSD"]


@pytest.mark.parametrize("name", ["job.sqlite", "job.mtsd.bak", "job"])
def test_only_mtsd_paths_are_accepted(tmp_path: Path, name: str) -> None:
    path = tmp_path / name
    with pytest.raises(ProjectFileError, match=r"must end in \.mtsd"):
        create_project(path, ProjectSettings())
    path.write_bytes(b"")
    with pytest.raises(ProjectFileError, match=r"must end in \.mtsd"):
        open_project(path)
    with pytest.raises(ProjectFileError, match=r"must end in \.mtsd"):
        save_project(path, full_project())


def test_create_refuses_an_existing_file(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    path.write_bytes(b"keep me")
    with pytest.raises(ProjectFileError, match="already exists"):
        create_project(path, ProjectSettings())
    assert path.read_bytes() == b"keep me"


def test_create_in_a_missing_folder_leaves_nothing(tmp_path: Path) -> None:
    path = tmp_path / "missing" / "job.mtsd"
    with pytest.raises(ProjectFileError, match=r"^job\.mtsd cannot be opened"):
        create_project(path, ProjectSettings())
    assert not path.exists()


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ProjectFileError, match=r"job\.mtsd was not found"):
        open_project(tmp_path / "job.mtsd")
    with pytest.raises(ProjectFileError, match="was not found"):
        save_project(tmp_path / "job.mtsd", full_project())
    assert files_in(tmp_path) == []


def test_text_file_is_not_a_project(tmp_path: Path) -> None:
    path = tmp_path / "notes.mtsd"
    path.write_text("not a database at all, just some text that is long enough" * 20)
    with pytest.raises(ProjectFileError, match=r"notes\.mtsd is not a project file"):
        open_project(path)
    with pytest.raises(ProjectFileError, match="not a project file"):
        save_project(path, full_project())


def test_empty_file_is_not_a_project(tmp_path: Path) -> None:
    path = tmp_path / "empty.mtsd"
    path.write_bytes(b"")
    with pytest.raises(ProjectFileError, match="not a project file"):
        open_project(path)


def test_other_sqlite_file_is_not_a_project(tmp_path: Path) -> None:
    path = tmp_path / "other.mtsd"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE things (x)")
    conn.commit()
    conn.close()
    with pytest.raises(ProjectFileError, match="not a project file"):
        open_project(path)
    path.unlink()
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    conn.execute("INSERT INTO meta VALUES ('schema_version', '1'), ('format', 'other')")
    conn.commit()
    conn.close()
    with pytest.raises(ProjectFileError, match="not a project file"):
        open_project(path)


def edit(path: Path, sql: str) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.execute(sql)
        conn.commit()
    finally:
        conn.close()


def test_newer_schema_is_refused_with_a_clear_message(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    saved_full_project(path)
    edit(path, "UPDATE meta SET value = '99' WHERE key = 'schema_version'")
    with pytest.raises(ProjectFileError, match="version 99 is newer than this app supports"):
        open_project(path)


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE soils",
        "DELETE FROM settings WHERE key = 'project'",
        "DELETE FROM meta WHERE key = 'created'",
        "UPDATE elements SET data = '{not json' WHERE id = 'B1'",
        "UPDATE elements SET data = '{\"kind\": \"beam\"}' WHERE id = 'B1'",
        "DELETE FROM storeys WHERE id = 'GF'",
        "UPDATE meta SET value = 'one' WHERE key = 'schema_version'",
    ],
)
def test_damaged_file_raises_a_project_file_error(tmp_path: Path, sql: str) -> None:
    path = tmp_path / "job.mtsd"
    saved_full_project(path)
    edit(path, sql)
    with pytest.raises(ProjectFileError, match=r"^job\.mtsd"):
        open_project(path)


def _rename_project(conn: sqlite3.Connection) -> None:
    """Test-only data migration: edits a JSON record in place."""
    conn.execute(
        "UPDATE settings SET data = json_set(data, '$.name', 'Migrated') WHERE key = 'project'"
    )


def _broken(conn: sqlite3.Connection) -> None:
    _rename_project(conn)
    raise RuntimeError("migration failed half way")


def test_older_file_is_migrated_on_open(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    saved = saved_full_project(path)
    next_version = len(MIGRATIONS) + 1
    newer = (*MIGRATIONS, Migration(next_version, "rename", _rename_project))
    opened = open_project(path, migrations=newer)
    assert opened.settings.name == "Migrated"
    assert opened.model_copy(update={"settings": saved.settings}) == saved
    with pytest.raises(ProjectFileError, match=f"version {next_version} is newer"):
        open_project(path)  # the file is now one version newer than this app


def test_failed_migration_rolls_back(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    saved = saved_full_project(path)
    with pytest.raises(RuntimeError, match="half way"):
        broken = Migration(len(MIGRATIONS) + 1, "broken", _broken)
        open_project(path, migrations=(*MIGRATIONS, broken))
    assert open_project(path) == saved


def test_migrations_must_be_numbered_in_order(tmp_path: Path) -> None:
    conn = sqlite3.connect(tmp_path / "x.mtsd", isolation_level=None)
    try:
        gap = (*MIGRATIONS, Migration(len(MIGRATIONS) + 2, "gap", _rename_project))
        with pytest.raises(ValueError, match="numbered 1, 2, 3"):
            migrate(conn, gap)
        assert schema_version(conn) == 0
        assert migrate(conn) == MIGRATIONS[-1].version
        assert migrate(conn) == MIGRATIONS[-1].version  # already current: no-op
    finally:
        conn.close()
