"""Pads in the building (spec 22 step 1d): designed in the Design job from the column's stored
base actions and the soil profile, through each code's pad rules."""

from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from analysis.test_dependencies import with_pads
from analysis.test_run_results import HEADERS, TOKEN, saved
from engine.analysis.dependencies import input_hashes
from engine.analysis.run_results import output_of, with_designs
from engine.analysis.takedown import takedown
from engine.api import create_app
from engine.codes import get_code
from engine.codes.base import DesignCode
from engine.codes.bs8110 import pad as bs_pad
from engine.codes.bs8110.beam import BeamMaterials
from engine.codes.bs8110.code import BS8110
from engine.design.column_designer import design_columns
from engine.design.foundation_designer import FoundationDesign, design_foundations, pad_loads
from engine.design.pad import PadSoil
from engine.model import commands as cmd
from engine.model.elements import Foundation
from engine.model.project import Project
from fixtures.building_4storey import build


def f5_id(project: Project) -> str:
    return next(e.id for e in project.elements if isinstance(e, Foundation) and "C5" in e.supports)


def founded(depth_mm: int | None = 1500) -> Project:
    project = with_pads(build())
    if depth_mm is not None:
        project = cmd.edit_soil(project, "SP1", {"founding_depth_mm": depth_mm}).project
    return project


def pads(project: Project, code: DesignCode) -> dict[str, FoundationDesign]:
    result = takedown(project, code)
    columns = design_columns(project, code, result)
    return {d.element_id: d for d in design_foundations(project, code, columns)}


@pytest.mark.parametrize("code_name", ["BS8110", "EC2"])
def test_every_pad_of_the_building_designs(code_name: str) -> None:
    project = founded()
    designs = pads(project, get_code(code_name))
    assert len(designs) == 9
    assert all(d.result.status == "pass" and d.size_mm for d in designs.values())


def test_a_pad_is_the_code_rules_on_its_columns_stored_base() -> None:
    """F5 under C5: the same steps as `design_pad` fed the column's stored base by hand."""
    project = founded()
    code = get_code("BS8110")
    assert isinstance(code, BS8110)
    result = takedown(project, code)
    columns = design_columns(project, code, result)
    base = next(c.base for c in columns if c.element_id == "C5")
    assert base is not None
    loads = pad_loads(base)  # kN → N and the axial cases, unchanged
    soil = PadSoil("SP1", "Laterite", 150.0, "gross", 19.0, 1500.0)
    direct = bs_pad.design_pad(
        bs_pad.PadInputs(
            f"{f5_id(project)}",
            loads,
            soil,
            (300.0, 300.0),
            24.0,
            50.0,
            (12.0, 16.0, 20.0, 25.0),
            "Y",
        ),
        BeamMaterials(30.0, 460.0),
        code,
    )
    designed = {d.element_id: d for d in design_foundations(project, code, columns)}
    f5 = next(e.id for e in project.elements if isinstance(e, Foundation) and "C5" in e.supports)
    pad = designed[f5]
    # the pad's own design, then the starter check for its column (spec 25 step 2c follow-up)
    own = [s for s in pad.result.steps if ".starters_" not in s.id]
    assert [(s.id, s.value) for s in own] == [
        (s.id.replace("F5", f5), s.value) for s in direct.steps
    ]
    (starters,) = [s for s in pad.result.steps if ".starters_" in s.id]
    assert starters.id == f"foundation.{f5}.detailing.starters_C5"
    assert starters.check is not None and starters.check.status == "pass"
    assert pad.size_mm == (
        direct.sizing.length_mm,
        direct.sizing.width_mm,
        direct.sizing.thickness_mm,
    )
    assert pad.bars == direct.bars


def test_no_founding_depth_fails_with_the_message() -> None:
    designs = pads(founded(None), get_code("BS8110"))
    for d in designs.values():
        assert d.result.status == "fail" and d.size_mm is None
        (step,) = d.result.steps
        assert step.title == "SP1 has no founding depth"


def test_the_engineers_size_is_kept_and_checked() -> None:
    project = founded()
    f1 = next(e.id for e in project.elements if e.kind == "foundation")
    project = cmd.set_property(project, [f1], "size", {"length_mm": 1200, "width_mm": 1200}).project
    d = pads(project, get_code("BS8110"))[f1]
    assert d.size_mm is not None and d.size_mm[:2] == (1200.0, 1200.0)
    assert d.result.status == "fail"  # too small for the bearing pressure


