"""Column suggestions and the column-below dependency (spec 20 step 2b, unit 5.3).

Every suggestion is applied as the app applies it (the set_property command, or the project
setting) and the building designed again from scratch (takedown included): the column must
then pass. Sizes are the smallest 25 mm step that passes (one step less fails).
"""

import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import JsonValue

from engine.analysis.dependencies import input_hashes
from engine.analysis.takedown import takedown
from engine.api import create_app
from engine.api.auth import TOKEN_HEADER
from engine.codes import get_code
from engine.codes.base import DesignCode
from engine.design.column_actions import column_actions
from engine.design.column_designer import ColumnDesign, column_fixes, design_columns
from engine.design.column_rules import column_rules
from engine.design.column_suggestions import Fix, _actions_at
from engine.model import commands as cmd
from engine.model.elements import Column
from engine.model.project import Project, revalidated
from fixtures.building_4storey import build as building_4storey

BS = get_code("BS8110")
EC2 = get_code("EC2")


def column(project: Project, code: DesignCode, column_id: str) -> ColumnDesign:
    found = {d.element_id: d for d in design_columns(project, code, takedown(project, code))}
    return found[column_id]


def fixes_of(project: Project, code: DesignCode, column_id: str) -> tuple[Fix, ...]:
    """Worked out on demand, as when the column's calc is opened."""
    return column_fixes(project, code, takedown(project, code), column_id)


def applied(project: Project, action: JsonValue) -> Project:
    """The edit as the app sends it: set_property (checked by the model) or a setting."""
    assert isinstance(action, dict)
    if action["kind"] == "set_property":
        ids, field = action["element_ids"], action["field"]
        assert isinstance(ids, list) and isinstance(field, str)
        edited = cmd.set_property(project, [str(i) for i in ids], field, action["value"])
        return revalidated(edited.project)
    section, field = str(action["field"]).split(".")
    group = getattr(project.settings, section).model_copy(update={field: action["value"]})
    return project.model_copy(
        update={"settings": project.settings.model_copy(update={section: group})}
    )


def frame() -> Project:
    """The recorded design session's frame before the h edit (C1 230 × 230, B1 230 × 250)."""
    from api.test_ui_fixture_design import STEPS

    client = TestClient(create_app("t"))
    headers = {TOKEN_HEADER: "t"}
    path = Path(tempfile.mkdtemp()) / "job.mtsd"
    client.post("/api/v1/project/create", json={"path": str(path)}, headers=headers)
    for name, method, route, body, _ in STEPS:
        if name == "load":
            break
        client.request(method, f"/api/v1/{route}", json=body, headers=headers)
    project = client.app.state.project_session.project  # type: ignore[attr-defined]
    client.post("/api/v1/project/close", headers=headers)
    assert isinstance(project, Project)
    return project


@pytest.mark.parametrize(
    ("code", "sizes"), [(BS, {"b_mm": 250.0, "h_mm": 575.0}), (EC2, {"b_mm": 275.0, "h_mm": 350.0})]
)
def test_every_size_fix_of_the_end_column_passes_once_applied(
    code: DesignCode, sizes: dict[str, float]
) -> None:
    """C1 (230 × 230) fails under B1's sub-frame moment; no bars fit a 230 square (4Y32 is
    6.08 % > 6 %), so the fixes are b and h. Each, applied, passes; one step less fails."""
    project = frame()
    c1 = column(project, code, "C1")
    assert c1.result.status == "fail"
    c1_fixes = fixes_of(project, code, "C1")
    found = {s.field: (s.proposed_value, action) for s, action in c1_fixes}
    assert {f: v for f, (v, _) in found.items() if f in sizes} == sizes
    for field, (_value, action) in found.items():
        assert column(applied(project, action), code, "C1").result.status == "pass", field
    for field, value in sizes.items():
        smaller = cmd.set_property(project, ["C1"], field, value - 25.0).project
        assert column(revalidated(smaller), code, "C1").result.status == "fail", field
    assert all(s.check_ids for s, _ in c1_fixes)
    assert c1.result.suggestions == ()  # the Design job stores none (founder)


