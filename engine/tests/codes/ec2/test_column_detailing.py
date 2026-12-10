"""EC2 column detailing and bar selection (spec 20 step 1d-2, unit 5.3).

Independent hand checks written here from the planned EN 1992-1-1 rules (cl. 8.2, 9.5.2,
9.5.3; all VERIFY, scl,tmax high priority), by Claude, not by an engineer. fyd = 500/1.15.
"""

import pytest

from codes.ec2.test_column import MAT, UK, acts
from engine.calc_trace import CalcStep
from engine.codes.ec2.beam_detailing import EC2DetailingInputs
from engine.codes.ec2.column_detailing import check_column_detailing, design_column_section
from engine.design.column_section import ColumnSection
from engine.design.errors import DesignInputError
from engine.detailing.bars import BAR_DIAMETERS_MM

FYD = 500 / 1.15
INPUTS = EC2DetailingInputs(cover_mm=40, link_diameter_mm=8, aggregate_mm=20)


def detail(
    section: ColumnSection, n_kN: float = 1400, inputs: EC2DetailingInputs = INPUTS
) -> tuple[dict[str, CalcStep], str]:
    steps, links = check_column_detailing(section, MAT, inputs, UK, acts(n_kN), n_kN * 1e3)
    return {s.id.rsplit(".", 1)[1]: s for s in steps}, links.label


def status(step: CalcStep) -> str:
    assert step.check is not None
    return step.check.status


def test_hand_check_300_by_400_6y20() -> None:
    """As,min = max(0.10 × 1400e3/434.78 = 322.0, 0.002 × 120000 = 240) = 322.0; scl,tmax =
    min(20 × 20, 300, 400, 400) = 300; near beams 0.6 × 300 = 180 → 175; b faces 3 bars at
    (300 - 116)/2 = 92 mm: the middle bar is within 150 mm of a corner: 2 × 2 legs."""
    steps, label = detail(ColumnSection(300, 400, 40, 8, 6, 20))
    assert steps["steel_min"].check is not None
    assert steps["steel_min"].check.limit == pytest.approx(0.10 * 1400e3 / FYD)
    assert steps["link_spacing"].value == 300.0
    assert steps["link_spacing_near"].value == 175.0
    assert steps["link_size"].check is not None and steps["link_size"].check.limit == 6.0
    assert label == "φ8 @ 300 (@ 175 near beams and laps; 2 × 2 legs)"
    assert all(status(s) == "pass" for s in steps.values() if s.check is not None)


def test_gross_minimum_governs_at_low_load() -> None:
    steps, _ = detail(ColumnSection(300, 400, 40, 8, 6, 20), n_kN=300)  # 0.1 × 300e3/fyd = 69
    assert steps["steel_min"].check is not None
    assert steps["steel_min"].check.limit == pytest.approx(240.0)


def test_link_spacing_from_20_phi() -> None:
    """4Y12 in 400 × 400: min(240, 400, 400, 400) = 240 → 225; 0.6 × 240 = 144 → 125."""
    steps, _ = detail(ColumnSection(400, 400, 40, 8, 4, 12))
    assert (steps["link_spacing"].value, steps["link_spacing_near"].value) == (225.0, 125.0)


def test_restraint_corners_then_150_mm() -> None:
    """No alternate-bar rule in EC2: 12Y16 in 400 (pitch 93.3) needs corners only, 2 legs
    (BS 8110 gives 3); 12Y25 in 600 (pitch 159.7) holds every bar, 4; 8Y20 in 500 (pitch 192)
    holds the middle bar, 3."""
    assert detail(ColumnSection(400, 400, 40, 8, 12, 16))[1].endswith("2 × 2 legs)")
    assert detail(ColumnSection(600, 600, 40, 8, 12, 25))[1].endswith("4 × 4 legs)")
    assert detail(ColumnSection(500, 500, 40, 8, 8, 20))[1].endswith("3 × 3 legs)")


@pytest.mark.parametrize(
    ("section", "n_kN", "failing"),
    [
        (ColumnSection(600, 600, 40, 8, 4, 12), 300, "steel_min"),  # 452 < 0.002 × 360000
        (ColumnSection(600, 600, 40, 8, 4, 16), 4000, "steel_min"),  # 804 < 0.1 × 4e6/fyd = 920
        (ColumnSection(300, 300, 40, 8, 12, 40), 1400, "steel_max"),  # 15080 > 3600
        (ColumnSection(250, 250, 40, 8, 8, 32), 1400, "spacing_b"),  # 29 < max(32, 25, 20)
        (ColumnSection(400, 400, 40, 6, 4, 32), 1400, "link_size"),  # 6 < 32/4 = 8
        (ColumnSection(400, 400, 20, 8, 4, 40), 1400, "cover_bond"),  # 20 + 8 < 40 + 10
    ],
)
def test_each_rule_fails_on_its_own(section: ColumnSection, n_kN: float, failing: str) -> None:
    inputs = EC2DetailingInputs(
        cover_mm=section.cover_mm, link_diameter_mm=section.link_mm, aggregate_mm=20
    )
    steps, _ = detail(section, n_kN, inputs)
    assert status(steps[failing]) == "fail"


def test_selection_takes_the_smallest_steel_that_passes() -> None:
    actions = acts(1400, mx=(60, -30))
    chosen = design_column_section(300, 400, MAT, actions, INPUTS, UK)
    assert chosen.status == "pass" and not chosen.engineer_bars
    key = chosen.section.bar_count * chosen.section.bar_mm**2
    for n in (4, 6, 8, 12):
        for d in (x for x in BAR_DIAMETERS_MM if x >= 12):
            if not (n * d**2 < key or (n * d**2 == key and n < chosen.section.bar_count)):
                continue
            other = design_column_section(300, 400, MAT, actions, INPUTS, UK, bars=(n, d))
            assert other.status == "fail", (n, d)


def test_engineers_bars_none_passing_and_mark() -> None:
    actions = acts(1400, mx=(60, -30))
    given = design_column_section(300, 400, MAT, actions, INPUTS, UK, bars=(6, 20))
    assert given.engineer_bars and given.bars_label == "6Y20"
    with pytest.raises(DesignInputError, match="do not fit"):
        design_column_section(120, 120, MAT, actions, INPUTS, UK, bars=(12, 40))
    worst = design_column_section(300, 300, MAT, acts(9000, b=300, h=300), INPUTS, UK)
    assert worst.status == "fail"
    marked = EC2DetailingInputs(cover_mm=40, link_diameter_mm=8, aggregate_mm=20, bar_mark="H")
    assert design_column_section(300, 400, MAT, actions, marked, UK).bars_label[1:2] == "H"


def test_steps_are_the_design_then_the_detailing_with_unique_ids() -> None:
    result = design_column_section(300, 400, MAT, acts(1400, mx=(60, -30)), INPUTS, UK)
    ids = [s.id for s in result.steps]
    assert len(ids) == len(set(ids))
    assert ids[0].startswith("column.C1.design.L1.")
    assert ids[-1].startswith("column.C1.detailing.L1.")
    assert all("EN 1992-1-1" in s.clause for s in result.steps)
    assert result.utilisation == result.design.utilisation
