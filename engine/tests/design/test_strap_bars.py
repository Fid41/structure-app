"""Strap beam bars (spec 25 step 2d-2, founder): bottom bars = the largest of the sagging
bars, the hogging design's compression bars, the Table 3.25 minimum on the bottom face and 2
hangers at the smallest main bar; side bars over 750 mm deep (BS 8110 cl. 3.12.11.2.6).
Hand calcs by Claude (not an engineer), on the strap of `test_strap` (BS 8110 Amd 3, fcu 30,
fy 460, cover 50, links φ10, ULS 1.4Gk + 1.6Qk, P1 800 kN, R1 1096.98 kN, w 447.75 kN/m,
L1 2450, x1 150, g 6.048 kN/m beyond L1 to x 4000):
- sagging: at the boundary column, before P1, M = w x1² / 2 = 447.75 × 0.15² / 2 = 5.037;
  at L1 R1 × 1.225 - 800 × 2.3 = -496.2; at 4.000 R1 × 2.775 - 800 × 3.85 - 6.048 × 1.55² / 2
  = -43.15; zero shear beyond L1 at 2.45 + 296.98 / 6.048 = 51.6 m, past the strap: the
  largest sagging is 5.037 kN·m at x 150.
- 300 × 600, M_hog 594.69: d 527.5, K = 594.69e6 / (300 × 527.5² × 30) = 0.2375 > 0.156,
  so compression bars are needed and govern the bottom.
- 300 × 1000: As,min = 0.13 % × 300 × 1000 = 390 mm²; side bars φ ≥ √(250 × 300 / 460)
  = 12.77 → Y16 (≥ the smallest main bar 12), zone 2/3 × 1000 = 666.7 mm from the top,
  bars from the top bars' centre (50 + 10 + φ/2) at ≤ 250: ⌈(666.7 - 60 - φ/2) / 250⌉ = 3
  per face for φ 16-25.
- fy 410: As,min = 0.24 × 250 / 410 = 0.1463 % (Table 3.25 scaled from fy 250, founder).
"""

from dataclasses import replace

import pytest

from design.test_strap import BEAMS, CODE, DETAILING, PADS, inputs
from engine.codes.bs8110.beam import BeamMaterials
from engine.codes.ec2.beam import EC2BeamMaterials
from engine.codes.ec2.code import EC2
from engine.design.pad_rules import _BS8110Pads, _EC2Pads
from engine.design.quick_beam_codes import BS8110BeamInputs, EC2BeamInputs
from engine.design.strap import _Section, design_strap, forces, sagging
from engine.detailing.bars import bar_area_mm2

REL = 1e-3


def steps_of(d: object) -> dict[str, object]:
    return {s.id: s.value for s in d.steps}  # type: ignore[attr-defined]


def test_largest_sagging_along_the_strap_hand_calc() -> None:
    fs = forces(inputs(beam=(300, 600)), 2450, 300, 600)
    _, x, m = sagging(fs)
    assert x == 150 and m / 1e6 == pytest.approx(5.037, rel=REL)
    assert fs[0].moment(2450) / 1e6 == pytest.approx(-496.2, rel=REL)
    assert fs[0].moment(4000) / 1e6 == pytest.approx(-43.15, rel=2 * REL)


def test_compression_bars_of_the_hogging_design_govern() -> None:
    d = design_strap(inputs(beam=(300, 600)), CODE, PADS, BEAMS, DETAILING)
    s = steps_of(d)
    assert s["beam.F1.strap.flexure.strap.K"] == pytest.approx(0.2375, rel=REL)
    assert d.beam_bars.bottom_rule == "compression bars of the hogging design"
    assert d.bars["strap_bottom"] == s["beam.F1.strap.detailing.strap.bars2"]
    assert s["foundation.F1.strap.M_sag"] == pytest.approx(5.037, rel=REL)
    assert d.beam_bars.stored()["bottom_rule"] == d.beam_bars.bottom_rule


def test_minimum_steel_governs_a_deep_strap_and_side_bars_are_given() -> None:
    d = design_strap(inputs(beam=(300, 1000)), CODE, PADS, BEAMS, DETAILING)
    s = steps_of(d)
    assert s["beam.F1.strap.detailing.strap_bottom.as_min"] == pytest.approx(390, rel=REL)
    assert d.beam_bars.bottom_rule == "minimum steel (Table 3.25)"
    assert d.bars["strap_bottom"] == s["beam.F1.strap.detailing.strap_bottom.bars"]
    assert d.beam_bars.side_mm == 16 and d.beam_bars.side_per_face == 3
    assert s["foundation.F1.strap.side_bars"] == "3Y16 each face"
    assert d.bars["strap_side"] == "3Y16 each face"


def test_sagging_bars_govern_when_the_strap_sags() -> None:
    section = _Section(inputs(), CODE, BEAMS, DETAILING, 300, 600)
    steps, _, bars = section.run(50e6, 300e6, 100e3)
    s = {x.id: x.value for x in steps}
    assert bars.bottom_rule == "sagging bars"
    # As = 300e6 / (400 × 0.95 × 527.5) ≈ 1497 mm² > As,min 234
    assert float(s["beam.F1.strap.flexure.strap_bottom.As"]) > 1400
    assert bars.bottom is not None and bars.bottom.area_mm2 >= 1497 - 1


