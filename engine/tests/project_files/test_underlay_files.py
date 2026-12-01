"""Underlay geometry in the project file (spec 11 step 2): saved with the model, kept by
backups and recovery, and the autosave budget with a 200 000-entity drawing (founder: an
autosave must finish in under 1 s)."""

import math
import random
import shutil
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from engine.io.dxf_import import DxfDrawing, DxfExtent, DxfLayer, DxfPolyline, DxfText
from engine.io.errors import ProjectFileError
from engine.io.project_store import read_underlay_geometry, save_project
from engine.io.session import ProjectSession
from engine.io.underlay_blob import encode_geometry
from engine.model.commands import PlanPoint
from engine.model.geometry import Storey
from engine.model.project import revalidated
from engine.model.settings import ProjectSettings
from engine.model.underlay_commands import add_underlays
from engine.model.underlays import UnderlayDrawing, UnderlayLayer

NOW = datetime(2026, 11, 19, 9, 0, tzinfo=UTC)
AUTOSAVE_BUDGET_s = 1.0  # founder (spec 11 step 2)
ENTITIES = 200_000


def small_drawing() -> DxfDrawing:
    return DxfDrawing(
        file_name="plan.dxf",
        units="mm",
        units_from_file=True,
        mm_per_unit=1.0,
        layers=(DxfLayer("A-WALL", 1, True),),
        polylines=(DxfPolyline("A-WALL", ((0, 0), (12000, 0)), False),),
        texts=(),
        extent=DxfExtent((0, 0), (12000, 0)),
        entity_count=1,
        skipped=(),
        warnings=(),
    )


def big_drawing() -> DxfDrawing:
    """200 000 entities on a 60 × 40 m plan: 150 000 lines, 30 000 arcs of 13 points,
    20 000 closed rooms of 4 points, plus 20 000 texts (as an architect's plan)."""
    rng = random.Random(11)
    layers = tuple(DxfLayer(f"L{i}", 1, True) for i in range(40))
    lines: list[DxfPolyline] = []
    for i in range(150_000):
        x, y = rng.uniform(0, 60000), rng.uniform(0, 40000)
        lines.append(DxfPolyline(f"L{i % 40}", ((x, y), (x + rng.uniform(100, 3000), y)), False))
    for i in range(30_000):
        cx, cy, r = rng.uniform(0, 60000), rng.uniform(0, 40000), rng.uniform(100, 900)
        points = tuple(
            (cx + r * math.cos(math.pi / 2 * k / 12), cy + r * math.sin(math.pi / 2 * k / 12))
            for k in range(13)
        )
        lines.append(DxfPolyline(f"L{i % 40}", points, False))
    for i in range(20_000):
        x, y = rng.uniform(0, 60000), rng.uniform(0, 40000)
        room = ((x, y), (x + 500, y), (x + 500, y + 300), (x, y + 300))
        lines.append(DxfPolyline(f"L{i % 40}", room, True))
    texts = tuple(
        DxfText(f"L{i % 40}", (rng.uniform(0, 60000), rng.uniform(0, 40000)), 250, 0, f"R{i}")
        for i in range(20_000)
    )
    return DxfDrawing(
        file_name="big.dxf",
        units="mm",
        units_from_file=True,
        mm_per_unit=1.0,
        layers=layers,
        polylines=tuple(lines),
        texts=texts,
        extent=DxfExtent((0, 0), (63000, 40000)),
        entity_count=ENTITIES,
        skipped=(),
        warnings=(),
    )


def meta(drawing_id: str, source: DxfDrawing) -> UnderlayDrawing:
    return UnderlayDrawing(
        id=drawing_id,
        file_name=source.file_name,
        source_path=f"C:/drawings/{source.file_name}",
        sha256="a" * 64,
        units="mm",
        layers=tuple(
            UnderlayLayer(name=x.name, entity_count=1, visible_in_file=True) for x in source.layers
        ),
        entity_count=source.entity_count,
        extent=None,
    )


def open_with_underlay(path: Path, source: DxfDrawing) -> tuple[ProjectSession, bytes]:
    session = ProjectSession(clock=lambda: NOW, autosave_delay_s=3600, autosave_max_wait_s=3600)
    session.create(path, ProjectSettings())
    project = session.current().project.model_copy(
        update={"storeys": (Storey(id="S1", name="Ground", level_mm=0, height_mm=3500),)}
    )
    blob = encode_geometry(source)
    drawing_id = session.new_drawing_id()
    session.add_geometry(drawing_id, blob)
    applied = add_underlays(
        project, meta(drawing_id, source), ["S1"], PlanPoint(0, 0), PlanPoint(0, 0), 0, []
    )
    session.apply(applied.label, revalidated(applied.project))
    session.save()
    return session, blob


def test_saving_needs_the_geometry_of_every_drawing(tmp_path: Path) -> None:
    session, _ = open_with_underlay(tmp_path / "job.mtsd", small_drawing())
    project = session.current().project
    with pytest.raises(ProjectFileError, match="underlay drawing D1 has no geometry to save"):
        save_project(tmp_path / "job.mtsd", project, now=NOW)
    session.close()


def test_geometry_round_trips_through_the_file(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    session, blob = open_with_underlay(path, small_drawing())
    session.close()
    assert read_underlay_geometry(path) == {"D1": blob}
    session.open(path)
    assert session.geometry("D1") == blob
    session.close()


def test_damaged_file_opens_from_a_backup_with_its_geometry(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    session, blob = open_with_underlay(path, small_drawing())
    session.close()  # the close snapshot holds the underlay
    path.write_bytes(b"not a project")
    opened = session.open(path)
    assert opened.notice is not None and "could not be read" in opened.notice
    assert [u.id for u in opened.project.underlays] == ["U1"]
    assert session.geometry("D1") == blob
    session.save()  # replaces the damaged file, geometry included
    session.close()
    assert read_underlay_geometry(path) == {"D1": blob}


def test_recovering_a_snapshot_keeps_its_geometry(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    session, blob = open_with_underlay(path, small_drawing())
    session.close()
    opened = session.recover(path)
    assert session.geometry("D1") == blob and opened.project.underlays
    session.close()
    assert read_underlay_geometry(path) == {"D1": blob}


def test_drawing_ids_are_never_reused_in_a_session(tmp_path: Path) -> None:
    session, _ = open_with_underlay(tmp_path / "job.mtsd", small_drawing())
    session.undo()  # D1 leaves the project but stays held for redo
    assert session.current().project.underlay_drawings == ()
    assert session.new_drawing_id() == "D2"
    session.close()


@pytest.mark.timing
def test_autosave_with_a_200k_entity_underlay_is_under_1_s(tmp_path: Path) -> None:
    path = tmp_path / "job.mtsd"
    session, blob = open_with_underlay(path, big_drawing())
    times_s = []
    for _ in range(3):
        project = session.current().project
        session.edit(project.model_copy(update={"settings": project.settings}))  # mark unsaved
        start = time.perf_counter()
        session.save()
        times_s.append(time.perf_counter() - start)
    session.close()
    print(f"\nunderlay geometry {len(blob) / 1e6:.1f} MB; saves {[round(t, 3) for t in times_s]} s")
    assert max(times_s) < AUTOSAVE_BUDGET_s, times_s
    copy = tmp_path / "copy.mtsd"
    shutil.copy(path, copy)
    assert read_underlay_geometry(copy) == {"D1": blob}
