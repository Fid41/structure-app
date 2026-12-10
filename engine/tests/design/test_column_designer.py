"""Columns in the building (spec 20 step 2a, unit 5.3): settings, per-storey overrides,
`ColumnRules`, the designer, stored base data, column-only out of date, speed."""

import time

import pytest
from pydantic import ValidationError

from engine.analysis.dependencies import input_hashes
from engine.analysis.takedown import takedown
from engine.codes import get_code
from engine.codes.base import DesignCode
from engine.codes.bs8110.beam_detailing import DetailingInputs
from engine.codes.bs8110.code import BS8110
from engine.codes.bs8110.column import ColumnMaterials
from engine.codes.bs8110.column_detailing import design_column_section as bs_design
from engine.codes.ec2.beam import EC2BeamMaterials
from engine.codes.ec2.beam_detailing import EC2DetailingInputs
from engine.codes.ec2.code import EC2 as EC2_CLASS
from engine.codes.ec2.column_detailing import design_column_section as ec2_design
from engine.design.column_actions import column_actions
from engine.design.column_designer import ColumnDesign, column_fixes, design_columns
from engine.model import commands as cmd
from engine.model.commands import CommandError
from engine.model.project import Project, revalidated
from engine.model.settings import ColumnDetailing, ProjectSettings, design_only_kinds
from fixtures.building_4storey import build as building_4storey
from loads.test_self_weight import ok

BS_CODE = get_code("BS8110")
EC2_CODE = get_code("EC2")
assert isinstance(BS_CODE, BS8110) and isinstance(EC2_CODE, EC2_CLASS)
BS: BS8110 = BS_CODE
EC2: EC2_CLASS = EC2_CODE


def designs(project: Project, code: DesignCode) -> dict[str, ColumnDesign]:
    return {d.element_id: d for d in design_columns(project, code, takedown(project, code))}


@pytest.mark.parametrize("code", [BS, EC2], ids=["BS8110", "EC2"])
def test_every_storey_equals_the_code_design_fed_the_same_actions(code: DesignCode) -> None:
    """The 4-storey building: 9 columns × 4 storeys, each storey the code's
    `design_column_section` with the project's materials, cover and column detailing."""
    project = building_4storey()
    s = project.settings
    result = takedown(project, code)
    found = {d.element_id: d for d in design_columns(project, code, result)}
    assert len(found) == 9
    d = s.column_detailing
    for a in column_actions(project, code, result):
        storey = next(x for x in found[a.column_id].storeys if x.storey_id == a.storey_id)
        if code is BS:
            inputs = DetailingInputs(
                s.covers.column_mm, d.link_mm, d.aggregate_mm, s.bs8110.exposure,
                d.min_bar_mm, s.bar_mark, d.max_bar_mm,
            )  # fmt: skip
            direct = bs_design(
                300, 300, ColumnMaterials(s.bs8110.fcu_MPa, s.bs8110.fy_MPa), a, inputs, BS
            )
            links = direct.links.label
        else:
            ec2_inputs = EC2DetailingInputs(
                s.covers.column_mm, d.link_mm, d.aggregate_mm, d.min_bar_mm,
                s.ec2.delta_c_dev_mm, s.bar_mark, d.max_bar_mm,
            )  # fmt: skip
            materials = EC2BeamMaterials(s.ec2.fck_MPa, s.ec2.fyk_MPa)
            ec2_direct = ec2_design(300, 300, materials, a, ec2_inputs, EC2, d.creep_ratio)
            direct, links = ec2_direct, ec2_direct.links.label  # type: ignore[assignment]
        assert storey.section.steps == direct.steps
        assert (storey.section.bars_label, storey.section.links_label) == (direct.bars_label, links)
        assert storey.section.utilisation == direct.utilisation
    assert {d.result.status for d in found.values()} == {"pass"}


