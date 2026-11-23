"""The underlay never reaches the engineering (spec 11 §6, step 3b).

A scan: no module of analysis, design, codes, detailing, reports or validation, nor copy
storey or the element counts, imports the underlay modules or reads `Project.underlays` /
`underlay_drawings`. And behaviour: copy storey ignores an underlay, validation gives the
same issues with and without one, and an element placed on an underlay point keeps no link
to it (deleting the underlay leaves the element).
"""

import ast
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app
from engine.model.project import Project
from engine.validation.cantilevers import cantilever_issues
from engine.validation.slabs import slab_issues

from .test_commands import call, open_with_grid, project_of
from .test_project import TOKEN
from .test_underlays import imported
from .underlay_samples import write_plan_dxf

PACKAGE = Path(__file__).resolve().parents[2] / "src" / "engine"
ENGINEERING = ("analysis", "design", "codes", "detailing", "reports", "validation")
ALSO = ("model/copy_storey.py", "model/tree_counts.py")
UNDERLAY_MODULES = (
    "engine.model.underlays",
    "engine.model.underlay_commands",
    "engine.io.underlay_blob",
    "engine.io.underlay_centres",
    "engine.io.underlay_inspect",
    "engine.io.underlay_jobs",
    "engine.io.underlay_child",
    "engine.io.dxf_import",
)
UNDERLAY_FIELDS = ("underlays", "underlay_drawings")


def _engineering_files() -> list[Path]:
    files = [p for folder in ENGINEERING for p in (PACKAGE / folder).rglob("*.py")]
    return sorted([*files, *(PACKAGE / f for f in ALSO)])


def _underlay_uses(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module is not None:
            if node.module.startswith(UNDERLAY_MODULES) or "underlay" in node.module:
                found.append(f"import {node.module}")
        elif isinstance(node, ast.Import):
            found += [f"import {a.name}" for a in node.names if "underlay" in a.name]
        elif isinstance(node, ast.Attribute) and node.attr in UNDERLAY_FIELDS:
            found.append(f".{node.attr} (line {node.lineno})")
        elif isinstance(node, ast.Constant) and node.value in UNDERLAY_FIELDS:
            found.append(f'"{node.value}" (line {node.lineno})')
    return found


def test_scan_covers_the_engineering_packages() -> None:
    files = _engineering_files()
    assert len(files) > 30
    for folder in ENGINEERING:
        assert any(folder in p.parts for p in files), folder


@pytest.mark.parametrize(
    "path", _engineering_files(), ids=lambda p: p.relative_to(PACKAGE).as_posix()
)
def test_engineering_code_never_reads_the_underlay(path: Path) -> None:
    assert _underlay_uses(path) == []


def test_the_scan_finds_an_underlay_use(tmp_path: Path) -> None:
    bad = tmp_path / "bad.py"
    bad.write_text(
        "from engine.model.underlays import UnderlayView\n"
        "def f(project):\n    return project.underlays\n",
        encoding="utf-8",
    )
    assert _underlay_uses(bad) == [
        "import engine.model.underlays",
        ".underlays (line 3)",
    ]


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "job.mtsd")  # grid A/B × 1/2 (6000 × 4500), S1, S2
    return client


@pytest.fixture
def dxf(tmp_path: Path) -> Path:
    folder = tmp_path / "drawings"
    folder.mkdir()
    return write_plan_dxf(folder / "plan.dxf")


def _frame(client: TestClient) -> Any:
    """Columns at the four corners of bay A-B / 1-2 on S1 and beams round it."""
    corners = [(0, 0), (6000, 0), (6000, 4500), (0, 4500)]
    for x, y in corners:
        call(
            client,
            "POST",
            "commands",
            {"type": "add_column", "at": {"x_mm": x, "y_mm": y}, "storey_from": "S1"},
        )
    for (x0, y0), (x1, y1) in zip(corners, corners[1:] + corners[:1], strict=True):
        response = call(
            client,
            "POST",
            "commands",
            {
                "type": "add_beam",
                "storey_id": "S1",
                "start": {"x_mm": x0, "y_mm": y0},
                "end": {"x_mm": x1, "y_mm": y1},
            },
        )
    return response


def _without_underlays(project: Project) -> Project:
    view = project.view.model_copy(update={"underlays": ()})
    return project.model_copy(update={"underlays": (), "underlay_drawings": (), "view": view})


def test_copy_storey_ignores_the_underlay(client: TestClient, dxf: Path) -> None:
    _frame(client)
    imported(client, dxf, storey_ids=["S1"])
    before = project_of(call(client, "GET", "project/grids-storeys"))
    body = {"type": "copy_storey", "source": "S1", "targets": ["S2"]}
    copied = call(client, "POST", "commands", body)
    after = project_of(copied)
    report = copied["copy_report"]
    # exactly the storey's 4 columns and 4 beams (every element is on S1), nothing else
    assert sorted(c["source_id"] for c in report["copied"]) == sorted(e.id for e in before.elements)
    assert len(report["copied"]) == 8
    assert report["skipped"] == []
    # the target storey gets no underlay; the source keeps its own, unchanged
    assert [u.storey_id for u in after.underlays] == ["S1"]
    assert after.underlays == before.underlays
    assert after.underlay_drawings == before.underlay_drawings


def test_validation_is_the_same_with_and_without_the_underlay(
    client: TestClient, dxf: Path
) -> None:
    _frame(client)
    slab = {"type": "add_slab", "storey_id": "S1", "at": {"x_mm": 3000, "y_mm": 2250}}
    call(client, "POST", "commands", slab)
    # a beam across the bay splits the slab's panel: an issue to compare
    split = {
        "type": "add_beam",
        "storey_id": "S1",
        "start": {"x_mm": 3000, "y_mm": 0},
        "end": {"x_mm": 3000, "y_mm": 4500},
    }
    call(client, "POST", "commands", split)
    imported(client, dxf, storey_ids=["S1", "S2"])
    project = project_of(call(client, "GET", "project/grids-storeys"))
    bare = _without_underlays(project)
    issues = slab_issues(project)
    assert len(issues) == 1
    assert issues == slab_issues(bare)
    assert cantilever_issues(project) == cantilever_issues(bare)


def test_a_column_on_an_underlay_point_keeps_no_link_to_it(client: TestClient, dxf: Path) -> None:
    # base (0, 0) on A/1, no rotation: the door line end (1000, 900) mm lies off every grid
    imported(
        client,
        dxf,
        storey_ids=["S1"],
        base_point={"x_mm": 0, "y_mm": 0},
        rotation_deg=0,
    )
    placed = call(
        client,
        "POST",
        "commands",
        {"type": "add_column", "at": {"x_mm": 1000, "y_mm": 900}, "storey_from": "S1"},
    )
    project = project_of(placed)
    (column,) = project.elements
    node = next(n for n in project.nodes if n.id == column.node)  # type: ignore[union-attr]
    assert (node.x_mm, node.y_mm, node.grid_lines) == (1000, 900, ())
    removed = project_of(call(client, "DELETE", "project/underlays/U1"))
    assert removed.elements == project.elements
    assert [n for n in removed.nodes if n.id == node.id] == [node]
