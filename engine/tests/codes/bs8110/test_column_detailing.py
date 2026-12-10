"""BS 8110 column detailing and bar selection (spec 20 step 1c-2, unit 5.3).

Hand checks written here from the founder's copy of the code (docs/verification/
bs8110-tables.md), by Claude, not by an engineer. The founder's Excel "Column Design" sheet
(case 1: 300 × 400, 6T20, cover 40, links 8) gives steel 1.571 %, link minimum 6 mm and
spacing 225 mm (FLOOR(MIN(12φ, b, h), 25)).
"""

import pytest

from codes.bs8110.test_column import acts
from engine.calc_trace import CalcStep
from engine.codes import get_code
from engine.codes.base import CodeSettings
from engine.codes.bs8110.beam_detailing import DetailingContext, DetailingInputs
from engine.codes.bs8110.code import BS8110
from engine.codes.bs8110.column import ColumnMaterials
from engine.codes.bs8110.column_detailing import (
    check_column_detailing,
    design_column_section,
)
from engine.design.column_section import ColumnSection
from engine.design.errors import DesignInputError
from engine.detailing.bars import BAR_DIAMETERS_MM


def bs(settings: CodeSettings | None = None) -> BS8110:
    code = get_code("BS8110", settings)
    assert isinstance(code, BS8110)
    return code


AMD3 = bs()
ORIGINAL = bs(CodeSettings(edition="1997 original"))
MAT = ColumnMaterials(30.0, 460.0)
INPUTS = DetailingInputs(cover_mm=40, link_diameter_mm=8, aggregate_mm=20, exposure="mild")


def detail(
    section: ColumnSection, inputs: DetailingInputs = INPUTS, code: BS8110 = AMD3
) -> tuple[dict[str, CalcStep], str]:
    steps, links = check_column_detailing(
        DetailingContext("column.C1.detailing.L1", code, ""), section, MAT, inputs, "label"
    )
    return {s.id.rsplit(".", 1)[1]: s for s in steps}, links.label


def status(step: CalcStep) -> str:
    assert step.check is not None
    return step.check.status


def test_excel_case_1_detailing() -> None:
    """6T20 in 300 × 400: 100 × 1885 / 120000 = 1.571 %; links ≥ max(20/4, 6) = 6; spacing
    12 × 20 = 240 → 225; b faces 3 bars at (300 - 2 × 58)/2 = 92 mm: the middle bar is 92 mm
    from a restrained corner, so 2 legs each way."""
    steps, label = detail(ColumnSection(300, 400, 40, 8, 6, 20))
    assert steps["steel_min"].value == pytest.approx(100 * 6 * 314.159265 / 120000)
    assert steps["link_size"].check is not None and steps["link_size"].check.limit == 6.0
    assert steps["link_spacing"].value == 225.0
    assert steps["spacing_b"].value == pytest.approx(92 - 20)
    assert steps["spacing_h"].value == pytest.approx(400 - 2 * 58 - 20)
    assert label == "φ8 @ 225 (2 × 2 legs)"
    assert all(status(s) == "pass" for s in steps.values() if s.check is not None)


def test_middle_bars_further_than_150_mm_get_a_leg() -> None:
    """12Y25 in 600 × 600: 4 bars a face at (600 - 2 × 60.5)/3 = 159.7 mm; corners and
    alternate bar 3 restrained, bar 2 is 159.7 mm from both: restrained too, 4 legs."""
    _, label = detail(ColumnSection(600, 600, 40, 8, 12, 25))
    assert label.endswith("(4 × 4 legs)")
    _, label = detail(ColumnSection(400, 400, 40, 8, 12, 16))  # pitch 93.3: bar 2 held by 3
    assert label.endswith("(3 × 3 legs)")


@pytest.mark.parametrize(
    ("section", "failing"),
    [
        (ColumnSection(600, 600, 40, 8, 4, 12), "steel_min"),  # 452/360000 = 0.13 %
        (ColumnSection(300, 300, 40, 8, 12, 40), "steel_max"),  # 15080/90000 = 16.8 %
        (ColumnSection(250, 250, 40, 8, 8, 32), "spacing_b"),  # (250 - 128)/2 - 32 = 29 < 32
        (ColumnSection(400, 400, 40, 6, 4, 32), "link_size"),  # 6 < 32/4 = 8
        (ColumnSection(400, 400, 20, 8, 4, 40), "cover_bar"),  # 20 + 8 < 40
    ],
)
def test_each_detailing_rule_fails_on_its_own(section: ColumnSection, failing: str) -> None:
    link = section.link_mm
    inputs = DetailingInputs(
        cover_mm=section.cover_mm, link_diameter_mm=link, aggregate_mm=20, exposure="mild"
    )
    steps, _ = detail(section, inputs)
    assert status(steps[failing]) == "fail"


