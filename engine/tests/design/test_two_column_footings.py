"""Combined and strap footings in the building (spec 22 step 2d), on the 4-storey building
(C1 (0, 0), C2 (0, 4500), C4 (6000, 0), C5 (6000, 4500); 300 × 300 columns).

Footing axes for C1 → C2: u = (0, 1), v = (-1, 0). A column at angle 0 has its moment
vectors about x = (1, 0) and y = (0, 1), so in the footing's axes: about v (along the
footing) = -Mx, about u (across) = My. Hand check by Claude, not an engineer.
"""

import math
from collections.abc import Mapping
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import JsonValue, ValidationError
from pypdf import PdfReader

from analysis.test_run_results import HEADERS, TOKEN, saved
from design.test_foundation_designer import founded
from engine.analysis.dependencies import input_hashes
from engine.analysis.run_results import output_of, with_designs
from engine.analysis.takedown import takedown
from engine.api import create_app
from engine.calc_trace import CalcStep, trace
from engine.codes import get_code
from engine.design import foundation_designer as fd
from engine.design.column_designer import design_columns
from engine.design.combined import CombinedInputs
from engine.design.footing_starters import Needs, StarterCheck
from engine.design.foundation_designer import FoundationDesign, design_foundations, pad_loads
from engine.design.pad import PadLoads, PadSoil
from engine.design.pad_rules import pad_rules
from engine.design.strip import concentrated_reactions
from engine.design.two_column_footings import _in_frame
from engine.loads import commands as load_cmd
from engine.model import commands as cmd
from engine.model.commands import PlanPoint
from engine.model.elements import Column, Foundation, Wall
from engine.model.foundation_geometry import foundation_plans
from engine.model.project import Project
from loads.test_self_weight import empty, ok

SOIL = PadSoil("SP1", "Laterite", 150.0, "gross", 19.0, 1500.0)


def two_column(kind: str, side: str | None = None) -> Project:
    """C1 + C2 on one combined footing, or C4 (boundary) strapped to C5."""
    p = founded()
    fid = {s: e.id for e in p.elements if isinstance(e, Foundation) for s in e.supports}
    if kind == "combined":
        p = ok(cmd.delete_elements(p, [fid["C1"], fid["C2"]]))
        if side:
            p = ok(cmd.set_property(p, ["C1"], "boundary_side", side))
        return ok(cmd.add_foundation(p, "combined", ["C1", "C2"], "SP1"))
    p = ok(cmd.delete_elements(p, [fid["C4"], fid["C5"]]))
    p = ok(cmd.set_property(p, ["C4"], "boundary_side", "-y"))
    return ok(cmd.add_foundation(p, "strap", ["C4", "C5"], "SP1"))


def designs(project: Project, code_name: str) -> dict[str, FoundationDesign]:
    code = get_code(code_name)
    result = takedown(project, code)
    columns = design_columns(project, code, result)
    return {d.element_id: d for d in design_foundations(project, code, columns, result)}


def layout(d: FoundationDesign) -> Any:
    return d.layout


def kind_of(project: Project, kind: str) -> Foundation:
    return next(
        e for e in project.elements if isinstance(e, Foundation) and e.foundation_type == kind
    )


def test_moments_turn_into_the_footing_axes() -> None:
    """A 300 × 500 column at 30° on a footing along +x, Mx 10, My 4 kN·m:
    vector = 10 (cos 30, sin 30) + 4 (-sin 30, cos 30) = (6.660, 8.464) kN·m;
    about v = (0, 1): 8.464, about u = (1, 0): 6.660; along = 300 cos 30 + 500 sin 30 = 509.8,
    across = 300 sin 30 + 500 cos 30 = 583.0."""
    column = Column(
        id="C1", node="N1", storey_from="S1", storey_to="S1", b_mm=300, h_mm=500, angle_deg=30
    )
    loads = PadLoads(1e5, 5e4, (("Nmax", 2e5),), 10e6, 4e6)
    c = _in_frame(column, loads, (1.0, 0.0))
    assert c.along_mm == pytest.approx(509.81, abs=0.01)
    assert c.across_mm == pytest.approx(583.01, abs=0.01)
    assert c.loads.My_Nmm / 1e6 == pytest.approx(10 * 0.5 + 4 * math.cos(math.radians(30)))
    assert c.loads.Mx_Nmm / 1e6 == pytest.approx(10 * math.cos(math.radians(30)) - 4 * 0.5)


