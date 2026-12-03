"""Building-beam suggestions work (spec 18 follow-up, founder): for failing beams of every
kind (deflection, flexure, shear, bar spacing, too little steel in one layer; both codes),
each offered
suggestion is applied to the model as the app applies it, the building is analysed and
designed again, and the checks the suggestion targets pass. A suggestion that cannot
promise that says so: its message carries "Partial:", and then a targeted check does
still fail. Every failing beam is offered at least one full fix."""

from collections.abc import Callable
from typing import Any

import pytest
from pydantic import JsonValue

from design.test_beam_designer import designed, line_frame, with_code
from engine.design.beam_suggestion_check import PARTIAL_PREFIX
from engine.loads import commands as load_cmd
from engine.model import commands as cmd
from engine.model.project import Project
from engine.model.settings import ProjectSettings
from fixtures.building_4storey import build
from loads.test_self_weight import ok


def shallow(code: str) -> Project:
    """Span/depth, flexure and shear fails: B1 230 × 250 beside a 300 × 600 B2."""
    project = ok(cmd.set_property(line_frame(code), ["B1"], "h_mm", 250))
    return ok(cmd.set_property(project, ["B1"], "b_mm", 230))


def heavy(code: str) -> Project:
    """Shear crushing and steel fails: a 200 wide B2 under 250 kN/m imposed load."""
    project = ok(load_cmd.add_line_loads(line_frame(code), ["B2"], "imposed", 250.0))
    return ok(cmd.set_property(project, ["B2"], "b_mm", 200))


def crowded(code: str) -> Project:
    """Bar spacing: the engineer's 5Y25 in the 230 web of B1 of the 4-storey building."""
    five_y25: JsonValue = {"bottom": {"count": 5, "diameter_mm": 25}}
    return ok(cmd.set_property(with_code(build(), code), ["B1"], "bars", five_y25))


def one_layer_at_b3(code: str, count: int, phi: float, largest_mm: float) -> Project:
    """The engineer's one layer at B3's support B, too little steel (BS 8110 needs 1537 mm²
    there, EC2 1232 mm²), with the largest bar `largest_mm`: the fix is a second layer."""
    project = with_code(build(), code)
    data = project.settings.model_dump()
    data["beam_detailing"]["max_main_bar_mm"] = largest_mm
    project = project.model_copy(update={"settings": ProjectSettings.model_validate(data)})
    top: JsonValue = {"top_end": {"count": count, "diameter_mm": phi}}
    return ok(cmd.set_property(project, ["B3"], "bars", top))


CASES: dict[str, Callable[[], Project]] = {
    "BS8110 shallow": lambda: shallow("BS8110"),
    "EC2 shallow": lambda: shallow("EC2"),
    "BS8110 heavy": lambda: heavy("BS8110"),
    "EC2 heavy": lambda: heavy("EC2"),
    "BS8110 crowded": lambda: crowded("BS8110"),
    "EC2 crowded": lambda: crowded("EC2"),
    "BS8110 two layers": lambda: one_layer_at_b3("BS8110", 3, 25.0, 25.0),
    "EC2 two layers": lambda: one_layer_at_b3("EC2", 3, 20.0, 20.0),
}


def applied(project: Project, action: dict[str, Any]) -> Project:
    """The edit as the app makes it: a property on beams, or a project setting."""
    if action["kind"] == "settings":
        data = project.settings.model_dump()
        group, field = action["field"].split(".")
        data[group][field] = action["value"]
        return project.model_copy(update={"settings": ProjectSettings.model_validate(data)})
    assert action["kind"] == "set_property"
    return ok(cmd.set_property(project, action["element_ids"], action["field"], action["value"]))


def key(step_id: str) -> str:
    return step_id.split(".", 2)[2]  # without the beam id: who designs a support can change


def failing_keys(project: Project, line_id: str) -> set[str]:
    """Failing checks of one beam line ("support B" names a place on its own line)."""
    return {
        key(s.id)
        for d in designed(project).values()
        if d.line_id == line_id
        for s in d.result.steps
        if s.check is not None and s.check.status == "fail"
    }


@pytest.mark.parametrize("case", list(CASES))
def test_every_suggestion_fixes_what_it_targets_or_says_partial(case: str) -> None:
    project = CASES[case]()
    beams = designed(project)
    failing = [d for d in beams.values() if d.result.status == "fail"]
    assert failing
    outcomes: dict[str, set[str]] = {}
    for d in failing:
        full = 0
        for s in d.suggestions_data:
            assert isinstance(s, dict) and s["action"] is not None, s
            action = s["action"]
            assert isinstance(action, dict)
            name = repr((d.line_id, sorted(action.items())))
            if name not in outcomes:
                outcomes[name] = failing_keys(applied(project, action), d.line_id)
            check_ids = s["check_ids"]
            assert isinstance(check_ids, list) and check_ids
            still = {key(str(i)) for i in check_ids} & outcomes[name]
            message = str(s["message"])
            if s.get("partial"):
                assert PARTIAL_PREFIX in message and still, message
            else:
                assert PARTIAL_PREFIX not in message
                assert not still, (message, still)
                full += 1
        assert full, f"{d.beam_id} has no full fix"