def test_design_results_api_table_csv_and_calc_sheet(tmp_path: Path) -> None:
    project = founded()
    c = TestClient(create_app(TOKEN))
    assert c.post(
        "/api/v1/project/open", json={"path": str(saved(tmp_path, project))}, headers=HEADERS
    ).is_success
    session = c.app.state.project_session  # type: ignore[attr-defined]
    p = session.current().project
    code = get_code(p.settings.code, p.settings.code_settings())
    result = takedown(p, code)
    columns = design_columns(p, code, result)
    session.apply_run(
        with_designs(
            output_of(p, result, input_hashes(p)),
            (*columns, *design_foundations(p, code, columns)),
        )
    )
    f1 = next(e.id for e in p.elements if e.kind == "foundation")
    one: Any = c.get(f"/api/v1/results/{f1}/foundation-design", headers=HEADERS).json()
    assert one["kind"] == "pad" and one["status"] == "pass" and one["soil_id"] == "SP1"
    assert one["size_text"] == "1650 × 1650 × 300"
    assert any(s["id"].endswith("sizing.soil") for s in one["design"]["steps"])
    table: Any = c.get("/api/v1/results/foundations", headers=HEADERS).json()
    assert [r["element_id"] for r in table["rows"]][:2] == ["F1", "F2"] and len(table["rows"]) == 9
    csv = c.get("/api/v1/results/foundations.csv", headers=HEADERS)
    assert (
        csv.content.startswith(b"\xef\xbb\xbf")
        and b"1650 \xc3\x97 1650 \xc3\x97 300" in csv.content
    )
    pdf = c.post(
        f"/api/v1/results/{f1}/calc-sheet", json={"header": {}, "detail": "full"}, headers=HEADERS
    )
    assert pdf.status_code == 200, pdf.text
    text = " ".join(
        "".join(p.extract_text() for p in PdfReader(BytesIO(pdf.content)).pages).split()
    )
    assert "Soil profile" in text and "SP1 (Laterite)" in text and "gross" in text
    assert "settlement is not checked" in text
    assert c.get("/api/v1/results/C1/foundation-design", headers=HEADERS).status_code == 404
    c.post("/api/v1/project/close", headers=HEADERS)


# --- designed footprints and pads too close (spec 22 step 1e) ----------------------------


def designed_project(project: Project, code_name: str = "BS8110") -> Project:
    code = get_code(code_name)
    result = takedown(project, code)
    columns = design_columns(project, code, result)
    output = with_designs(
        output_of(project, result, input_hashes(project)),
        (*columns, *design_foundations(project, code, columns)),
    )
    return project.model_copy(update={"results": output.results})


def test_designed_pads_are_drawn_at_their_size_and_thickness() -> None:
    from engine.model.foundation_geometry import foundation_plans

    project = designed_project(founded())
    plans = {p.foundation.id: p for p in foundation_plans(project)}
    corner = plans[next(e.id for e in project.elements if isinstance(e, Foundation))]
    assert corner.size_mm == (1650.0, 1650.0, 300.0)
    xs = [p.x_mm for p in corner.outlines[0]]
    assert max(xs) - min(xs) == pytest.approx(1650.0)
    assert corner.top_mm - corner.bottom_mm == pytest.approx(300.0)
    assert corner.bottom_mm == pytest.approx(-1500.0)
    nominal = {p.foundation.id: p for p in foundation_plans(founded())}[corner.foundation.id]
    assert nominal.size_mm is None


def test_pads_closer_than_the_setting_are_warned() -> None:
    """Edge pad F4 (2250) and centre pad F5 (3050) on a 4.5 m grid: clear gap
    4500 - (2250 + 3050) / 2 = 1850 mm; warned with a 2000 mm setting, not with 300."""
    from engine.validation.rules import validate

    project = designed_project(founded())
    assert not [i for i in validate(project).issues if i.rule_id.startswith("FOOTING_")]
    detailing = project.settings.foundation_detailing.model_copy(update={"min_gap_mm": 2000.0})
    close = project.model_copy(
        update={"settings": project.settings.model_copy(update={"foundation_detailing": detailing})}
    )
    found = [i for i in validate(close).issues if i.rule_id == "FOOTING_TOO_CLOSE"]
    assert found and all(i.severity == "warning" for i in found)
    messages = {i.message for i in found}
    assert "F4 and F5 are 1850 mm apart: consider a combined footing" in messages
    assert "F5 and F6 are 1850 mm apart: consider a combined footing" in messages


def test_overlapping_pads_are_warned() -> None:
    from engine.validation.rules import validate

    project = founded()
    f5 = f5_id(project)
    project = cmd.set_property(project, [f5], "size", {"length_mm": 9000, "width_mm": 9000}).project
    found = [
        i for i in validate(designed_project(project)).issues if i.rule_id == "FOOTING_OVERLAP"
    ]
    assert any(f"{f5} (9000 × 9000) overlaps" in i.message for i in found)
    assert all(i.message.endswith("consider a combined footing") for i in found)