def test_trace_holds_takedown_actions_and_design_of_every_storey() -> None:
    c5 = designs(building_4storey(), BS)["C5"]
    ids = [s.id for s in c5.result.steps]
    for storey in ("L1", "L2", "L3", "L4"):
        assert any(f".takedown.{storey}." in i for i in ids)
        assert any(i.startswith(f"column.C5.actions.{storey}.") for i in ids)
        assert any(i.startswith(f"column.C5.design.{storey}.") for i in ids)
        assert any(i.startswith(f"column.C5.detailing.{storey}.") for i in ids)
    assert len(ids) == len(set(ids))


def test_stored_storeys_and_base_for_the_pad() -> None:
    """Base data = the takedown section at L1 (internal C5: Gk 834.44, Qk 291.82, Qk,reduced
    238.76 kN, hand takedown) and the 20-1b base moments (½ the ground column's top)."""
    project = building_4storey()
    result = takedown(project, BS)
    c5 = next(d for d in design_columns(project, BS, result) if d.element_id == "C5")
    stored = c5.stored()
    base = stored["base"]
    assert isinstance(base, dict)
    axial = base["axial"]
    assert isinstance(axial, list)
    assert base["gk_kN"] == pytest.approx(834.44, rel=0.002)
    assert base["qk_reduced_kN"] == pytest.approx(238.76, rel=0.002)
    actions = next(
        a for a in column_actions(project, BS, result) if (a.column_id, a.storey_id) == ("C5", "L1")
    )
    assert base["Mx_kNm"] == pytest.approx(actions.x.bottom_Nmm / 1e6)
    assert base["My_kNm"] == pytest.approx(actions.y.bottom_Nmm / 1e6)
    assert [a["case"] for a in axial if isinstance(a, dict)] == ["Nmax", "Nmin"]
    rows = stored["storeys"]
    assert isinstance(rows, list)
    named = [r for r in rows if isinstance(r, dict)]
    assert [r["storey_id"] for r in named] == ["L1", "L2", "L3", "L4"]
    assert {"N_kN", "Mx_kNm", "My_kNm", "slender", "bars", "links", "utilisation"} <= set(named[0])
    assert designs(project, BS)["C5"].base is not None
    upper = next(s for s in c5.storeys if s.storey_id == "L4")
    assert not upper.actions.is_base


def test_overrides_are_per_storey_and_checked_as_given() -> None:
    project = building_4storey()
    p = ok(cmd.set_property(project, ["C5"], "bars", {"L1": "12Y20"}))
    p = ok(cmd.set_property(p, ["C5"], "link_mm", {"L2": 10}))
    c5 = designs(p, BS)["C5"]
    by = {s.storey_id: s.section for s in c5.storeys}
    assert (by["L1"].bars_label, by["L1"].engineer_bars) == ("12Y20", True)
    assert not by["L2"].engineer_bars and by["L2"].links_label.startswith("φ10 @")
    assert by["L3"].links_label.startswith("φ8 @")
    cleared = ok(cmd.set_property(p, ["C5"], "bars", {"L1": None}))
    assert next(e for e in cleared.elements if e.id == "C5").bars == ()  # type: ignore[union-attr]


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ({"L1": "8Y14"}, "14"),
        ({"L1": "4Y10"}, "at least 12"),
        ({"L1": "3Y20"}, "count"),
        ({"L1": "3Y25 / 2Y16"}, "one size in one ring"),
        ("8Y20", "storey id"),
    ],
)
def test_bad_overrides_are_refused(value: object, message: str) -> None:
    with pytest.raises(CommandError, match=message):
        cmd.set_property(building_4storey(), ["C5"], "bars", value)  # type: ignore[arg-type]


def test_an_override_on_a_storey_the_column_does_not_span_is_refused() -> None:
    edited = cmd.set_property(building_4storey(), ["C5"], "bars", {"L9": "8Y20"}).project
    with pytest.raises(ValueError, match="C5 does not span storey L9"):
        revalidated(edited)  # the model check every command goes through in the API


