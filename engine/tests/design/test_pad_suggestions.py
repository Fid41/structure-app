"""Fixes for a failing pad (spec 22, founder): for each field the engineer gave, the smallest
value that passes and "clear the override", each re-checked. Every fix offered is applied here
as the app applies it and the pad designed again from scratch: it must pass, and the step
below it must fail. The bearing note is per code; the calc groups list Sizing first."""

from typing import Any

import pytest

from design.test_foundation_designer import founded, pads
from engine.calc_trace.schemas import CalcStepModel
from engine.codes import get_code
from engine.design.foundation_designer import FoundationDesign
from engine.model import commands as cmd
from engine.model.elements import Foundation
from engine.model.project import Project
from engine.reports.grouping import group_steps

CODES = ["BS8110", "EC2"]


def f5(project: Project) -> str:
    return next(e.id for e in project.elements if isinstance(e, Foundation) and "C5" in e.supports)


def given(code_name: str, size: Any = None, bars: Any = None) -> tuple[Project, str, Any]:
    project = founded()
    fid = f5(project)
    if size is not None:
        project = cmd.set_property(project, [fid], "size", size).project
    if bars is not None:
        project = cmd.set_property(project, [fid], "bars", bars).project
    return project, fid, pads(project, get_code(code_name))[fid]


def applied(project: Project, fid: str, data: Any, code_name: str) -> FoundationDesign:
    action = data["action"]
    assert action["kind"] == "set_property" and action["element_ids"] == [fid]
    changed = cmd.set_property(project, [fid], action["field"], action["value"]).project
    return pads(changed, get_code(code_name))[fid]


def stored(design: FoundationDesign) -> list[Any]:
    return list(design.suggestions_data)


def fixes(design: FoundationDesign) -> dict[str, Any]:
    """Each fix by its verb and field: "Increase size", "Use bars", "Clear size", …"""
    return {s["message"].split(" ")[0] + " " + s["field"]: s for s in stored(design)}


@pytest.mark.parametrize("code_name", CODES)
def test_a_too_small_plan_gets_the_smallest_passing_plan(code_name: str) -> None:
    project, fid, design = given(code_name, {"length_mm": 1200, "width_mm": 1200})
    assert design.result.status == "fail"
    found = fixes(design)
    plan = found["Increase size"]
    value = plan["action"]["value"]
    assert value["length_mm"] == value["width_mm"] and value["thickness_mm"] is None
    assert applied(project, fid, plan, code_name).result.status == "pass"
    smaller = {**value, "length_mm": value["length_mm"] - 50, "width_mm": value["width_mm"] - 50}
    assert (
        applied(
            project, fid, {"action": {**plan["action"], "value": smaller}}, code_name
        ).result.status
        == "fail"
    )
    assert set(plan["check_ids"]) == {
        s.id for s in design.result.steps if s.check and s.check.status == "fail"
    }
    clear = found["Clear size"]
    assert clear["action"]["value"] is None
    assert applied(project, fid, clear, code_name).result.status == "pass"
    assert [s.message for s in design.result.suggestions] == [s["message"] for s in stored(design)]


@pytest.mark.parametrize("code_name", CODES)
def test_a_too_thin_pad_gets_the_thinnest_passing_thickness(code_name: str) -> None:
    project, fid, design = given(code_name, {"thickness_mm": 300})
    assert design.result.status == "fail"
    deeper = fixes(design)["Increase size"]
    h = deeper["action"]["value"]["thickness_mm"]
    assert h > 300 and deeper["action"]["value"]["length_mm"] is None
    assert applied(project, fid, deeper, code_name).result.status == "pass"
    less = {"length_mm": None, "width_mm": None, "thickness_mm": h - 50}
    assert (
        applied(
            project, fid, {"action": {**deeper["action"], "value": less}}, code_name
        ).result.status
        == "fail"
    )


@pytest.mark.parametrize("code_name", CODES)
def test_light_bars_get_the_least_steel_that_passes(code_name: str) -> None:
    project, fid, design = given(code_name, bars={"x": "Y12 @ 300", "y": None})
    assert design.result.status == "fail"
    found = fixes(design)
    bars = found["Use bars"]
    new_x = bars["action"]["value"]["x"]
    assert bars["action"]["value"]["y"] is None
    assert applied(project, fid, bars, code_name).result.status == "pass"
    area = 3.14159 * new_x["diameter_mm"] ** 2 / 4 / new_x["spacing_mm"]
    assert area > 3.14159 * 12**2 / 4 / 300
    clear = found["Clear bars"]
    assert applied(project, fid, clear, code_name).result.status == "pass"


def test_no_fixes_for_a_passing_or_auto_pad() -> None:
    project = founded()
    for design in pads(project, get_code("BS8110")).values():
        assert design.result.status == "pass" and design.suggestions_data == ()


def test_bearing_note_per_code() -> None:
    bs = pads(founded(), get_code("BS8110"))
    ec2 = pads(founded(), get_code("EC2"))
    fid = f5(founded())
    bs_q = next(s for s in bs[fid].result.steps if s.id.endswith("sls1.q_max"))
    ec2_q = next(s for s in ec2[fid].result.steps if s.id.endswith("sls1.q_max"))
    assert bs_q.clause == (
        "Allowable bearing pressure checked at service loads (permissible stress); "
        "EN 1997 not applied"
    )
    assert "EN 1997 partial factors not applied" in ec2_q.clause


def test_sizing_is_the_first_calc_group() -> None:
    fid = f5(founded())
    steps = pads(founded(), get_code("BS8110"))[fid].result.steps
    models = [CalcStepModel.from_domain(s) for s in steps]
    assert next(name for name, _ in group_steps(models)) == "sizing"