def test_hangers_never_exceed_the_minimum_bars() -> None:
    """The minimum-steel bars obey the smallest main bar and ≥ 2 bars, so 2 hangers tie at
    most and the minimum is named."""
    section = _Section(inputs(), CODE, BEAMS, DETAILING, 230, 400)
    _, _, bars = section.run(10e6, 0.0, 10e3)
    assert bars.bottom_rule == "minimum steel (Table 3.25)"
    assert bars.bottom is not None and bars.bottom.area_mm2 >= 2 * bar_area_mm2(12) - 1e-9


def test_minimum_steel_at_fy_410() -> None:
    pads = _BS8110Pads(CODE, BeamMaterials(30, 410), (24.0, 50.0, (12.0, 16.0, 20.0, 25.0), "Y"))
    beams = BS8110BeamInputs(30, 410, 410, "moderate")
    d = design_strap(inputs(beam=(300, 1000)), CODE, pads, beams, DETAILING)
    as_min = steps_of(d)["beam.F1.strap.detailing.strap_bottom.as_min"]
    assert as_min == pytest.approx(0.24 * 250 / 410 / 100 * 300 * 1000, rel=REL)


def test_no_side_bars_at_750_or_for_ec2() -> None:
    assert CODE.beam_side_bars(300, 750, 460) is None
    rule = CODE.beam_side_bars(300, 751, 460)
    assert rule is not None and rule.max_spacing_mm == 250
    assert rule.min_diameter_mm == pytest.approx((250 * 300 / 460) ** 0.5)
    assert CODE.beam_side_bars(600, 900, 460).min_diameter_mm == pytest.approx(  # type: ignore[union-attr]
        (250 * 500 / 460) ** 0.5
    )  # b ≤ 500
    assert EC2().beam_side_bars(300, 999, 500) is None
    ec2_rule = EC2().beam_side_bars(300, 1000, 500)
    assert ec2_rule is not None
    assert ec2_rule.warning == "surface reinforcement needed (cl. 7.3.3/9.2.4), not detailed"


def test_ec2_deep_strap_warns_of_surface_reinforcement() -> None:
    code = EC2()
    pads = _EC2Pads(code, EC2BeamMaterials(30, 500), (25.0, 50.0, (12.0, 16.0, 20.0, 25.0), "Y"))
    beams = EC2BeamInputs(30, 500, 500)
    i = replace(inputs(beam=(300, 1000)), dead_factors=(1.35,), concrete_unit_weight_kN_per_m3=25)
    d = design_strap(i, code, pads, beams, DETAILING)
    warning = "F1 strap beam: surface reinforcement needed (cl. 7.3.3/9.2.4), not detailed"
    assert d.beam_bars.warnings == (warning,)
    assert d.beam_bars.side_mm is None and d.bars["strap_side"] == ""
    assert steps_of(d)["foundation.F1.strap.side_bars"] == (
        "surface reinforcement needed (cl. 7.3.3/9.2.4), not detailed"
    )


def test_side_bars_from_the_tension_face_or_both_faces() -> None:
    """300 × 1000, φ ≥ 12.77 → Y16. Hogging only: from the top bars' centre (60 + φtop/2)
    over 2h/3 = 666.7. Sagging only: from the bottom bars. Both (the moment reverses): the
    whole depth between top and bottom bars, ⌈(1000 - to top - to bottom) / 250⌉ - 1."""
    section = _Section(inputs(), CODE, BEAMS, DETAILING, 300, 1000)
    for m_hog, m_sag, word in ((400e6, 0.0, "top"), (0.0, 400e6, "bottom")):
        steps, _, bars = section.run(m_hog, m_sag, 100e3)
        face = bars.top if word == "top" else bars.bottom
        assert face is not None
        expected = -(-(1000 * 2 / 3 - 60 - face.diameter_mm / 2) // 250)
        assert bars.side_per_face == expected
        step = next(x for x in steps if x.id.endswith("side_bars"))
        assert f"the {word} (tension) face" in step.title
    steps, _, bars = section.run(400e6, 100e6, 100e3)
    assert bars.top is not None and bars.bottom is not None
    between = 1000 - 120 - bars.top.diameter_mm / 2 - bars.bottom.diameter_mm / 2
    assert bars.side_per_face == -(-between // 250) - 1
    assert "both faces" in next(x for x in steps if x.id.endswith("side_bars")).title


def test_links_closer_than_75_fail_with_rechecked_fixes() -> None:
    """The engineer's 300 × 600 strap: v 4.21 near vmax 4.38 needs Asv/sv 2.473, so 2 legs
    of φ10 at sv 63.5 → 50 mm < 75 (practical minimum). Each fix, applied, passes."""
    i = inputs(beam=(300, 600))
    d = design_strap(i, CODE, PADS, BEAMS, DETAILING)
    s = steps_of(d)
    assert s["foundation.F1.strap.link_spacing_min"] == 50
    assert d.status == "fail"
    # only a deeper strap: more or larger links would change every beam's setting (founder)
    fixes = {sug.field: (sug, edit) for sug, edit in d.fixes}
    assert set(fixes) == {"strap_beam"}
    sug, edit = fixes["strap_beam"]
    assert "foundation.F1.strap.link_spacing_min" in sug.check_ids
    h = sug.proposed_value
    assert isinstance(h, float)
    assert edit == {
        "kind": "set_property",
        "element_ids": ["F1"],
        "field": "strap_beam",
        "value": {"b_mm": 300, "h_mm": h},
    }
    deeper = design_strap(replace(i, given_beam_mm=(300, h)), CODE, PADS, BEAMS, DETAILING)
    one_less = replace(i, given_beam_mm=(300, h - 50))
    assert deeper.status == "pass"
    assert design_strap(one_less, CODE, PADS, BEAMS, DETAILING).status == "fail"