@pytest.mark.parametrize("code_name", ["BS8110", "EC2"])
def test_combined_footing_is_the_code_rules_on_both_columns_bases(code_name: str) -> None:
    project = two_column("combined")
    code = get_code(code_name)
    result = takedown(project, code)
    columns = design_columns(project, code, result)
    f = kind_of(project, "combined")
    designed = {d.element_id: d for d in design_foundations(project, code, columns, result)}[f.id]
    bases = {c.element_id: c.base for c in columns}
    l1, l2 = (pad_loads(bases[c] or {}) for c in ("C1", "C2"))
    rules = pad_rules(project, code)
    from engine.design.combined import CombinedColumn

    def turned(loads: PadLoads) -> PadLoads:  # u = (0, 1): along = -Mx, across = My
        return PadLoads(loads.gk_N, loads.qk_N, loads.uls, loads.My_Nmm, -loads.Mx_Nmm)

    direct = rules.combined(
        CombinedInputs(
            f.id,
            (
                CombinedColumn("C1", 300, 300, turned(l1)),
                CombinedColumn("C2", 300, 300, turned(l2)),
            ),
            4500,
            SOIL,
            rules.unit_weight_kN_per_m3,
            rules.cover_mm,
            rules.bar_sizes_mm,
            rules.bar_mark,
        )
    )
    own = [s for s in designed.result.steps if ".starters_" not in s.id]
    starters = [s for s in designed.result.steps if ".starters_" in s.id]
    assert [s.id.rsplit("_", 1)[1] for s in starters] == ["C1", "C2"]  # one per column
    assert [(s.id, s.value) for s in own] == [
        (s.id, pytest.approx(s.value) if isinstance(s.value, float) else s.value)
        for s in direct.steps
    ]
    z = direct.sizing
    assert designed.size_mm == (z.length_mm, z.width_mm, z.thickness_mm)
    assert designed.kind == "combined" and designed.result.status == "pass"
    assert layout(designed)["start_mm"] == pytest.approx(-z.centres_mm[0])


def test_combined_flush_at_a_boundary_column() -> None:
    """C1's boundary at -y faces out along the footing (u = +y): the end is flush with C1's
    outer face, 150 mm beyond its centre."""
    project = two_column("combined", "-y")
    d = designs(project, "BS8110")[kind_of(project, "combined").id]
    assert layout(d)["start_mm"] == pytest.approx(-150)
    plan = next(x for x in foundation_plans(project) if x.foundation.foundation_type == "combined")
    assert plan.size_mm is None  # no stored result yet: nominal footprint


def test_combined_refused_when_the_boundary_runs_along_it() -> None:
    project = two_column("combined", "-x")
    d = designs(project, "BS8110")[kind_of(project, "combined").id]
    assert d.result.status == "fail" and d.size_mm is None
    assert "would cross it; use a strap footing" in d.result.steps[0].title


@pytest.mark.parametrize("code_name", ["BS8110", "EC2"])
def test_strap_in_the_building(code_name: str) -> None:
    project = two_column("strap")
    d = designs(project, code_name)[kind_of(project, "strap").id]
    assert d.kind == "strap" and d.result.status == "pass"
    if code_name == "BS8110":
        # founder rule (spec 25 step 2c follow-up): C4's 4Y16 starters in compression (no bend
        # credit) need 0.448 × 463.7 = 207.6 mm; at 300 with Y12 mats 300 - 50 - 24 - 16 - 32 =
        # 178 is short (needs 330), so the design's own boundary pad thickness rises to 350:
        # 350 - 50 - 24 - 16 - 32 = 228 ≥ 207.6
        (starters,) = [s for s in d.result.steps if s.id.endswith(".starters_C4")]
        assert starters.value == pytest.approx(228) and layout(d)["pads"][0][2] == 350
    pads = layout(d)["pads"]
    assert isinstance(pads, list) and d.size_mm == tuple(pads[0])
    assert layout(d)["x1_mm"] == 150 and layout(d)["spacing_mm"] == 4500
    assert d.utilisation is not None and d.utilisation <= 1.0


def test_strap_overrides_reach_both_pads_and_the_beam() -> None:
    project = two_column("strap")
    f = kind_of(project, "strap").id
    project = ok(cmd.set_property(project, [f], "size", {"width_mm": 2600}))
    project = ok(cmd.set_property(project, [f], "interior_size", {"length_mm": 3200}))
    project = ok(cmd.set_property(project, [f], "interior_bars", {"x": "Y20 @ 200"}))
    project = ok(cmd.set_property(project, [f], "strap_beam", {"h_mm": 700}))
    d = designs(project, "BS8110")[f]
    pads, beam = layout(d)["pads"], layout(d)["beam_mm"]
    assert isinstance(pads, list) and isinstance(beam, list)
    assert pads[0][1] == 2600 and pads[1][0] == 3200 and beam[1] == 700
    bars = layout(d)["bars"]
    assert isinstance(bars, dict) and str(bars["interior_x"]).startswith("Y20 @ 200")


def test_interior_overrides_apply_to_straps_only() -> None:
    project = founded()
    pad = next(e.id for e in project.elements if isinstance(e, Foundation))
    with pytest.raises(ValidationError, match="interior_size applies to strap footings only"):
        ok(cmd.set_property(project, [pad], "interior_size", {"length_mm": 2000}))


