"""Column loads table and CSV (spec 17 step 4, 17b-2) on the 4-storey building.

The table reads the stored base reactions; they must equal the takedown's (and, for BS 8110,
the hand takedown in test_takedown.py). ULS totals: BS 1.4 Gk + 1.6 Qk,reduced; EC2 uses
Qk,reduced only where imposed leads (6.10, 6.10b) and Qk where it accompanies (6.10a).
"""

import csv
from datetime import date

import pytest

from analysis.test_takedown import wall_frame
from engine.analysis.column_loads import QK, QK_REDUCED, WIND_NOTE, ColumnLoads, column_loads
from engine.analysis.dependencies import refresh_status
from engine.analysis.run_results import analysis_output
from engine.analysis.takedown import takedown
from engine.api.v1.column_loads import column_loads_csv
from engine.codes import DesignCode, get_code
from engine.codes.base import CodeSettings
from engine.loads import commands as load_cmd
from engine.model import commands as cmd
from engine.model.project import Project
from engine.model.settings import ProjectSettings
from fixtures.building_4storey import build
from loads.test_self_weight import ok

KN = 1000.0
BS = get_code("BS8110")


def ec2_project(rule: str = "6.10") -> Project:
    settings = build().settings.model_dump()
    settings["code"] = "EC2"
    settings["ec2"]["combination_rule"] = rule
    return build().model_copy(update={"settings": ProjectSettings.model_validate(settings)})


def analysed(project: Project, code: DesignCode) -> Project:
    return project.model_copy(update={"results": analysis_output(project, code).results})


def table_of(project: Project, code: DesignCode) -> ColumnLoads:
    return column_loads(analysed(project, code), code)


def test_rows_are_the_base_reactions_and_bs_totals_use_qk_reduced() -> None:
    table = table_of(build(), BS)
    assert [r.element_id for r in table.rows] == [f"C{i}" for i in range(1, 10)]
    assert [c.name for c in table.combinations] == ["ULS 1: dead + imposed"]
    assert table.combinations[0].qk_used == QK_REDUCED
    internal = next(r for r in table.rows if r.element_id == "C5")
    # hand takedown, internal column base (test_takedown.HAND["internal"]["L1"])
    assert internal.gk.value_kN == pytest.approx(834.4403, rel=0.02)
    assert internal.qk.value_kN == pytest.approx(291.8156, rel=0.02)
    assert internal.qk_reduced.value_kN == pytest.approx(238.7582, rel=0.02)
    assert (internal.storey_id, internal.out_of_date, internal.length_text) == ("L1", False, None)
    total = internal.uls[0]
    expected = 1.4 * internal.gk.value_kN + 1.6 * internal.qk_reduced.value_kN
    assert total.total.value_kN == pytest.approx(expected)
    assert total.total.value_kN == pytest.approx(1.4 * 834.4403 + 1.6 * 238.7582, rel=0.02)
    assert total.qk_used == QK_REDUCED
    assert total.working == (
        f"1.4 × Gk + 1.6 × Qk,reduced = 1.4 × {internal.gk.text} + 1.6 × {internal.qk_reduced.text}"
    )
    assert total.total.text == f"{expected:.1f}"


def test_rows_equal_the_takedown_bases() -> None:
    project = build()
    bases = {s.element_id: s for s in takedown(project, BS).bases}
    for row in table_of(project, BS).rows:
        base = bases[row.element_id]
        assert row.gk.value_kN == pytest.approx(base.gk_N / KN)
        assert row.qk.value_kN == pytest.approx(base.qk_N / KN)
        assert row.qk_reduced.value_kN == pytest.approx(base.qk_reduced_N / KN)


def test_ec2_610_uses_qk_reduced_where_imposed_leads() -> None:
    code = get_code("EC2")
    project = ec2_project()
    table = table_of(project, code)
    base = next(s for s in takedown(project, code).bases if s.element_id == "C5")
    row = next(r for r in table.rows if r.element_id == "C5")
    [total] = row.uls
    assert (total.combination, total.qk_used) == ("ULS 6.10: dead + imposed", QK_REDUCED)
    assert total.total.value_kN == pytest.approx((1.35 * base.gk_N + 1.5 * base.qk_reduced_N) / KN)


def test_ec2_610ab_uses_qk_where_imposed_accompanies() -> None:
    code = get_code("EC2", CodeSettings(edition="UK NA", combination_rule="6.10a/b"))
    project = ec2_project("6.10a/b")
    table = table_of(project, code)
    assert [(c.name, c.qk_used) for c in table.combinations] == [
        ("ULS 6.10a: dead + imposed", QK),
        ("ULS 6.10b: dead + imposed", QK_REDUCED),
    ]
    base = next(s for s in takedown(project, code).bases if s.element_id == "C5")
    a, b = next(r for r in table.rows if r.element_id == "C5").uls
    assert base.qk_N > base.qk_reduced_N  # the choice matters here
    assert a.total.value_kN == pytest.approx((1.35 * base.gk_N + 1.05 * base.qk_N) / KN)
    assert a.working.startswith("1.35 × Gk + 1.05 × Qk = ")
    xi_gamma = 0.925 * 1.35  # ξ γG,sup (UK NA)
    assert b.total.value_kN == pytest.approx((xi_gamma * base.gk_N + 1.5 * base.qk_reduced_N) / KN)


