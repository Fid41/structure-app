"""Force-based starter anchorage (spec 25 step 2c follow-up, founder): the 4-storey building on
pads at 1.8 m (BS 8110 Amd 3, fcu 30, fy 460, 300 × 300 columns). Hand checks by Claude:
Y16 tension 584.2, compression 463.7 at fs = 400; both scale with As,req/As,prov."""

from collections.abc import Mapping
from dataclasses import replace

import pytest
from pydantic import JsonValue

from detailing.test_column_runs import designed, founded
from engine.analysis.takedown import takedown
from engine.calc_trace import CalcStep, trace
from engine.codes import get_code
from engine.design import foundation_designer as fd
from engine.design.column_designer import design_columns
from engine.design.column_section import ColumnSection
from engine.design.footing_starters import Needs, StarterCheck, StarterPadRules
from engine.design.foundation_designer import FoundationDesign, pad_loads
from engine.design.pad import PadSoil
from engine.design.pad_rules import PadRequest, pad_rules
from engine.design.pad_suggestions import pad_fixes
from engine.detailing import starters as st
from engine.model import commands as cmd
from engine.model.elements import Column, Foundation
from engine.model.project import ElementResult, Project

ANCHOR_16 = 400 * 16 / (4 * 0.5 * 30**0.5)  # 584.2
COMPRESSION_16 = 400 * 16 / (4 * 0.63 * 30**0.5)  # 463.7
AS_MIN = 0.004 * 300 * 300  # 360, Table 3.25


@pytest.fixture(scope="module")
def building() -> Project:
    return designed(founded())


def result(p: Project, element_id: str) -> ElementResult:
    return next(r for r in p.results if r.element_id == element_id)


def design_of(p: Project, element_id: str) -> dict[str, JsonValue]:
    design = result(p, element_id).data["design"]
    assert isinstance(design, dict)
    return design


def anchorage(p: Project, column_id: str) -> st.StarterAnchorage:
    code = get_code(p.settings.code, p.settings.code_settings())
    column = next(e for e in p.elements if isinstance(e, Column) and e.id == column_id)
    stored = design_of(p, column_id)
    bars = st.lowest_lift_bars(p, column, stored)
    base = stored["base"]
    assert bars is not None and isinstance(base, dict)
    return st.starter_anchorage(p, code, column, base, bars)


def test_a_lightly_loaded_column_anchors_its_minimum_steel(building: Project) -> None:
    a = anchorage(building, "C1")
    # the concrete alone carries C1's base: As,req = As,min 360 of 6Y16 = 1206.4
    assert (a.count, a.bar_mm, a.tension) == (6, 16, True)
    assert a.ratio == pytest.approx(AS_MIN / (6 * 201.06), rel=1e-4)
    # deformed bond kept: scaling fy to 137 must not make the Y bars plain (that gave 311)
    assert a.anchorage_mm == pytest.approx(ANCHOR_16 * a.ratio)
    assert design_of(building, "C1")["base"]["as_min_mm2"] == pytest.approx(AS_MIN)  # type: ignore[index, call-overload]


def test_the_ratio_is_the_least_steel_that_carries_the_base(building: Project) -> None:
    a = anchorage(building, "C5")
    assert (a.count, a.bar_mm, a.tension) == (8, 16, False)  # every bar in compression
    assert 0.5 < a.ratio < 1.0
    assert a.anchorage_mm == pytest.approx(COMPRESSION_16 * a.ratio)  # no bend, β 0.63
    code = get_code(building.settings.code, building.settings.code_settings())
    block = code.column_stress_block(30, 460)
    base = design_of(building, "C5")["base"]
    assert isinstance(base, dict)
    mx, my, axial = base["Mx_kNm"], base["My_kNm"], base["axial"]
    assert isinstance(mx, float) and isinstance(my, float) and isinstance(axial, list)
    forces = [n["N_kN"] for n in axial if isinstance(n, dict)]
    cases = [(float(str(n)) * 1e3, abs(mx) * 1e6, abs(my) * 1e6) for n in forces]

    def carries(k: float) -> bool:
        section = ColumnSection(300, 300, 40, 8, 8, 16 * k**0.5)
        return all(st._ratio(section, block, n, x, y) <= 1 for n, x, y in cases)

    assert carries(a.ratio) and not carries(a.ratio * 0.99)