def test_designed_footprints_combined_and_strap() -> None:
    """Stored designs drawn at their size: the combined rectangle from start_mm along u, the
    strap's boundary pad flush (from -x1), interior pad centred on C5, beam between them."""
    for kind in ("combined", "strap"):
        project = two_column(kind)
        code = get_code("BS8110")
        result = takedown(project, code)
        columns = design_columns(project, code, result)
        found = design_foundations(project, code, columns, result)
        project = project.model_copy(
            update={
                "results": with_designs(
                    output_of(project, result, input_hashes(project)), (*columns, *found)
                ).results
            }
        )
        f = kind_of(project, kind)
        d = next(x for x in found if x.element_id == f.id)
        plan = next(x for x in foundation_plans(project) if x.foundation.id == f.id)
        xs = [[p.x_mm for p in o] for o in plan.outlines]
        ys = [[p.y_mm for p in o] for o in plan.outlines]
        if kind == "combined":
            length, width, _ = d.size_mm or (0, 0, 0)
            start = float(layout(d)["start_mm"])
            assert plan.roles == ("footing",)
            assert (min(ys[0]), max(ys[0])) == pytest.approx((start, start + length))
            assert (min(xs[0]), max(xs[0])) == pytest.approx((-width / 2, width / 2))
        else:
            (l1, b1, _), (l2, _, _) = layout(d)["pads"]
            b = layout(d)["beam_mm"][0]
            assert plan.roles == ("boundary pad", "interior pad", "strap beam")
            assert (min(ys[0]), max(ys[0])) == pytest.approx((-150, l1 - 150))  # flush at y = -150
            assert (min(xs[0]), max(xs[0])) == pytest.approx((6000 - b1 / 2, 6000 + b1 / 2))
            assert (min(ys[1]), max(ys[1])) == pytest.approx((4500 - l2 / 2, 4500 + l2 / 2))
            assert (min(ys[2]), max(ys[2])) == pytest.approx((l1 - 150, 4500 - l2 / 2))
            assert (min(xs[2]), max(xs[2])) == pytest.approx((6000 - b / 2, 6000 + b / 2))
            assert plan.note_text and "strap" in plan.note_text


def test_column_standing_on_a_wall_node_is_warned() -> None:
    """W1 20 m long on Ground (3.5 m); C1 on First at its middle node with 600 kN dead: the
    base enters at the First floor (3.5 m up), spread 3.5 m each side = 7.00 m."""
    nodes = [PlanPoint(0, 0), PlanPoint(10000, 0), PlanPoint(20000, 0)]
    p = ok(cmd.add_wall(empty(), "S1", None, nodes))
    p = ok(cmd.add_column(p, PlanPoint(10000, 0), "S2"))
    p = ok(load_cmd.set_load_types(p, ["dead", "superimposed_dead", "imposed"]))
    p = ok(load_cmd.add_point_load(p, "C1", "dead", 600e3, storey_id="S2"))
    result = takedown(p, get_code("BS8110"))
    wall = next(e for e in p.elements if isinstance(e, Wall))
    section = result.section("C1", "S2")
    force = section.gk_N + section.qk_N
    base = next(s for s in result.bases if s.element_id == "W1")
    assert base.length_mm == 20000
    average = (base.gk_N + base.qk_N) / base.length_mm
    assert force / 7000 > 1.5 * average
    (warning,) = concentrated_reactions(p, result, wall)
    assert warning.startswith(
        f"W1: column C1 standing on it at {wall.polyline[1]} on First ({force / 1e3:.1f} kN, "
        f"Gk + Qk) gives {force / 7000:.1f} kN/m over its 45° spread of 7.00 m"
    )


def test_column_standing_on_a_wall_below_the_ratio_is_not_warned() -> None:
    nodes = [PlanPoint(0, 0), PlanPoint(10000, 0), PlanPoint(20000, 0)]
    p = ok(cmd.add_wall(empty(), "S1", None, nodes))
    p = ok(cmd.add_column(p, PlanPoint(10000, 0), "S2"))
    wall = next(e for e in p.elements if isinstance(e, Wall))
    assert concentrated_reactions(p, takedown(p, get_code("BS8110")), wall) == ()