def test_wind_combinations_are_left_out_with_a_note() -> None:
    project = ok(
        load_cmd.set_load_types(
            build(), ["dead", "superimposed_dead", "imposed", "roof_imposed", "wind"]
        )
    )
    table = table_of(project, BS)
    assert [c.name for c in table.combinations] == ["ULS 1: dead + imposed"]
    assert table.note == WIND_NOTE == "Wind combinations are added in spec 16"


def test_dead_only_total_without_imposed_load() -> None:
    project = ok(load_cmd.set_load_types(wall_frame(), ["dead", "superimposed_dead"]))
    table = table_of(project, BS)
    [combo] = table.combinations
    assert combo.qk_used is None
    row = table.rows[0]
    assert row.uls[0].working == f"1.4 × Gk = 1.4 × {row.gk.text}"


def test_walls_give_totals_and_per_metre() -> None:
    table = table_of(wall_frame(), BS)
    wall = next(r for r in table.rows if r.kind == "wall")
    # test_takedown: base 215.289 kN over 6 m = 35.8815 kN/m
    assert wall.gk.value_kN == pytest.approx(215.289)
    assert (wall.gk.text, wall.gk.per_m_text) == ("215.3", "35.9")
    assert wall.length_text == "6.00"
    assert wall.uls[0].total.per_m_text == f"{wall.uls[0].total.value_kN / 6:.1f}"
    column = next(r for r in table.rows if r.kind == "column")
    assert column.gk.per_m_text is None and column.length_text is None


def test_rows_out_of_date_after_an_edit() -> None:
    project = analysed(build(), BS)
    edited = ok(cmd.set_property(project, ["C5"], "b_mm", 350))
    edited, marked = refresh_status(edited)
    assert "C5" in marked
    rows = {r.element_id: r for r in column_loads(edited, BS).rows}
    assert rows["C5"].out_of_date
    assert not rows["C1"].out_of_date


def test_no_results_no_rows() -> None:
    assert column_loads(build(), BS).rows == ()


def test_csv_header_block_columns_and_bom() -> None:
    project = analysed(build(), BS)
    table = column_loads(project, BS)
    data = column_loads_csv(project, table, date(2026, 12, 2))
    assert data.startswith(b"\xef\xbb\xbf")
    lines = data.decode("utf-8-sig").split("\r\n")
    assert lines[:8] == [
        "Column loads",
        f"Project,{project.settings.name}",
        "Design code,BS 8110-1:1997 + Amd 3 (2007)",
        "Date,2026-12-02",
        "Units,kN; walls also kN/m (per metre of wall); length m",
        "Imposed load reduction,On",
        "Note,Wind combinations are added in spec 16",
        "",
    ]
    header = next(csv.reader([lines[8]]))
    assert header[:7] == [
        "Element",
        "Kind",
        "Storey",
        "Out of date",
        "Length (m)",
        "Gk (kN)",
        "Qk (kN)",
    ]
    assert header[7] == "Qk,reduced (kN)"
    assert header[8] == "ULS 1: dead + imposed (Qk,reduced) (kN)"
    assert header[-1] == "ULS 1: dead + imposed working"
    row = next(csv.reader([lines[13]]))  # C5
    c5 = next(r for r in table.rows if r.element_id == "C5")
    assert row[:9] == [
        "C5",
        "column",
        "L1",
        "no",
        "",
        c5.gk.text,
        c5.qk.text,
        c5.qk_reduced.text,
        c5.uls[0].total.text,
    ]
    assert row[-1] == c5.uls[0].working


def test_csv_marks_out_of_date_rows_and_reduction_off() -> None:
    project = analysed(build(), BS)
    settings = project.settings.model_copy(update={"imposed_load_reduction": False})
    project, _ = refresh_status(ok(cmd.set_property(project, ["C5"], "b_mm", 350)))
    project = project.model_copy(update={"settings": settings})
    text = column_loads_csv(project, column_loads(project, BS), date(2026, 12, 2)).decode(
        "utf-8-sig"
    )
    assert "Imposed load reduction,Off" in text
    assert "\r\nC5,column,L1,yes," in text
    assert "\r\nC1,column,L1,no," in text


def test_csv_ec2_code_text_and_qk_per_combination() -> None:
    project = ec2_project("6.10a/b")
    code = get_code("EC2", CodeSettings(edition="UK NA", combination_rule="6.10a/b"))
    project = analysed(project, code)
    text = column_loads_csv(project, column_loads(project, code), date(2026, 12, 2)).decode(
        "utf-8-sig"
    )
    assert 'Design code,"BS EN 1992-1-1:2004 + UK NA, EN 1990 Expr. (6.10a/b)"' in text
    assert "ULS 6.10a: dead + imposed (Qk) (kN)" in text
    assert '"ULS 6.10b: dead + imposed (Qk,reduced) (kN)"' in text