def test_the_fit_counts_the_bend_in_tension_only() -> None:
    tension = st.StarterAnchorage(4, 16, "Y", 1.0, True, 584.2, "")
    compression = st.StarterAnchorage(4, 16, "Y", 1.0, False, 463.7, "")
    # 400 - 50 - (12 + 12) - 16 - 32 = 278, + min(4 × 32, 12 × 16) = 128 in tension
    assert st.starter_fit(tension, 400, 50, [12, 12]).embedment_mm == pytest.approx(406)
    fit = st.starter_fit(compression, 400, 50, [12, 12])
    assert fit.embedment_mm == pytest.approx(278)
    assert fit.needs_h_mm == pytest.approx(400 + 463.7 - 278)


def test_a_short_pad_fails_with_the_depth_it_needs() -> None:
    p = founded()
    f5 = next(e for e in p.elements if isinstance(e, Foundation) and "C5" in e.supports)
    p = cmd.set_property(p, [f5.id], "size", {"thickness_mm": 300}).project
    p = designed(p)
    stored = result(p, f5.id)
    assert stored.status == "fail"
    code = get_code(p.settings.code, p.settings.code_settings())
    t = takedown(p, code)
    (design,) = [
        d
        for d in fd.design_foundations(p, code, design_columns(p, code, t), t)
        if d.element_id == f5.id
    ]
    assert isinstance(design, FoundationDesign)
    (step,) = [s for s in design.result.steps if ".starters_" in s.id]
    a = anchorage(p, "C5")
    # 300 - 50 - mats - 16 - 32 in compression, short of 463.7 × ratio
    assert step.check is not None and step.check.status == "fail"
    needs = 300 + a.anchorage_mm - step.value  # type: ignore[operator]
    assert f"starter anchorage needs h ≥ {-(-needs // 1):.0f} mm" in step.formula
    # the engineer's 300 stays; the pad's fix engine offers a thicker pad aimed at the starter
    # check, re-checked with it: applied as the app applies it, F5 passes
    thicker = [s for s in design.result.suggestions if s.field == "size"]
    assert thicker and step.id in thicker[0].check_ids
    edit = design.suggestions_data[design.result.suggestions.index(thicker[0])]
    assert isinstance(edit, dict) and isinstance(edit["action"], dict)
    fixed = cmd.set_property(p, [f5.id], "size", edit["action"]["value"]).project
    assert result(designed(fixed), f5.id).status == "pass"


class _Below650(StarterCheck):
    """A stand-in check: the starters fit only from 650 mm (F5 itself needs 500)."""

    def steps(self, stored: Mapping[str, JsonValue]) -> tuple[tuple[CalcStep, ...], Needs]:
        h = stored.get("thickness_mm")
        assert isinstance(h, float | int)
        ok = h >= 650
        step = trace.step(
            id="foundation.F5.detailing.starters_C5", group="detailing", title="Starters",
            clause="test", formula="h ≥ 650", template="{h}", values={"h": h}, value=h,
            unit="mm", limit=650, comparator=">=",
        )  # fmt: skip
        return (step,), ({} if ok else {0: 650.0})


def test_the_design_raises_its_own_thickness_and_keeps_the_engineers(building: Project) -> None:
    code = get_code(building.settings.code, building.settings.code_settings())
    f5 = next(e for e in building.elements if isinstance(e, Foundation) and "C5" in e.supports)
    rules = StarterPadRules(pad_rules(building, code), _Below650(building, code, f5, {}))
    base = design_of(building, "C5")["base"]
    assert isinstance(base, dict)
    soil = PadSoil("SP1", "Laterite", 150.0, "gross", 19.0, 1800.0)
    request = PadRequest("F5", pad_loads(base), soil, (300, 300), (None, None, None), (None, None))
    pad, size = rules.design(request)
    assert size[2] == 650 and all(s.check is None or s.check.status == "pass" for s in pad.steps)
    given = replace(request, given_mm=(None, None, 300))
    pad, size = rules.design(given)
    assert size[2] == 300 and pad.steps[-1].check is not None
    assert pad.steps[-1].check.status == "fail"
    (fix,) = [
        s
        for s, _ in pad_fixes(rules, given, pad)
        if s.field == "size" and s.proposed_value != "Auto"
    ]
    assert fix.proposed_value == 650
