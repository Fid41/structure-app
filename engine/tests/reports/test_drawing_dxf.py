"""Member drawings to DXF (spec 26 step 3, unit 6.6): every drawing of the gridded 4-storey
building audit-clean in ezdxf (no errors, no fixes) and through `recover`; six layers; native
dimensions measuring the engine's figures at 1:1; texts at paper height times the scale;
dashed and centre linetypes; identical bytes; the endpoints and the .zip."""

import io
import zipfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from ezdxf import recover
from ezdxf.document import Drawing as DxfDocument
from ezdxf.entities.dimension import Dimension as DxfDimension
from ezdxf.entities.text import Text as DxfText
from ezdxf.filemanagement import read
from fastapi.testclient import TestClient

from analysis.test_run_results import HEADERS, TOKEN, saved
from drawings.fixtures import gridded_building
from engine.api import create_app
from engine.drawings.catalog import DrawingCatalog
from engine.drawings.printing import shown
from engine.drawings.scene import Dimension, Drawing, Polyline, Text
from engine.model.project import Project
from engine.reports.drawing_dxf import LAYERS, build_drawing_dxf, build_drawings_zip, file_stem

SIX = {"S-OUTLINE", "S-BARS", "S-DIMENSIONS", "S-TEXT", "S-LEADERS", "S-GRID"}


@pytest.fixture(scope="module")
def building() -> Project:
    return gridded_building()


@pytest.fixture(scope="module")
def catalog(building: Project) -> DrawingCatalog:
    return DrawingCatalog(building)


@pytest.fixture(scope="module")
def drawings(catalog: DrawingCatalog, building: Project) -> list[Drawing]:
    return [shown(catalog, building, h.id)[0] for h in catalog.heads]


@pytest.fixture
def api(tmp_path: Path, building: Project) -> Iterator[TestClient]:
    with TestClient(create_app(TOKEN)) as c:
        path = str(saved(tmp_path, building))
        assert c.post("/api/v1/project/open", json={"path": path}, headers=HEADERS).is_success
        yield c


def parse(data: bytes) -> DxfDocument:
    return read(io.StringIO(data.decode("utf-8")))


def test_every_drawing_is_audit_clean_and_recovers(drawings: list[Drawing]) -> None:
    assert len(drawings) == 18
    for drawing in drawings:
        data = build_drawing_dxf(drawing, ["Engineer's note"])
        auditor = parse(data).audit()
        assert (auditor.errors, auditor.fixes) == ([], []), drawing.id
        _, recovered = recover.read(io.BytesIO(data))
        assert not recovered.has_errors, drawing.id


def test_six_layers_and_every_entity_on_its_layer(drawings: list[Drawing]) -> None:
    for drawing in drawings:
        doc = parse(build_drawing_dxf(drawing))
        # "0" and the dimensions' non-plotting "Defpoints" are CAD's own layers
        assert {layer.dxf.name for layer in doc.layers} == SIX | {"0", "Defpoints"}
        used = {e.dxf.layer for e in doc.modelspace()}
        scene = {LAYERS[i.layer] for v in drawing.views for i in v.items} | {"S-TEXT"}
        assert used == scene, drawing.id
    assert {LAYERS[k] for k in LAYERS} == SIX


def test_dimensions_measure_the_engine_figures_at_1_to_1(drawings: list[Drawing]) -> None:
    checked = 0
    for drawing in drawings:
        doc = parse(build_drawing_dxf(drawing))
        dims = [e for e in doc.modelspace() if isinstance(e, DxfDimension)]
        scene = [i for v in drawing.views for i in v.items if isinstance(i, Dimension)]
        assert [d.dxf.text for d in dims] == [i.text for i in scene], drawing.id
        for dim, item in zip(dims, scene, strict=True):
            assert dim.dxf.dimstyle == f"S-1-{_scale_of(drawing, item)}"
            if item.text.isdigit():
                assert abs(dim.get_measurement() - int(item.text)) <= 0.5, (drawing.id, item.id)
                checked += 1
    assert checked > 100