def test_bars_fix_is_for_the_failing_storey_only_and_passes() -> None:
    """C5 given 4Y16 at L1 fails there only (BS 8110); the bars fix sets L1 alone."""
    project = revalidated(
        cmd.set_property(building_4storey(), ["C5"], "bars", {"L1": "4Y16"}).project
    )
    c5 = column(project, BS, "C5")
    assert [s.section.status for s in c5.storeys] == ["fail", "pass", "pass", "pass"]
    c5_fixes = fixes_of(project, BS, "C5")
    fixes = {s.field: (s, action) for s, action in c5_fixes}
    bars, action = fixes["bars"]
    assert bars.message == "Use 8Y16 at L1 (from 4Y16)"
    assert action == {
        "kind": "set_property",
        "element_ids": ["C5"],
        "field": "bars",
        "value": {"L1": "8Y16"},
    }
    failing = {
        st.id for st in c5.storeys[0].section.steps if st.check and st.check.status == "fail"
    }
    assert set(bars.check_ids) == failing
    for suggestion, act in c5_fixes:
        again = column(applied(project, act), BS, "C5")
        assert again.result.status == "pass", suggestion.message
    after = applied(project, action)
    kept = next(e for e in after.elements if isinstance(e, Column) and e.id == "C5")
    assert [(b.storey_id, b.count, b.diameter_mm) for b in kept.bars] == [("L1", 8, 16.0)]


@pytest.mark.parametrize(
    ("code", "grade"),
    [(BS, ("bs8110.fcu_MPa", 40.0, "C40 (from C30)")), (EC2, ("ec2.fck_MPa", 35.0, "C35/45"))],
)
def test_grade_fix_goes_to_the_setting_and_passes(
    code: DesignCode, grade: tuple[str, float, str]
) -> None:
    bars = "4Y16" if code is BS else "4Y12"
    project = revalidated(
        cmd.set_property(building_4storey(), ["C5"], "bars", {"L1": bars}).project
    )
    setting, value, text = grade
    found = next((s, a) for s, a in fixes_of(project, code, "C5") if s.field == setting)
    assert found[0].proposed_value == value and text in found[0].message
    assert found[1] == {"kind": "settings", "field": setting, "value": value}
    assert column(applied(project, found[1]), code, "C5").result.status == "pass"


def test_a_passing_column_has_no_suggestions() -> None:
    for code in (BS, EC2):
        project = building_4storey()
        result = takedown(project, code)
        columns = [e.id for e in project.elements if isinstance(e, Column)]
        assert all(not column_fixes(project, code, result, c) for c in columns)


def test_size_recheck_adds_the_columns_own_self_weight() -> None:
    """C5 b 300 → 400 on the 4-storey building: added area 30 000 mm², 24 kN/m³, carried
    from each storey up (L1: 4 × 3000 mm): ΔGk at L1 = 30 000 × 24e-6 × 12 000 = 8 640 N;
    Nmax rises by 1.4 × 8.64 = 12.096 kN, Nmin by 1.0 × 8.64 kN (BS 8110)."""
    project = building_4storey()
    result = takedown(project, BS)
    c5 = next(e for e in project.elements if isinstance(e, Column) and e.id == "C5")
    bigger = c5.model_copy(update={"b_mm": 400.0})
    before = {a.storey_id: a for a in column_actions(project, BS, result, only="C5")}
    after = {a.storey_id: a for a in _actions_at(project, BS, result, c5, bigger)}
    for storey, floors in (("L1", 4), ("L4", 1)):
        added = 30_000 * 24e-6 * 3000 * floors
        nmax = [x.N_N for x in after[storey].axial], [x.N_N for x in before[storey].axial]
        assert nmax[0][0] - nmax[1][0] == pytest.approx(1.4 * added)
        assert nmax[0][1] - nmax[1][1] == pytest.approx(1.0 * added)
    # the new stiffness is used: a stiffer column takes a larger share at the joint
    assert abs(after["L1"].y.top_Nmm) > abs(before["L1"].y.top_Nmm)
    assert column_rules(project, BS).grade_setting == "bs8110.fcu_MPa"


def test_the_column_below_size_marks_the_column_above_only() -> None:
    """C5 split at L2/L3: changing the lower column's size reaches the upper column's hash
    (its sub-frame uses the column below's stiffness); the upper column's size reaches the
    lower one through the load, as before."""
    base = building_4storey()
    c5 = next(e for e in base.elements if isinstance(e, Column) and e.id == "C5")
    lower = cmd.set_property(base, ["C5"], "storey_to", "L2").project
    split = cmd.add_column(lower, c5.node, "L3", "L4", b_mm=300, h_mm=300)
    project = revalidated(split.project)
    upper = split.created[0]
    before = input_hashes(project)
    resized = input_hashes(revalidated(cmd.set_property(project, ["C5"], "b_mm", 350).project))
    changed = {k for k in before if before[k] != resized[k]}
    assert upper in changed and "C5" in changed
    overridden = cmd.set_property(project, ["C5"], "bars", {"L1": "8Y20"}).project
    again = input_hashes(revalidated(overridden))
    assert {k for k in before if before[k] != again[k]} == {"C5"}  # design-only: not above
