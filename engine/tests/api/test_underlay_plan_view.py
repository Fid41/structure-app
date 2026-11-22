"""Underlay on the plan (spec 11 step 3a): shown / hidden as a view setting (U, explorer
eye), not recorded in undo, saved, remembered through undo/redo; the explorer row under its
storey with file name, opacity text and eye."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from engine.api import create_app

from .test_commands import call, open_with_grid, project_of
from .test_project import TOKEN, post
from .test_underlays import imported
from .underlay_samples import write_plan_dxf


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "job.mtsd")  # grid A/B × 1/2, S1, S2
    return client


@pytest.fixture
def dxf(tmp_path: Path) -> Path:
    folder = tmp_path / "drawings"
    folder.mkdir()
    return write_plan_dxf(folder / "plan.dxf")


def _storey(tree: Any, storey_id: str) -> Any:
    storeys = next(c for c in tree["children"] if c["key"] == "storeys")
    return next(s for s in storeys["children"] if s["key"] == f"storey:{storey_id}")


def test_underlay_starts_shown_with_its_opacity_text(client: TestClient, dxf: Path) -> None:
    done = imported(client, dxf, storey_ids=["S1"], opacity_percent=65)
    u1 = done["view"]["underlays"][0]
    assert (u1["visible"], u1["opacity_percent"], u1["opacity_text"]) == (True, 65, "65 %")


def test_hiding_is_a_view_setting_saved_and_not_in_undo(
    client: TestClient, dxf: Path, tmp_path: Path
) -> None:
    done = imported(client, dxf)
    label = done["history"]["undo_label"]
    hidden = call(client, "POST", "project/underlays/U1/view", {"visible": False})
    assert hidden["history"]["undo_label"] == label  # not recorded
    assert [u["visible"] for u in hidden["view"]["underlays"]] == [False, True]
    # other view settings kept
    u1 = hidden["view"]["underlays"][0]
    assert [x["name"] for x in u1["layers"] if not x["shown"]] == ["Hidden"]
    assert u1["opacity_percent"] == 40
    assert post(client, "close").status_code == 200
    assert post(client, "open", {"path": str(tmp_path / "job.mtsd")}).status_code == 200
    view = call(client, "GET", "project/grids-storeys")["view"]
    assert [u["visible"] for u in view["underlays"]] == [False, True]
    shown = call(client, "POST", "project/underlays/U1/view", {"visible": True})
    assert shown["view"]["underlays"][0]["visible"] is True


def test_undo_and_redo_give_back_a_hidden_underlay(client: TestClient, dxf: Path) -> None:
    imported(client, dxf)
    call(client, "POST", "project/underlays/U1/view", {"visible": False, "opacity_percent": 70})
    assert project_of(call(client, "POST", "undo")).view.underlays == ()
    redone = project_of(call(client, "POST", "redo"))
    u1 = next(v for v in redone.view.underlays if v.placement_id == "U1")
    assert (u1.visible, u1.opacity_percent) == (False, 70)


def test_visible_must_be_a_boolean(client: TestClient, dxf: Path) -> None:
    imported(client, dxf)
    call(client, "POST", "project/underlays/U1/view", {"visible": "no"}, 422)
    call(client, "POST", "project/underlays/U9/view", {"visible": False}, 404)


def test_explorer_lists_the_underlay_under_its_storey(client: TestClient, dxf: Path) -> None:
    done = imported(client, dxf, storey_ids=["S1"])
    tree = done["view"]["tree"]
    s1 = _storey(tree, "S1")
    row = s1["children"][-1]
    assert row == {
        "key": "storey:S1/underlay",
        "kind": "underlay",
        "icon": "underlay",
        "label": "plan.dxf",
        "detail": "40 %",
        "count": None,
        "select_key": "underlay:U1",
        "storey_id": "S1",
        "visible": True,
        "children": [],
    }
    # the element folders come first and stay four
    assert [c["key"].rsplit("/", 1)[1] for c in s1["children"]] == [
        "columns",
        "beams",
        "slabs",
        "walls",
        "underlay",
    ]
    # a storey without an underlay has no row
    assert len(_storey(tree, "S2")["children"]) == 4
    hidden = call(client, "POST", "project/underlays/U1/view", {"visible": False})
    assert _storey(hidden["view"]["tree"], "S1")["children"][-1]["visible"] is False
    faded = call(client, "POST", "project/underlays/U1/view", {"opacity_percent": 15})
    assert _storey(faded["view"]["tree"], "S1")["children"][-1]["detail"] == "15 %"
    removed = call(client, "DELETE", "project/underlays/U1")
    assert len(_storey(removed["view"]["tree"], "S1")["children"]) == 4


def test_underlay_row_is_not_counted_as_an_element(client: TestClient, dxf: Path) -> None:
    done = imported(client, dxf, storey_ids=["S1"])
    s1 = next(s for s in done["view"]["storeys"] if s["id"] == "S1")
    assert s1["element_counts"] == {"columns": 0, "beams": 0, "slabs": 0, "walls": 0}
    s1_tree = _storey(done["view"]["tree"], "S1")
    assert [c["count"] for c in s1_tree["children"][:4]] == [0, 0, 0, 0]
