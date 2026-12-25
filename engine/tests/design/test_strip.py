"""Strip footings under walls (spec 22 step 2a), per metre run.

Hand calculation written here by Claude, not by an engineer: wall 200 thick, per metre Gk 150,
Qk 50 kN; allowable 150 kN/m² gross, D 1.0 m, γs 19, γc 24, cover 50, C30 / fy 460 (Amd 3).
  h 300: w = 0.3 × 24 + 0.7 × 19 = 20.5 kN/m²; B ≥ (150 + 50) / (150 - 20.5) = 1.5444 m → 1550
  NEd = 1.4 × 150 + 1.6 × 50 = 290 kN/m; q = 290 / 1.55 = 187.10 kN/m²
  wall face at 100 mm: cantilever a = (1550 - 200) / 2 = 675 mm; M = q a² / 2 = 42.62 kN·m/m
  shear at d from the face: V = q (a - d)
  distribution steel along the wall (BS): As,min = 0.13 % × 1550 × 300 = 604.5 mm²
  (EC2): max(As,min on B d, 0.2 × the transverse steel per metre × B)
"""

from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import JsonValue
from pypdf import PdfReader

from analysis.test_run_results import HEADERS, TOKEN, saved
from engine.analysis.dependencies import input_hashes
from engine.analysis.run_results import output_of, with_designs
from engine.analysis.takedown import takedown
from engine.api import create_app
from engine.calc_trace import CalcStep
from engine.codes import get_code
from engine.codes.bs8110.beam import BeamMaterials
from engine.codes.bs8110.code import BS8110
from engine.codes.bs8110.pad import PadDesign, PadInputs, design_pad
from engine.codes.ec2 import pad as ec2_pad
from engine.codes.ec2.beam import EC2BeamMaterials
from engine.codes.ec2.code import EC2
from engine.design.column_designer import design_columns
from engine.design.foundation_designer import design_foundations
from engine.design.pad import PadLoads, PadSoil
from engine.design.strip import CONCENTRATION_RATIO, concentrated_reactions
from engine.loads import commands as load_cmd
from engine.model import commands as cmd
from engine.model.commands import PlanPoint
from engine.model.elements import Wall
from engine.model.project import Project
from loads.test_self_weight import empty, ok

N_ED = 1.4 * 150e3 + 1.6 * 50e3
LOADS = PadLoads(150e3, 50e3, (("Nmax", N_ED), ("Nmin", 150e3)), 0.0, 0.0)
SOIL = PadSoil("SP1", "Laterite", 150.0, "gross", 19.0, 1000.0)
SIZES = (12.0, 16.0, 20.0, 25.0)
SOIL_FIELDS: dict[str, JsonValue] = {
    "name": "Laterite",
    "bearing_capacity_kPa": 150.0,
    "unit_weight_kN_per_m3": 19.0,
    "founding_depth_mm": 1000,
}


def step(steps: tuple[CalcStep, ...], key: str) -> CalcStep:
    return next(s for s in steps if s.id.endswith(key))


def num(steps: tuple[CalcStep, ...], key: str) -> float:
    value = step(steps, key).value
    assert isinstance(value, float)
    return value


def bs_strip() -> PadDesign:
    inputs = PadInputs("F1", LOADS, SOIL, (1000.0, 200.0), 24.0, 50.0, SIZES, "Y", strip=True)
    return design_pad(inputs, BeamMaterials(30.0, 460.0), BS8110())


def test_bs8110_strip_hand_calc() -> None:
    d = bs_strip()
    assert (d.sizing.length_mm, d.sizing.width_mm, d.sizing.thickness_mm) == (1000, 1550, 300)
    assert step(d.steps, "sizing.plan").value == (
        "1000 × 1550 × 300 mm (1 m run along the wall, width in 50 mm steps)"
    )
    q = N_ED / (1000.0 * 1550.0)  # N/mm² under the 1 m run
    assert num(d.steps, "strip.y.M") == pytest.approx(q * 1000 * 675**2 / 2 / 1e6, rel=1e-9)
    assert "wall face" in step(d.steps, "strip.y.M").title
    dy = num(d.steps, "strip.y.d")
    assert dy == 300 - 50 - float(d.bars[1][1:3]) / 2  # transverse bars the outer layer
    assert num(d.steps, "strip.y.shear.V") == pytest.approx(q * 1000 * (675 - dy) / 1e3)
    assert num(d.steps, "strip.x.as_min") == pytest.approx(0.13 / 100 * 1550 * 300)
    ids = {s.id for s in d.steps}
    assert not any(".punching" in i or i.endswith(".lc") for i in ids)  # pad-only rules
    assert not any(i.startswith("foundation.F1.strip.x.") and i.endswith(".M") for i in ids)
    assert d.status == "pass"