def _scale_of(drawing: Drawing, item: object) -> int:
    return next(v.scale for v in drawing.views if item in v.items)


def test_texts_are_paper_height_times_the_scale(drawings: list[Drawing]) -> None:
    beam = drawings[0]
    doc = parse(build_drawing_dxf(beam))
    texts = [e for e in doc.modelspace() if isinstance(e, DxfText)]
    scene = [(i, v.scale) for v in beam.views for i in v.items if isinstance(i, Text)]
    by_text: dict[str, list[float]] = {}
    for t in texts:
        by_text.setdefault(t.dxf.text, []).append(t.dxf.height)
    for item, scale in scene:
        heights = by_text[item.text]
        assert any(abs(h - item.height_mm * scale) < 1e-6 for h in heights), item.id
    assert all(t.dxf.style == "S-ARIAL" for t in texts)
    assert doc.styles.get("S-ARIAL").dxf.font == "arial.ttf"
    titles = [t for t in texts if t.dxf.text.startswith(beam.views[0].title)]
    assert titles and titles[0].dxf.text.endswith(f"1:{beam.views[0].scale}")


def test_linetypes_dashed_top_bars_and_centre_grids(drawings: list[Drawing]) -> None:
    slab = next(d for d in drawings if d.kind == "slab")
    doc = parse(build_drawing_dxf(slab))
    scene_dashed = sum(
        1 for v in slab.views for i in v.items if isinstance(i, Polyline) and i.dashed
    )
    dashed = [e for e in doc.modelspace().query("LWPOLYLINE") if e.dxf.linetype == "S-DASHED"]
    assert len(dashed) == scene_dashed > 0
    assert doc.layers.get("S-GRID").dxf.linetype == "S-CENTER"
    assert doc.header["$INSUNITS"] == 4


def test_identical_inputs_give_identical_bytes(drawings: list[Drawing]) -> None:
    assert build_drawing_dxf(drawings[0]) == build_drawing_dxf(drawings[0])
    files = [(d.title, build_drawing_dxf(d)) for d in drawings[:2]]
    assert build_drawings_zip(files) == build_drawings_zip(files)


def test_zip_holds_one_dxf_per_drawing_with_unique_names() -> None:
    data = build_drawings_zip([("B1+B2 (L1–L3)", b"a"), ("B1+B2 (L1–L3)", b"b"), ("a/b:c", b"c")])
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert archive.namelist() == ["B1+B2 (L1–L3).dxf", "B1+B2 (L1–L3) (2).dxf", "a-b-c.dxf"]
        assert archive.read("a-b-c.dxf") == b"c"
    assert file_stem(" . ") == "drawing"


def test_endpoints(api: TestClient) -> None:
    one = api.get("/api/v1/results/drawings/beam%3AB1%2BB2/dxf", headers=HEADERS)
    assert one.status_code == 200, one.text
    assert one.headers["content-type"] == "application/dxf"
    assert parse(one.content).audit().has_errors is False
    body = {"drawing_ids": ["beam:B1+B2", "slab:L1", "column:C2"]}
    zipped = api.post("/api/v1/results/drawings.zip", json=body, headers=HEADERS)
    assert zipped.status_code == 200 and zipped.content.startswith(b"PK\x03\x04")
    with zipfile.ZipFile(io.BytesIO(zipped.content)) as archive:
        assert len(archive.namelist()) == 3
        assert archive.read(archive.namelist()[0]) == one.content
    missing = api.get("/api/v1/results/drawings/beam%3AX9/dxf", headers=HEADERS)
    assert missing.status_code == 404
    unknown = {"drawing_ids": ["beam:X9"]}
    assert (
        api.post("/api/v1/results/drawings.zip", json=unknown, headers=HEADERS).status_code == 404
    )
    assert (
        api.post(
            "/api/v1/results/drawings.zip", json={"drawing_ids": []}, headers=HEADERS
        ).status_code
        == 422
    )
    assert api.get("/api/v1/results/drawings/beam%3AB1%2BB2/dxf").status_code == 401


