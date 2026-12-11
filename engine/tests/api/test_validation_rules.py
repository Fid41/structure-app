"""Model validation rules (spec 12 step 1), support rules: a failing and a passing model
per rule, and a test at each threshold edge. Slab and general rules are in
`test_validation_slab_general_rules.py`. Models are built with the engine's commands (as the
app edits them); states only a later edit can reach are made by changing the project
directly, after checking the project model still accepts them (`revalidated`).

Grid A 0 / B 6000, 1 0 / 2 4500; storeys S1 Ground, S2 First (open_with_grid).
"""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from engine.api import create_app
from engine.model.elements import Beam, Column
from engine.model.project import Project, revalidated
from engine.validation.issues import Issue
from engine.validation.rules import RULES, validate

from .test_commands import SOIL, call, open_with_grid, project_of
from .test_project import TOKEN

Point = tuple[float, float]


class Model:
    """Builds a project through the command API."""

    def __init__(self, client: TestClient) -> None:
        self.client = client

    def command(self, body: dict[str, Any]) -> Any:
        return call(self.client, "POST", "commands", body)

    def column(self, at: Point, storey: str = "S1", to: str | None = None) -> str:
        body = {"type": "add_column", "at": _xy(at), "storey_from": storey}
        if to is not None:
            body["storey_to"] = to
        return str(self.command(body)["created"][0])

    def beam(self, start: Point, end: Point, storey: str = "S1") -> str:
        body = {"type": "add_beam", "storey_id": storey, "start": _xy(start), "end": _xy(end)}
        return str(self.command(body)["created"][0])

    def cantilever(self, start: Point, toward: Point, length_mm: float, storey: str = "S1") -> str:
        end = {"toward_x_mm": toward[0], "toward_y_mm": toward[1], "length": length_mm}
        body = {"type": "add_beam", "storey_id": storey, "start": _xy(start), "end": end}
        return str(self.command(body)["created"][0])

    def loop(self, *corners: Point, storey: str = "S1") -> list[str]:
        return [
            self.beam(a, b, storey) for a, b in zip(corners, corners[1:] + corners[:1], strict=True)
        ]

    def wall(self, *points: Point, storey: str = "S1") -> str:
        body = {"type": "add_wall", "storey_from": storey, "points": [_xy(p) for p in points]}
        return str(self.command(body)["created"][0])

    def slab(self, at: Point, storey: str = "S1") -> str:
        body = {"type": "add_slab", "storey_id": storey, "at": _xy(at)}
        return str(self.command(body)["created"][0])

    def cantilever_slab(self, beam: str, toward: Point, projection_mm: float) -> str:
        body = {
            "type": "add_cantilever_slab",
            "storey_id": "S1",
            "support": beam,
            "projection": projection_mm,
            "toward_x_mm": toward[0],
            "toward_y_mm": toward[1],
        }
        return str(self.command(body)["created"][0])

    def soil(self, **fields: Any) -> str:
        return str(self.command({"type": "add_soil", **SOIL, **fields})["created"][0])

    def pads(self, columns: list[str], soil: str) -> None:
        body = {"type": "add_foundation", "foundation_type": "pad", "supports": columns}
        self.command({**body, "soil_ref": soil})

    def delete(self, *ids: str) -> None:
        self.command({"type": "delete_elements", "ids": list(ids)})

    def project(self) -> Project:
        return project_of(call(self.client, "GET", "project/grids-storeys"))


def _xy(p: Point) -> dict[str, float]:
    return {"x_mm": p[0], "y_mm": p[1]}


def issues(project: Project, rule: str) -> list[Issue]:
    return [i for i in validate(project).issues if i.rule_id == rule]


# Rule ids in the registry: support, slab and general rules.
RULE_ID_COUNT = 20

CORNERS: list[Point] = [(0, 0), (6000, 0), (6000, 4500), (0, 4500)]


@pytest.fixture
def model(tmp_path: Path) -> Model:
    client = TestClient(create_app(TOKEN))
    open_with_grid(client, tmp_path / "job.mtsd")
    return Model(client)