def test_table_csv_and_calc_sheet_for_combined_and_strap(tmp_path: Path) -> None:
    project = two_column("strap")
    fid = {s: e.id for e in project.elements if isinstance(e, Foundation) for s in e.supports}
    project = ok(cmd.delete_elements(project, [fid["C1"], fid["C2"]]))
    project = ok(cmd.add_foundation(project, "combined", ["C1", "C2"], "SP1"))
    c = TestClient(create_app(TOKEN))
    assert c.post(
        "/api/v1/project/open", json={"path": str(saved(tmp_path, project))}, headers=HEADERS
    ).is_success
    session = c.app.state.project_session  # type: ignore[attr-defined]
    p = session.current().project
    code = get_code(p.settings.code, p.settings.code_settings())
    result = takedown(p, code)
    columns = design_columns(p, code, result)
    found = design_foundations(p, code, columns, result)
    session.apply_run(with_designs(output_of(p, result, input_hashes(p)), (*columns, *found)))
    rows: Any = {
        r["element_id"]: r
        for r in c.get("/api/v1/results/foundations", headers=HEADERS).json()["rows"]
    }
    combined = kind_of(p, "combined").id
    strap = kind_of(p, "strap").id
    d = {x.element_id: x for x in found}
    assert rows[combined]["kind"] == "combined" and rows[strap]["kind"] == "strap"
    (l1, b1, h1), (l2, b2, h2) = layout(d[strap])["pads"]
    bm, hm = layout(d[strap])["beam_mm"]
    assert (
        rows[strap]["size_text"]
        == f"{l1:g} × {b1:g} × {h1:g} + {l2:g} × {b2:g} × {h2:g}, strap {bm:g} × {hm:g}"
    )
    assert "Strap beam, top" in rows[strap]["bars_more"]
    assert "Top, along" in rows[combined]["bars_more"]
    csv = c.get("/api/v1/results/foundations.csv", headers=HEADERS).content.decode("utf-8-sig")
    assert "Other bars" in csv and "strap " in csv
    for f in (combined, strap):
        one: Any = c.get(f"/api/v1/results/{f}/foundation-design", headers=HEADERS).json()
        assert one["kind"] in ("combined", "strap") and one["status"] == "pass"
        pdf = c.post(
            f"/api/v1/results/{f}/calc-sheet",
            json={"header": {}, "detail": "full"},
            headers=HEADERS,
        )
        assert pdf.status_code == 200, pdf.text
        text = " ".join(
            "".join(x.extract_text() for x in PdfReader(BytesIO(pdf.content)).pages).split()
        )
        assert "Soil profile" in text
        assert ("Strap beam, top" if f == strap else "Top, along") in text
    c.post("/api/v1/project/close", headers=HEADERS)


def test_an_engineer_thickness_is_kept_and_a_rechecked_fix_offered() -> None:
    """BS 8110 strap: the engineer's 300 mm boundary pad stays 300 and fails its C4 starter
    check (178 < 207.6, see test_strap_in_the_building); the fix 350 mm, applied as the app
    applies it, passes."""
    project = two_column("strap")
    f = kind_of(project, "strap").id
    project = ok(cmd.set_property(project, [f], "size", {"thickness_mm": 300}))
    d = designs(project, "BS8110")[f]
    assert d.result.status == "fail" and layout(d)["pads"][0][2] == 300
    (fix,) = d.result.suggestions
    assert fix.check_ids == (f"foundation.{f}.detailing.starters_C4",)
    assert fix.message.startswith(f"Increase {f} thickness from 300 to 350 mm")
    edit = d.suggestions_data[0]
    assert isinstance(edit, dict) and isinstance(edit["action"], dict)
    action = edit["action"]
    fixed = ok(cmd.set_property(project, [f], str(action["field"]), action["value"]))
    assert designs(fixed, "BS8110")[f].result.status == "pass"


class _Below900(StarterCheck):
    """A stand-in starter check that fits only from 900 mm (the combined footing is 800)."""

    def steps(self, stored: Mapping[str, JsonValue]) -> tuple[tuple[CalcStep, ...], Needs]:
        h = stored.get("thickness_mm")
        assert isinstance(h, int | float)
        step = trace.step(
            id=f"foundation.{self.foundation.id}.detailing.starters_C1", group="detailing",
            title="Starters", clause="test", formula="h ≥ 900", template="{h}",
            values={"h": h}, value=h, unit="mm", limit=900, comparator=">=",
        )  # fmt: skip
        return (step,), ({} if h >= 900 else {0: 900.0, 1: 900.0})


def test_a_combined_footing_raises_its_thickness_or_offers_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(fd, "StarterCheck", _Below900)
    project = two_column("combined")
    f = kind_of(project, "combined").id
    d = designs(project, "BS8110")[f]
    assert d.result.status == "pass" and d.size_mm is not None and d.size_mm[2] == 900
    given = ok(cmd.set_property(project, [f], "size", {"thickness_mm": 800}))
    d = designs(given, "BS8110")[f]
    assert d.result.status == "fail" and d.size_mm is not None and d.size_mm[2] == 800
    (fix,) = d.result.suggestions
    assert fix.field == "size" and fix.proposed_value == 900
    assert fix.check_ids == (f"foundation.{f}.detailing.starters_C1",)