def test_ec2_strip_distribution_steel_is_a_fifth_of_the_transverse_steel_at_least() -> None:
    inputs = ec2_pad.EC2PadInputs(
        "F1", LOADS, SOIL, (1000.0, 200.0), 24.0, 50.0, SIZES, "Y", strip=True
    )
    d = ec2_pad.design_pad(inputs, EC2BeamMaterials(30.0, 500.0), EC2())
    assert d.sizing.width_mm == 1550
    main = num(d.steps, "strip.y.as_prov")  # over the 1 m run
    dx = num(d.steps, "strip.x.d")
    fctm = 0.30 * 30 ** (2 / 3)
    as_min = max(0.26 * fctm / 500, 0.0013) * 1550 * dx
    assert num(d.steps, "strip.x.as_min") == pytest.approx(max(as_min, 0.2 * main * 1.55))
    assert step(d.steps, "strip.x.spacing_max").check.limit == min(3 * 300, 400)  # type: ignore[union-attr]
    assert not any(".punching" in s.id for s in d.steps)


def test_pads_are_unchanged_by_the_strip_option() -> None:
    inputs = PadInputs("F1", LOADS, SOIL, (300.0, 300.0), 24.0, 50.0, SIZES, "Y")
    d = design_pad(inputs, BeamMaterials(30.0, 460.0), BS8110())
    assert any(".punching" in s.id for s in d.steps)
    assert "smallest square" in str(step(d.steps, "sizing.plan").value)


# --- in the building --------------------------------------------------------------------


def long_wall(load_kN_per_m: float) -> Project:
    """W1 20 m long on S1 (3.5 m), nodes every 10 m; column at (10000, 4500); beam B1 on S1
    from the wall's middle to the column with `load_kN_per_m` dead; strip F1 under W1."""
    nodes = [PlanPoint(0, 0), PlanPoint(10000, 0), PlanPoint(20000, 0)]
    project = ok(cmd.add_wall(empty(), "S1", None, nodes))
    project = ok(cmd.add_column(project, PlanPoint(10000, 4500), "S1"))
    project = ok(cmd.add_beam(project, "S1", PlanPoint(10000, 0), PlanPoint(10000, 4500), 230, 450))
    project = ok(load_cmd.set_load_types(project, ["dead", "superimposed_dead", "imposed"]))
    project = ok(load_cmd.add_line_loads(project, ["B1"], "superimposed_dead", load_kN_per_m))
    project = ok(cmd.add_soil(project, SOIL_FIELDS))
    return ok(cmd.add_foundation(project, "strip", ["W1"], "SP1"))


def strips(project: Project, code_name: str = "BS8110") -> dict[str, object]:
    code = get_code(code_name)
    result = takedown(project, code)
    columns = design_columns(project, code, result)
    return {d.element_id: d for d in design_foundations(project, code, columns, result)}


@pytest.mark.parametrize("code_name", ["BS8110", "EC2"])
def test_a_strip_is_designed_per_metre_from_the_walls_base(code_name: str) -> None:
    project = long_wall(20.0)
    code = get_code(code_name)
    result = takedown(project, code)
    base = next(s for s in result.bases if s.element_id == "W1")
    designed = strips(project, code_name)["F1"]
    data = designed.stored()  # type: ignore[attr-defined]
    assert data["kind"] == "strip" and designed.result.status == "pass"  # type: ignore[attr-defined]
    steps = designed.result.steps  # type: ignore[attr-defined]
    assert base.length_mm is not None
    gk_run = base.gk_N / base.length_mm * 1000  # the wall's Gk spread evenly, per metre run
    loads = next(s for s in steps if s.id.endswith("sizing.sls1.P"))
    assert loads.title.startswith("Load on the soil")
    assert designed.size_mm is not None and designed.size_mm[0] == 1000  # type: ignore[attr-defined]
    assert num(steps, "sizing.sls2.P") == pytest.approx(
        gk_run / 1e3 + num(steps, "sizing.w") * designed.size_mm[1] / 1e3,  # type: ignore[attr-defined]
        rel=1e-6,
    )