def test_column_detailing_settings() -> None:
    d = ColumnDetailing()
    assert (d.creep_ratio, d.min_bar_mm, d.max_bar_mm, d.link_mm, d.aggregate_mm) == (
        2.0, 16.0, 32.0, 8.0, 20.0,
    )  # fmt: skip
    with pytest.raises(ValidationError, match="smallest column bar"):
        ColumnDetailing(min_bar_mm=10)  # the code minimum 12 is a hard limit
    with pytest.raises(ValidationError, match="must not be smaller"):
        ColumnDetailing(min_bar_mm=25, max_bar_mm=20)
    with pytest.raises(ValidationError):
        ColumnDetailing(creep_ratio=-1)
    old = ProjectSettings()
    changed = old.model_copy(update={"column_detailing": ColumnDetailing(min_bar_mm=20)})
    assert changed.design_basis() != old.design_basis()
    assert design_only_kinds(old, changed) == frozenset({"column"})
    both = changed.model_copy(update={"slab_detailing": changed.slab_detailing.model_copy(
        update={"max_bar_mm": 20.0})})  # fmt: skip
    assert design_only_kinds(old, both) == frozenset({"column", "slab"})
    assert design_only_kinds(old, old.model_copy(update={"code": "EC2"})) is None


def test_column_inputs_change_only_column_hashes() -> None:
    """Column detailing and per-storey overrides are design-only: the column's hash changes,
    the pads under it and everything else keep theirs."""
    project = building_4storey()
    before = input_hashes(project)
    settings = project.settings.model_copy(update={"column_detailing": ColumnDetailing(link_mm=10)})
    after = input_hashes(project.model_copy(update={"settings": settings}))
    changed = {k for k in before if before[k] != after[k]}
    assert changed == {e.id for e in project.elements if e.kind == "column"}
    overridden = input_hashes(ok(cmd.set_property(project, ["C5"], "bars", {"L1": "8Y20"})))
    assert {k for k in before if before[k] != overridden[k]} == {"C5"}


def test_session_marks_only_columns_on_a_column_setting(tmp_path: object) -> None:
    from analysis.test_dependencies import with_pads
    from analysis.test_run_results import opened, saved

    project = with_pads(building_4storey())
    results = tuple(
        r.model_copy(update={"status": "pass", "run_status": "pass"})
        for r in _analysed(project).results
    )
    session = opened(saved(tmp_path, project.model_copy(update={"results": results})))  # type: ignore[arg-type]
    settings = session.current().project.settings
    marked = session.update_settings(
        settings.model_copy(update={"column_detailing": ColumnDetailing(min_bar_mm=20)})
    )
    status = {r.element_id: r.status for r in session.current().project.results}
    columns = {e.id for e in project.elements if e.kind == "column"}
    assert marked == len(columns)
    assert {k for k, v in status.items() if v == "out_of_date"} == columns
    session.close()


def _analysed(project: Project) -> Project:
    from engine.analysis.run_results import analysis_output

    return project.model_copy(update={"results": analysis_output(project, BS).results})


@pytest.mark.timing
def test_fifteen_storey_columns_design_under_30_s(building_15storey: Project) -> None:
    """735 column-storeys (15 storeys), no suggestions (founder: worked out on demand); bound
    30 s best of 3, measured 6.7 s idle, 12-14 s with other load on the machine."""
    code = get_code(building_15storey.settings.code, building_15storey.settings.code_settings())
    result = takedown(building_15storey, code)
    times = []
    for _ in range(3):
        started = time.perf_counter()
        design_columns(building_15storey, code, result)
        times.append(time.perf_counter() - started)
    print(f"columns, 15 storeys: {', '.join(f'{t:.2f}' for t in times)} s")
    assert min(times) < 30.0


@pytest.mark.timing
def test_on_demand_fixes_of_a_failing_column_under_1_s(building_15storey: Project) -> None:
    """Fixes worked out when a failing column's calc is opened (founder: ≤ 1 s best of 3).
    C23 was the slowest of a sample of 30 of the model's 291 failing columns (0.47-0.54 s)."""
    code = get_code(building_15storey.settings.code, building_15storey.settings.code_settings())
    result = takedown(building_15storey, code)
    times = []
    for _ in range(3):
        started = time.perf_counter()
        fixes = column_fixes(building_15storey, code, result, "C23")
        times.append(time.perf_counter() - started)
    print(f"C23 fixes on demand: {', '.join(f'{t:.2f}' for t in times)} s")
    assert fixes
    assert min(times) < 1.0