def test_a_drawing_the_engine_cannot_draw_is_refused(api: TestClient) -> None:
    # a column without a design: its drawing cannot be drawn yet
    at = {"x_mm": 3000.0, "y_mm": 2000.0}
    body = {"type": "add_column", "storey_from": "L1", "at": at, "b_mm": 300, "h_mm": 300}
    assert api.post("/api/v1/commands", json=body, headers=HEADERS).is_success
    heads = api.get("/api/v1/results/drawings", headers=HEADERS).json()["drawings"]
    refused = [h for h in heads if h["reason"]]
    assert refused
    target = refused[0]["id"]
    out = api.post("/api/v1/results/drawings.zip", json={"drawing_ids": [target]}, headers=HEADERS)
    assert out.status_code == 422
    assert out.json()["detail"].startswith("Cannot export: ")


def test_ezdxf_process_wide_option_is_never_set(
    drawings: list[Drawing], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each document carries its own fixed stamps: the process-wide test option stays off and
    is never set (founder: thread-safe export)."""
    from ezdxf._options import options

    sets: list[object] = []
    monkeypatch.setattr(type(options), "set", lambda self, *args: sets.append(args))
    data = build_drawing_dxf(drawings[0])
    assert sets == []
    assert options.write_fixed_meta_data_for_testing is False
    assert b"ezdxf (fixed for identical files)" in data


def test_export_and_underlay_reading_run_together(drawings: list[Drawing], tmp_path: Path) -> None:
    """A DXF export and a DXF underlay read at the same time, several times over: each gives
    exactly what it gives alone (no shared state between them)."""
    from concurrent.futures import ThreadPoolExecutor

    from engine.io.dxf_import import read_dxf

    underlay = tmp_path / "plan.dxf"
    underlay.write_bytes(build_drawing_dxf(drawings[0]))
    alone_dxf = build_drawing_dxf(drawings[7])
    alone_read = read_dxf(underlay, "mm")
    with ThreadPoolExecutor(max_workers=4) as pool:
        exports = [pool.submit(build_drawing_dxf, drawings[7]) for _ in range(6)]
        reads = [pool.submit(read_dxf, underlay, "mm") for _ in range(6)]
        assert all(f.result() == alone_dxf for f in exports)
        assert all(f.result() == alone_read for f in reads)


BUILD_IN_A_PROCESS = """
import hashlib, sys
sys.path.insert(0, "tests")
from drawings.fixtures import gridded_building
from engine.drawings.catalog import DrawingCatalog
from engine.drawings.printing import shown
from engine.reports.drawing_dxf import build_drawing_dxf
project = gridded_building()
catalog = DrawingCatalog(project)
drawing, _, _ = shown(catalog, project, catalog.heads[0].id)
print(hashlib.sha256(build_drawing_dxf(drawing)).hexdigest())
"""


@pytest.mark.timing  # three child processes
def test_identical_bytes_whatever_the_hash_seed() -> None:
    """ezdxf fills its CLASSES section partly from a set, so the order followed the process's
    hash seed (seeds 4 and 7 gave other bytes than 1, found in the 6.6 full run)."""
    import os
    import subprocess
    import sys

    engine = Path(__file__).resolve().parents[2]
    digests = set()
    for seed in ("1", "4", "7"):
        done = subprocess.run(
            [sys.executable, "-c", BUILD_IN_A_PROCESS],
            cwd=engine,
            env={**os.environ, "PYTHONHASHSEED": seed},
            capture_output=True,
            text=True,
            check=True,
        )
        digests.add(done.stdout.strip())
    assert len(digests) == 1