def reaction_on_w1(project: Project) -> tuple[float, float]:
    """(B1's reaction on W1 in N, the wall's average Gk + Qk in N/mm), from the takedown."""
    result = takedown(project, get_code("BS8110"))
    line = next(a for a in result.lines if a.line.id == "B1")
    force = sum(
        r.design_N
        for s in line.reactions
        if s.support.holder.element_id == "W1"
        for r in s.by_source
    )
    base = next(s for s in result.bases if s.element_id == "W1")
    assert base.length_mm is not None
    return force, (base.gk_N + base.qk_N) / base.length_mm


def test_a_concentrated_reaction_is_warned_over_its_45_degree_spread() -> None:
    project = long_wall(300.0)
    force, average = reaction_on_w1(project)
    spread = 3500 + 3500  # 45° down the 3.5 m storey each side of the middle node
    assert force / spread > CONCENTRATION_RATIO * average
    wall = next(e for e in project.elements if isinstance(e, Wall))
    (warning,) = concentrated_reactions(project, takedown(project, get_code("BS8110")), wall)
    assert warning == (
        f"W1: the reaction of B1 at {wall.polyline[1]} on Ground ({force / 1e3:.1f} kN, Gk + Qk)"
        f" gives {force / spread:.1f} kN/m over its 45° spread of 7.00 m, more than 1.5 × the"
        f" wall's average {average:.1f} kN/m: the strip is designed for the even spread;"
        " check local bearing in the wall (spec 21)"
    )
    designed = strips(project)["F1"]
    assert designed.stored()["warnings"] == [warning]  # type: ignore[attr-defined]


def test_a_reaction_below_the_ratio_is_not_warned() -> None:
    project = long_wall(100.0)
    force, average = reaction_on_w1(project)
    assert force / 7000 < CONCENTRATION_RATIO * average
    wall = next(e for e in project.elements if isinstance(e, Wall))
    assert concentrated_reactions(project, takedown(project, get_code("BS8110")), wall) == ()


def test_a_strip_under_two_walls_names_the_governing_wall() -> None:
    project = ok(cmd.add_wall(empty(), "S1", None, [PlanPoint(0, 0), PlanPoint(6000, 0)]))
    project = ok(
        cmd.add_wall(
            project, "S1", None, [PlanPoint(6000, 0), PlanPoint(9000, 0)], thickness_mm=300
        )
    )
    project = ok(cmd.add_soil(project, SOIL_FIELDS))
    project = ok(cmd.add_foundation(project, "strip", ["W1", "W2"], "SP1"))
    designed = strips(project)["F1"]
    first = designed.result.steps[0]  # type: ignore[attr-defined]
    assert first.title == "Strip designed for each of W1, W2: W2 governs"


def test_strip_design_route_table_and_calc_sheet(tmp_path: Path) -> None:
    project = long_wall(300.0)
    c = TestClient(create_app(TOKEN))
    opened = c.post(
        "/api/v1/project/open", json={"path": str(saved(tmp_path, project))}, headers=HEADERS
    )
    assert opened.is_success
    session = c.app.state.project_session  # type: ignore[attr-defined]
    p = session.current().project
    code = get_code(p.settings.code, p.settings.code_settings())
    result = takedown(p, code)
    columns = design_columns(p, code, result)
    designs = design_foundations(p, code, columns, result)
    session.apply_run(with_designs(output_of(p, result, input_hashes(p)), (*columns, *designs)))
    (strip,) = designs
    assert strip.size_mm is not None
    one: Any = c.get("/api/v1/results/F1/foundation-design", headers=HEADERS).json()
    width, thickness = strip.size_mm[1], strip.size_mm[2]
    assert (one["kind"], one["size_text"]) == ("strip", f"B {width:g} × h {thickness:g} per metre")
    assert one["warnings"] == list(strip.warnings) and len(one["warnings"]) == 1
    table: Any = c.get("/api/v1/results/foundations", headers=HEADERS).json()
    assert [(r["element_id"], r["kind"]) for r in table["rows"]] == [("F1", "strip")]
    pdf = c.post(
        "/api/v1/results/F1/calc-sheet", json={"header": {}, "detail": "full"}, headers=HEADERS
    )
    assert pdf.status_code == 200, pdf.text
    text = " ".join(
        "".join(x.extract_text() for x in PdfReader(BytesIO(pdf.content)).pages).split()
    )
    assert "strip" in text and "1 m run along the wall" in text and "SP1 (Laterite)" in text
    c.post("/api/v1/project/close", headers=HEADERS)


