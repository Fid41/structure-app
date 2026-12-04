"""Beam functions reused by slabs (spec 19 step 1): the step-id root and the vc depth
factor floor. Beams keep their ids and steps (their own suites cover the values)."""

import pytest

from engine.analysis.beam_model import BeamModel, LoadCase, SupportType
from engine.analysis.calc_steps import analysis_steps
from engine.analysis.patterns import analyse_patterns
from engine.codes.bs8110.beam import BeamMaterials, design_flexure
from engine.codes.bs8110.beam_deflection import check_deflection
from engine.codes.bs8110.beam_shear import ShearMaterials, concrete_shear_steps, design_shear
from engine.codes.bs8110.code import BS8110
from engine.design.beam_geometry import BeamSection, Links

CODE = BS8110()
MATERIALS = BeamMaterials(fcu_MPa=30.0, fy_MPa=460.0)


@pytest.mark.parametrize(("kind", "root"), [(None, "beam.B1."), ("slab", "slab.B1.")])
def test_flexure_and_deflection_ids(kind: str | None, root: str) -> None:
    section = BeamSection(1000.0, 150.0, 119.0, 31.0)
    extra = {} if kind is None else {"element_kind": kind}
    flexure = design_flexure(
        element_id="B1",
        location="span1",
        face="sagging",
        section=section,
        materials=MATERIALS,
        moment_Nmm=10e6,
        code=CODE,
        **extra,
    )
    deflection = check_deflection(
        element_id="B1",
        location="span1",
        support="continuous",
        span_mm=4000.0,
        section=section,
        materials=MATERIALS,
        moment_Nmm=10e6,
        as_req_mm2=250.0,
        as_prov_mm2=300.0,
        as2_prov_mm2=0.0,
        code=CODE,
        **extra,
    )
    assert all(s.id.startswith(f"{root}flexure.span1.") for s in flexure.steps)
    assert all(s.id.startswith(f"{root}deflection.span1.") for s in deflection.steps)


def test_analysis_step_ids() -> None:
    model = BeamModel((4000.0,), (SupportType.PINNED, SupportType.PINNED), 1e12)
    dead = LoadCase("dead", (model.udl(0, 5.0),))
    imposed = LoadCase("imposed", (model.udl(0, 2.0),))
    result = analyse_patterns(model, dead, imposed, CODE)
    beam = analysis_steps("S1", model, dead, imposed, result, CODE)
    slab = analysis_steps("S1", model, dead, imposed, result, CODE, "slab")
    assert [s.id.replace("beam.", "slab.", 1) for s in beam] == [s.id for s in slab]


def test_vc_depth_factor_floor_with_and_without_links() -> None:
    deep = BeamSection(1000.0, 2600.0, 2500.0, 50.0)  # (400/2500)^(1/4) = 0.632
    _, with_links = concrete_shear_steps(
        prefix="p", code=CODE, section=deep, fcu_MPa=30.0, as_mm2=3000.0, with_links=True
    )
    steps, without = concrete_shear_steps(
        prefix="p", code=CODE, section=deep, fcu_MPa=30.0, as_mm2=3000.0, with_links=False
    )
    assert without / with_links == pytest.approx(0.67)
    factor = next(s for s in steps if s.id == "p.depth_factor")
    assert factor.value == pytest.approx(0.67)
    assert factor.formula == "(400/d)^(1/4), not less than 0.67 (member without links)"


def test_beam_shear_steps_unchanged() -> None:
    section = BeamSection(300.0, 600.0, 540.0, 50.0)
    result = design_shear(
        element_id="B1",
        location="span1-left",
        section=section,
        materials=ShearMaterials(fcu_MPa=30.0, fyv_MPa=460.0),
        links=Links(diameter_mm=10.0, legs=2, cover_mm=30.0),
        shear_N=150e3,
        as_provided_mm2=936.0,
        code=CODE,
    )
    factor = next(s for s in result.steps if s.id.endswith(".depth_factor"))
    assert factor.formula == "(400/d)^(1/4), not less than 1 (member with links)"
    assert factor.substituted == "max((400 / 540)^0.25, 1)"