def test_durability_per_edition() -> None:
    steps, _ = detail(ColumnSection(300, 400, 40, 8, 6, 20), code=ORIGINAL)
    assert status(steps["cover_durability"]) == "pass"  # mild, C30: 25 mm
    steps, _ = detail(ColumnSection(300, 400, 40, 8, 6, 20))
    assert steps["durability"].value == "check per BS 8500"


def test_selection_takes_the_smallest_steel_that_passes() -> None:
    """Every arrangement with less steel (or as much, with more bars) fails somewhere."""
    actions = acts(1400, mx=(60, -30))
    chosen = design_column_section(300, 400, MAT, actions, INPUTS, AMD3)
    assert chosen.status == "pass" and not chosen.engineer_bars
    area = chosen.section.steel_area_mm2
    for n in (4, 6, 8, 12):
        for d in (x for x in BAR_DIAMETERS_MM if x >= 12):
            smaller = n * d**2 < chosen.section.bar_count * chosen.section.bar_mm**2 or (
                n * d**2 == chosen.section.bar_count * chosen.section.bar_mm**2
                and n < chosen.section.bar_count
            )
            if not smaller:
                continue
            try:
                other = design_column_section(300, 400, MAT, actions, INPUTS, AMD3, bars=(n, d))
            except DesignInputError:
                continue
            assert other.status == "fail", (n, d, area)
    assert chosen.bars_label == f"{chosen.section.bar_count}Y{chosen.section.bar_mm:g}"


def test_engineers_bars_are_checked_as_given() -> None:
    actions = acts(1400, mx=(60, -30))
    given = design_column_section(300, 400, MAT, actions, INPUTS, AMD3, bars=(6, 20))
    assert given.engineer_bars and given.bars_label == "6Y20"
    assert "engineer's arrangement" in next(
        s.formula for s in given.detailing if s.id.endswith(".bars")
    )
    with pytest.raises(DesignInputError, match="do not fit"):
        design_column_section(120, 120, MAT, actions, INPUTS, AMD3, bars=(12, 40))


def test_no_arrangement_passes_returns_the_most_steel_that_fits_failing() -> None:
    result = design_column_section(300, 300, MAT, acts(6000, b=300, h=300), INPUTS, AMD3)
    assert result.status == "fail"
    largest = max(
        (n * d**2, n, d)
        for n in (4, 6, 8, 12)
        for d in BAR_DIAMETERS_MM
        if d >= 12
        if 2 * (40 + 8 + d / 2) < 300
    )
    assert (result.section.bar_count, result.section.bar_mm) == (largest[1], largest[2])


def test_bar_size_limits_and_mark() -> None:
    actions = acts(1400, mx=(60, -30))
    inputs = DetailingInputs(
        cover_mm=40,
        link_diameter_mm=8,
        aggregate_mm=20,
        exposure="mild",
        min_main_bar_mm=16,
        max_main_bar_mm=20,
        bar_mark="H",
    )
    result = design_column_section(300, 400, MAT, actions, inputs, AMD3)
    assert 16 <= result.section.bar_mm <= 20
    assert result.bars_label.startswith(f"{result.section.bar_count}H")
    mild = design_column_section(300, 400, ColumnMaterials(30, 250), actions, INPUTS, AMD3)
    assert "R" in mild.bars_label


def test_steps_are_the_design_then_the_detailing_with_unique_ids() -> None:
    result = design_column_section(
        300, 400, MAT, acts(1400, mx=(60, -30), n_min_kN=900), INPUTS, AMD3
    )
    ids = [s.id for s in result.steps]
    assert len(ids) == len(set(ids))
    assert ids[0].startswith("column.C1.design.L1.")
    assert ids[-1].startswith("column.C1.detailing.L1.")
    assert result.utilisation == result.design.utilisation
