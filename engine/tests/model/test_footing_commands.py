"""Turning pads into combined and strap footings (spec 22 step 2d): one undoable command
each, offered by the model check's foundation warnings with the reason when not possible.

4-storey building, pads under all 9 columns: C1 (0, 0), C2 (0, 4500), C4 (6000, 0),
C5 (6000, 4500), C7 (12000, 0)."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from analysis.test_run_results import HEADERS, TOKEN, saved
from design.test_foundation_designer import founded
from engine.analysis.dependencies import input_hashes
from engine.analysis.run_results import output_of, with_designs
from engine.analysis.takedown import takedown
from engine.api import create_app
from engine.codes import get_code
from engine.design.column_designer import design_columns
from engine.design.foundation_designer import design_foundations
from engine.model import commands as cmd
from engine.model import footing_commands as footings
from engine.model.elements import Column, Foundation
from engine.model.project import Project
from engine.validation.rules import validate
from loads.test_self_weight import ok


def pad_of(project: Project, column_id: str) -> str:
    return next(
        e.id for e in project.elements if isinstance(e, Foundation) and e.supports == (column_id,)
    )


def foundation_on(project: Project, column_id: str) -> Foundation:
    return next(
        e for e in project.elements if isinstance(e, Foundation) and column_id in e.supports
    )


def test_combine_pads_is_one_combined_footing_on_the_same_soil() -> None:
    p = founded()
    ids = (pad_of(p, "C1"), pad_of(p, "C2"))
    applied = footings.combine_pads(p, ids)
    after = ok(applied)
    f = foundation_on(after, "C1")
    assert f.foundation_type == "combined" and f.supports == ("C1", "C2") and f.soil_ref == "SP1"
    assert applied.label == f"Use a combined footing for {ids[0]} + {ids[1]}"
    assert sum(isinstance(e, Foundation) for e in after.elements) == 8


def test_combine_pads_refusals() -> None:
    p = founded()
    p = ok(
        cmd.add_soil(p, {"name": "Clay", "bearing_capacity_kPa": 100, "unit_weight_kN_per_m3": 18})
    )
    f1, f2, f4 = (pad_of(p, c) for c in ("C1", "C2", "C4"))
    on_clay = ok(cmd.set_property(p, [f2], "soil_ref", "SP2"))
    with pytest.raises(cmd.CommandError, match="sit on different soils \\(SP1, SP2\\)"):
        footings.combine_pads(on_clay, (f1, f2))
    combined = ok(footings.combine_pads(p, (f1, f2)))
    f = foundation_on(combined, "C1").id
    with pytest.raises(cmd.CommandError, match=f"{f} is a combined footing: only pads"):
        footings.combine_pads(combined, (f, f4))
    with pytest.raises(cmd.CommandError, match="takes two pads"):
        footings.combine_pads(p, (f1,))


def test_use_strap_takes_the_nearest_inward_column_and_both_pads() -> None:
    """C4 at a -y boundary: inward +y; C5 (4500 mm) is the nearest column in that direction."""
    p = ok(cmd.set_property(founded(), ["C4"], "boundary_side", "-y"))
    pads = {pad_of(p, "C4"), pad_of(p, "C5")}
    applied = footings.use_strap(p, pad_of(p, "C4"))
    after = ok(applied)
    f = foundation_on(after, "C4")
    assert f.foundation_type == "strap" and f.supports == ("C4", "C5")
    assert applied.label == "Use a strap footing for C4 + C5"
    assert not pads & {e.id for e in after.elements if isinstance(e, Foundation) and e.id != f.id}


def test_use_strap_refused_when_the_partner_is_on_a_combined_footing() -> None:
    p = ok(cmd.set_property(founded(), ["C4"], "boundary_side", "-y"))
    p = ok(footings.combine_pads(p, (pad_of(p, "C5"), pad_of(p, "C6"))))
    combined = foundation_on(p, "C5").id
    reason = f"C5 already sits on combined footing {combined}: a strap needs its pad"
    assert footings.strap_refusal(p, pad_of(p, "C4")) == reason
    with pytest.raises(cmd.CommandError, match=reason):
        footings.use_strap(p, pad_of(p, "C4"))


def test_use_strap_refused_with_no_column_inside_the_boundary() -> None:
    """C4 at a +y boundary: inward is -y, where there is no column."""
    p = ok(cmd.set_property(founded(), ["C4"], "boundary_side", "+y"))
    assert footings.strap_refusal(p, pad_of(p, "C4")) == (
        "no column inside C4's boundary within 10° of its normal"
    )


def test_boundary_warning_carries_the_strap_action() -> None:
    p = ok(cmd.set_property(founded(), ["C4"], "boundary_side", "-y"))
    issue = next(i for i in validate(p).issues if i.rule_id == "BOUNDARY_COLUMN_ON_PAD")
    assert issue.action is not None
    assert issue.action.label == "Use a strap footing"
    assert issue.action.command == {"type": "use_strap", "id": pad_of(p, "C4")}
    assert issue.action.disabled_reason is None
    blocked = ok(footings.combine_pads(p, (pad_of(p, "C5"), pad_of(p, "C6"))))
    issue = next(i for i in validate(blocked).issues if i.rule_id == "BOUNDARY_COLUMN_ON_PAD")
    assert issue.action is not None and "already sits on combined footing" in str(
        issue.action.disabled_reason
    )


def designed(project: Project) -> Project:
    code = get_code("BS8110")
    result = takedown(project, code)
    columns = design_columns(project, code, result)
    found = design_foundations(project, code, columns, result)
    run = with_designs(output_of(project, result, input_hashes(project)), (*columns, *found))
    return project.model_copy(update={"results": run.results})


def test_close_pads_carry_the_combine_action() -> None:
    p = founded()
    p = ok(cmd.edit_soil(p, "SP1", {"founding_depth_mm": 1500}))
    gap = p.settings.foundation_detailing.model_copy(update={"min_gap_mm": 5000})
    p = p.model_copy(
        update={"settings": p.settings.model_copy(update={"foundation_detailing": gap})}
    )
    issue = next(i for i in validate(designed(p)).issues if i.rule_id == "FOOTING_TOO_CLOSE")
    assert issue.action is not None and issue.action.disabled_reason is None
    command = issue.action.command
    ids = command["ids"]
    assert command["type"] == "combine_pads" and isinstance(ids, list)
    assert issue.action.label == f"Use a combined footing for {ids[0]} + {ids[1]}"


def test_commands_through_the_api_are_one_undo_step(tmp_path: Path) -> None:
    p = ok(cmd.set_property(founded(), ["C4"], "boundary_side", "-y"))
    c = TestClient(create_app(TOKEN))
    assert c.post(
        "/api/v1/project/open", json={"path": str(saved(tmp_path, p))}, headers=HEADERS
    ).is_success
    pads = [pad_of(p, "C1"), pad_of(p, "C2")]
    one: Any = c.post(
        "/api/v1/commands", json={"type": "combine_pads", "ids": pads}, headers=HEADERS
    ).json()
    assert one["history"]["undo_label"] == f"Use a combined footing for {pads[0]} + {pads[1]}"
    two: Any = c.post(
        "/api/v1/commands", json={"type": "use_strap", "id": pad_of(p, "C4")}, headers=HEADERS
    ).json()
    assert two["history"]["undo_label"] == "Use a strap footing for C4 + C5"
    c.post("/api/v1/undo", headers=HEADERS)
    undone: Any = c.post("/api/v1/undo", headers=HEADERS).json()
    kinds = [
        e["foundation_type"] for e in undone["project"]["elements"] if e["kind"] == "foundation"
    ]
    assert kinds == ["pad"] * 9
    refused = c.post(
        "/api/v1/commands", json={"type": "combine_pads", "ids": pads[:1]}, headers=HEADERS
    )
    assert refused.status_code == 422 and "two pads" in refused.text
    report: Any = c.post("/api/v1/validate", headers=HEADERS).json()
    action = next(i for i in report["issues"] if i["rule_id"] == "BOUNDARY_COLUMN_ON_PAD")["action"]
    assert action == {
        "label": "Use a strap footing",
        "command": {"type": "use_strap", "id": pad_of(p, "C4")},
        "disabled_reason": None,
    }
    c.post("/api/v1/project/close", headers=HEADERS)


def test_strap_view_tops_follow_the_pads_and_the_beam() -> None:
    from engine.model.foundation_geometry import foundation_plans

    p = ok(cmd.set_property(founded(), ["C4"], "boundary_side", "-y"))
    p = designed(ok(footings.use_strap(p, pad_of(p, "C4"))))
    plan = next(x for x in foundation_plans(p) if x.foundation.foundation_type == "strap")
    design: Any = next(r.data["design"] for r in p.results if r.element_id == plan.foundation.id)
    (_, _, h1), (_, _, h2) = design["pads"]
    assert plan.outline_tops_mm == (
        plan.bottom_mm + h1,
        plan.bottom_mm + h2,
        plan.bottom_mm + design["beam_mm"][1],
    )
    assert isinstance(next(e for e in p.elements if e.id == "C4"), Column)


def test_undo_of_a_designed_combine_keeps_the_view(tmp_path: Path) -> None:
    """Found in the real-app check: after designing a combined footing F1 (C1 + C2), undoing the
    combine gives F1 back as a pad that still holds the combined result until the re-run; its
    stored design of another kind is not drawn (the view crashed with UnboundLocalError)."""
    from analysis.test_run_results import opened
    from engine.api.v1.grids_storeys import model_view
    from engine.model.foundation_geometry import foundation_plans

    session = opened(saved(tmp_path, founded()))

    def design() -> None:
        p = session.current().project
        code = get_code("BS8110")
        result = takedown(p, code)
        columns = design_columns(p, code, result)
        found = design_foundations(p, code, columns, result)
        session.apply_run(with_designs(output_of(p, result, input_hashes(p)), (*columns, *found)))

    design()
    p = session.current().project
    session.apply("combine", footings.combine_pads(p, (pad_of(p, "C1"), pad_of(p, "C2"))).project)
    design()
    session.undo()
    undone = session.current().project
    assert model_view(undone).foundations  # no crash
    f1 = next(x for x in foundation_plans(undone) if x.foundation.id == "F1")
    assert f1.foundation.foundation_type == "pad"
    assert f1.size_mm is None and f1.roles == ("footing",)  # the combined design is not drawn