@pytest.fixture
def frame(model: Model) -> Model:
    """A valid one-bay frame: columns C1-C4 on Ground, beams B1-B4 (B1 along line 1), slab
    S1, a soil with a founding depth and a pad under every column."""
    columns = [model.column(c) for c in CORNERS]
    model.loop(*CORNERS)
    model.slab((3000, 2250))
    model.pads(columns, model.soil(founding_depth=1500))
    return model


def test_the_valid_frame_has_no_issues(frame: Model) -> None:
    report = validate(frame.project())
    assert report.issues == ()
    assert (report.error_count, report.warning_count, report.can_analyse) == (0, 0, True)
    assert report.summary_text == "0 errors, 0 warnings"


def test_every_rule_id_is_registered_once() -> None:
    ids = [r for rule in RULES for r in rule.rule_ids]
    assert len(ids) == len(set(ids)) == RULE_ID_COUNT


# --- beam ends ----------------------------------------------------------------------


def test_beam_end_unsupported(model: Model) -> None:
    beam = model.beam((0, 0), (6000, 0))
    found = issues(model.project(), "BEAM_END_UNSUPPORTED")
    assert [(i.severity, i.select_keys, i.storey_id) for i in found] == [
        ("error", (f"element:{beam}",), "S1"),
        ("error", (f"element:{beam}",), "S1"),
    ]
    assert found[0].message == f"{beam}: end at N1 is not supported by a column, wall or beam"
    assert found[0].fix == f"Add a column at N1, or end {beam} on a beam or wall."
    assert found[0].clause is None
    assert found[0].extent is not None
    assert (found[0].extent.min_x_mm, found[0].extent.max_x_mm) == (0, 6000)
    model.column((0, 0))
    model.column((6000, 0))
    assert issues(model.project(), "BEAM_END_UNSUPPORTED") == []


def test_two_beams_meeting_without_a_column_do_not_support_each_other(model: Model) -> None:
    model.column((0, 0))
    model.column((6000, 4500))
    model.beam((0, 0), (6000, 0))
    model.beam((6000, 0), (6000, 4500))
    found = issues(model.project(), "BEAM_END_UNSUPPORTED")
    assert len(found) == 2  # both ends at (6000, 0)


def test_a_secondary_beam_framing_into_a_beam_span_is_supported(frame: Model) -> None:
    secondary = frame.beam((3000, 0), (3000, 4500))  # both ends on B1 / B3 spans
    project = frame.project()
    assert issues(project, "BEAM_END_UNSUPPORTED") == []
    # a wall end holds a beam too
    wall_end = frame.beam((-3000, 0), (-3000, 4500))
    frame.wall((-3000, 0), (-6000, 0))
    found = issues(frame.project(), "BEAM_END_UNSUPPORTED")
    assert [i.message.split(":")[0] for i in found] == [wall_end]
    assert secondary not in {k for i in found for k in i.select_keys}


# --- cantilevers --------------------------------------------------------------------


def test_cantilever_unsupported(frame: Model) -> None:
    # 45° off C3: held by the column only (no in-line back span)
    beam = frame.cantilever((6000, 4500), (7000, 5500), 1000)
    assert issues(frame.project(), "CANTILEVER_UNSUPPORTED") == []
    frame.delete("C3")
    found = issues(frame.project(), "CANTILEVER_UNSUPPORTED")
    assert [(i.severity, i.message) for i in found] == [
        ("error", f"{beam} is a cantilever with no back span or moment support")
    ]
    assert found[0].fix == "Add an in-line back span, or a column or wall at the root."
    # its free end is not a beam end to support
    assert all(
        f"element:{beam}" not in i.select_keys
        for i in issues(frame.project(), "BEAM_END_UNSUPPORTED")
    )


# --- what columns and walls stand on --------------------------------------------------


def test_column_on_nothing_is_an_error(frame: Model) -> None:
    column = frame.column((3000, 2250), storey="S2")  # over the slab only
    (found,) = issues(frame.project(), "COLUMN_NOTHING_BELOW")
    assert (found.severity, found.select_keys, found.storey_id) == (
        "error",
        (f"element:{column}",),
        "S2",
    )
    assert found.message.startswith(f"{column} starts on First with no column, wall or beam")
    assert found.fix == f"Extend {column} down to Ground, or add a column or beam below."


