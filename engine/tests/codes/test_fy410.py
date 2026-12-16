"""fy 410 N/mm² (common Nigerian high-yield bar) as a named grade (founder, 2026-12-17).

BS 8110 has no fy 410 column in Table 3.25 or 3.28. The founder's rules (VERIFY):
  Table 3.25 tension minima scale with As,min × fy constant from the fy 250 column:
    % = fy-250 value × 250 / 410 → rectangular 0.24 → 0.14634, web bw/b < 0.4 0.32 → 0.19512,
    T flange 0.48 → 0.29268, L flange 0.36 → 0.21951; compression minima unchanged.
  Table 3.28 from its own expression 70 000 βb / fy ≤ 300: 0 % 170.73 mm, -20 % 136.59 mm.
  Slab spacing exemption at h ≤ 200 mm (the fy 460 limit). Bars keep the "Y" label (R only fy 250).
EC2 accepts fyk 400-600 already (Annex C); its fyk 410 runs are checked here too.
Hand calculations by Claude."""

from typing import Any

import pytest

from analysis.test_dependencies import with_pads
from engine.analysis.takedown import takedown
from engine.codes import get_code
from engine.codes.bs8110 import factors as f
from engine.codes.bs8110.beam import BeamMaterials, BeamSection
from engine.codes.bs8110.beam_detailing import DetailingInputs, check_detailing
from engine.codes.bs8110.code import BS8110
from engine.design.beam_designer import design_beams
from engine.design.column_designer import design_columns
from engine.design.foundation_designer import design_foundations
from engine.design.slab_designer import design_slabs
from engine.model import commands as cmd
from engine.model.project import Project
from engine.model.settings import ProjectSettings
from fixtures.building_4storey import build

BS = BS8110()
INPUTS = DetailingInputs(cover_mm=30.0, link_diameter_mm=10.0, aggregate_mm=20.0, exposure="mild")


def test_table_3_25_minima_scale_from_the_fy_250_column() -> None:
    k = "high_yield_410"
    assert f.STEEL_CLASS_BY_FY[410.0] == k
    assert f.MIN_TENSION_PCT_RECTANGULAR[k] == pytest.approx(0.24 * 250 / 410)
    assert f.MIN_TENSION_PCT_RECTANGULAR[k] == pytest.approx(0.14634, abs=1e-5)
    assert f.MIN_TENSION_PCT_WEB_NARROW[k] == pytest.approx(0.19512, abs=1e-5)
    assert f.MIN_TENSION_PCT_WEB_WIDE[k] == pytest.approx(0.14634, abs=1e-5)
    assert f.MIN_TENSION_PCT_FLANGE_T[k] == pytest.approx(0.29268, abs=1e-5)
    assert f.MIN_TENSION_PCT_FLANGE_L[k] == pytest.approx(0.21951, abs=1e-5)


def test_table_3_28_from_its_expression_and_the_slab_limit() -> None:
    k = "high_yield_410"
    assert f.MAX_CLEAR_MM_BY_STEEL_CLASS[k] == pytest.approx(70000 / 410)  # 170.73
    assert f.MAX_CLEAR_MM_MINUS_20_PERCENT[k] == pytest.approx(70000 * 0.8 / 410)  # 136.59
    assert f.SLAB_SPACING_FREE_H_MM[k] == 200.0
    # the expression reproduces the tabulated fy 250 / 460 values to the table's rounding
    assert f.MAX_CLEAR_MM_BY_STEEL_CLASS["high_yield"] == pytest.approx(70000 / 460, abs=3)


def test_beam_detailing_at_fy_410() -> None:
    """300 × 600, As 936: As,min = 0.14634 % × 300 × 600 = 263.4 mm²; maximum clear spacing
    170.73 mm; bars labelled Y."""
    section = BeamSection(b_mm=300.0, h_mm=600.0, d_mm=540.0, d2_mm=50.0)
    d = check_detailing(
        element_id="B1",
        location="span1",
        face="sagging",
        section=section,
        materials=BeamMaterials(fcu_MPa=30.0, fy_MPa=410.0),
        inputs=INPUTS,
        as_req_mm2=936.0,
        as2_req_mm2=0.0,
        code=BS,
    )
    steps = {s.id.split(".")[-1]: s for s in d.steps}
    assert steps["as_min"].value == pytest.approx(0.24 * 250 / 410 / 100 * 300 * 600, rel=1e-9)
    assert steps["spacing_max"].check is not None
    assert steps["spacing_max"].check.limit == pytest.approx(70000 / 410)
    assert d.tension_bars is not None and "Y" in d.tension_bars.label("Y")
    assert BeamMaterials(30.0, 410.0).bar_prefix("Y") == "Y"
    assert BeamMaterials(30.0, 250.0).bar_prefix("Y") == "R"


def at_410(code: str) -> Project:
    project = with_pads(build())
    project = cmd.edit_soil(project, "SP1", {"founding_depth_mm": 1500}).project
    data: Any = project.settings.model_dump()
    data["code"] = code
    if code == "BS8110":
        data["bs8110"]["fy_MPa"] = 410.0
        data["bs8110"]["fyv_MPa"] = 410.0
    else:
        data["ec2"]["fyk_MPa"] = 410.0
        data["ec2"]["fywk_MPa"] = 410.0
    return project.model_copy(update={"settings": ProjectSettings.model_validate(data)})


@pytest.mark.parametrize("code_name", ["BS8110", "EC2"])
def test_the_4_storey_building_designs_at_410(code_name: str) -> None:
    """Every beam, slab, column and pad designs at fy / fyk 410 with Y bars; steel strengths
    use 410 (fy/γms = 356.5 BS 8110 Amd 3, fyk/γs = 356.5 EC2)."""
    project = at_410(code_name)
    code = get_code(code_name, project.settings.code_settings())
    result = takedown(project, code)
    beams = design_beams(project, code, result)
    slabs = design_slabs(project, code)
    columns = design_columns(project, code, result)
    pads = design_foundations(project, code, columns)
    assert len(beams) == 48 and len(slabs) == 16 and len(pads) == 9
    fyd = [
        s.value
        for b in beams
        for s in b.result.steps
        if s.id.endswith(".fyd") and isinstance(s.value, float)
    ]
    assert fyd and all(v == pytest.approx(410 / 1.15) for v in fyd)
    labels = [s.reinforcement for b in beams for s in b.sections if s.kind != "shear"]
    assert labels and all("R" not in t and "Y" in t for t in labels)
    statuses = [b.result.status for b in beams] + [s.result.status for s in slabs]
    statuses += [p.result.status for p in pads]
    assert set(statuses) <= {"pass", "fail"}
    if code_name == "BS8110":
        as_min = [
            s
            for b in beams
            for s in b.result.steps
            if s.id.endswith("detailing.span1.as_min") and s.id.startswith("beam.B1.")
        ]
        # B1 span 1: flanged edge beam, web in tension, bw/b < 0.4 → 0.32 × 250 / 410
        assert as_min and "0.195122" in as_min[0].substituted
        assert as_min[0].value == pytest.approx(0.32 * 250 / 410 / 100 * 230 * 450)