# --- minimum strip width (founder, before spec 26 step 6.3b-4) -------------------------------
# A strip projects at least 150 mm beyond each wall face (practice, VERIFY): under the 200 mm
# wall of `long_wall(20)` at least 200 + 2 × 150 = 500 mm. That light load alone would size it
# at the wall's own width (it did: 200 mm, so its bars could not be detailed).


def min_width_step(designed: Any) -> CalcStep:
    steps: tuple[CalcStep, ...] = designed.result.steps
    return next(s for s in steps if s.id == "foundation.F1.sizing.min_width")


@pytest.mark.parametrize("code_name", ["BS8110", "EC2"])
def test_the_engine_width_projects_150_each_side(code_name: str) -> None:
    designed = strips(long_wall(20.0), code_name)["F1"]
    assert designed.size_mm[1] == 500  # type: ignore[attr-defined]
    step = min_width_step(designed)
    assert step.check is not None and step.check.status == "pass"
    assert step.check.limit == 500 and step.value == 500
    assert designed.result.status == "pass"  # type: ignore[attr-defined]


def test_an_engineer_width_narrower_fails_with_a_rechecked_widen_fix() -> None:
    project = long_wall(20.0)
    narrow: JsonValue = {"length_mm": None, "width_mm": 200, "thickness_mm": None}
    given = cmd.set_property(project, ["F1"], "size", narrow).project
    designed = strips(given)["F1"]
    step = min_width_step(designed)
    assert step.check is not None and step.check.status == "fail" and step.value == 200
    fixes = designed.stored()["suggestions"]  # type: ignore[attr-defined]
    widen = next(s for s in fixes if s["message"].startswith("Widen F1"))
    assert widen["message"] == "Widen F1 from 200 to 500 mm (F1 then passes)"
    assert "foundation.F1.sizing.min_width" in widen["check_ids"]
    edit = widen["action"]
    applied = cmd.set_property(given, edit["element_ids"], edit["field"], edit["value"]).project
    again = strips(applied)["F1"]
    assert again.result.status == "pass" and again.size_mm[1] == 500  # type: ignore[attr-defined]
    one_less: JsonValue = {"length_mm": None, "width_mm": 450, "thickness_mm": None}
    tighter = strips(cmd.set_property(project, ["F1"], "size", one_less).project)["F1"]
    assert min_width_step(tighter).check.status == "fail"  # type: ignore[union-attr]


@pytest.mark.parametrize("code_name", ["BS8110", "EC2"])
def test_strip_forces_are_labelled_per_metre_run(code_name: str) -> None:
    """A strip is designed per metre run: its moments read kN·m/m, its forces kN/m and its
    transverse steel mm²/m (label only, values unchanged; founder, spec 24 step 24b)."""
    designs: dict[str, Any] = strips(long_wall(20.0), code_name)
    steps = designs["F1"].result.steps
    units = {s.unit for s in steps}
    assert not units & {"kN·m", "kN"}, units
    assert {"kN·m/m", "kN/m"} <= units
    # steel: transverse bars per metre run; distribution bars along the wall a total over B
    steel = {s.id.split(".", 2)[2]: s.unit for s in steps if s.unit.startswith("mm²")}
    assert steel["flexure.y.As"] == "mm²/m"
    assert steel["strip.y.as_min"] == steel["strip.y.as_prov"] == "mm²/m"
    assert steel["strip.x.as_min"] == steel["strip.x.as_prov"] == "mm²"