def test_column_on_a_column_below_is_fine(frame: Model) -> None:
    frame.column((0, 0), storey="S2")  # on C1's node
    project = frame.project()
    for rule in ("COLUMN_NOTHING_BELOW", "COLUMN_ON_BEAM", "COLUMN_STACK_MISALIGNED"):
        assert issues(project, rule) == []


def test_transfer_column_on_a_beam_is_amber(frame: Model) -> None:
    column = frame.column((3000, 0), storey="S2")  # on B1
    (found,) = issues(frame.project(), "COLUMN_ON_BEAM")
    assert found.severity == "warning"
    assert found.select_keys == (f"element:{column}", "element:B1")
    assert found.message == f"{column} is a transfer column on B1: design B1 for the point load"
    assert validate(frame.project()).can_analyse


def test_stack_misalignment_edge_150_vs_151_mm(frame: Model) -> None:
    near = frame.column((150, 0), storey="S2")
    (found,) = issues(frame.project(), "COLUMN_STACK_MISALIGNED")
    assert found.severity == "error"
    assert found.select_keys == (f"element:{near}", "element:C1")
    assert found.message == f"{near} is 150 mm off C1 below (tolerance 150 mm)"
    frame.delete(near)
    far = frame.column((151, 0), storey="S2")
    project = frame.project()
    assert issues(project, "COLUMN_STACK_MISALIGNED") == []
    # 151 mm away it stands on B1: a transfer column
    assert [i.select_keys for i in issues(project, "COLUMN_ON_BEAM")] == [
        (f"element:{far}", "element:B1")
    ]


def test_walls_follow_the_same_rules(frame: Model) -> None:
    on_nothing = frame.wall((1000, 1000), (2000, 1000), storey="S2")
    on_beam = frame.wall((1000, 0), (5000, 0), storey="S2")
    project = frame.project()
    assert [i.select_keys for i in issues(project, "COLUMN_NOTHING_BELOW")] == [
        (f"element:{on_nothing}",)
    ]
    (transfer,) = issues(project, "COLUMN_ON_BEAM")
    assert transfer.message == f"{on_beam} is a transfer wall on B1: design B1 for the point load"


def test_no_foundation_is_amber_for_columns_and_walls(frame: Model) -> None:
    frame.delete("F1")
    wall = frame.wall((0, -2000), (6000, -2000))
    found = issues(frame.project(), "NO_FOUNDATION")
    assert [(i.severity, i.select_keys, i.storey_id) for i in found] == [
        ("warning", ("element:C1",), "S1"),
        ("warning", (f"element:{wall}",), "S1"),
    ]
    assert found[0].message == "C1 has no foundation: base designed as pinned (condition 3)"
    assert found[1].message == f"{wall} reaches the lowest storey with no foundation"
    assert found[0].fix == "Place a foundation under C1 (Foundation tool, Shift+F)."
    assert validate(frame.project()).can_analyse  # warnings only
    # a column starting above the lowest storey needs no foundation
    frame.column((0, 0), storey="S2")
    assert len(issues(frame.project(), "NO_FOUNDATION")) == 2


# --- spec rules the project model enforces itself -------------------------------------------


def test_elements_missing_a_size_are_refused_by_the_model() -> None:
    with pytest.raises(ValidationError, match="h_mm"):
        Column(id="C1", node="N1", storey_from="S1", storey_to="S1", b_mm=230)  # type: ignore[call-arg]
    with pytest.raises(ValidationError, match="b_mm"):
        Beam(id="B1", storey_id="S1", start_node="N1", end_node="N2", b_mm=0, h_mm=450)


def test_foundation_without_a_soil_is_refused_by_the_model(frame: Model) -> None:
    project = frame.project()
    pads = [e for e in project.elements if e.kind == "foundation"]
    orphan = pads[0].model_copy(update={"soil_ref": "SP9"})
    elements = tuple(orphan if e.id == orphan.id else e for e in project.elements)
    with pytest.raises(ValueError, match="SP9"):
        revalidated(project.model_copy(update={"elements": elements}))


def test_duplicate_elements_are_refused_by_the_model(frame: Model) -> None:
    project = frame.project()
    copy = next(e for e in project.elements if e.id == "B1").model_copy(update={"id": "B9"})
    with pytest.raises(ValueError, match="duplicates B1"):
        revalidated(project.model_copy(update={"elements": (*project.elements, copy)}))
