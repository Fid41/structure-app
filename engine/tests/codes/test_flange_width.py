"""Effective flange width of a beam in sagging (spec 18 step 1a), hand calcs per code.

BS 8110-1 cl. 3.4.1.5: bw + lz/5 (T), bw + lz/10 (L), or the actual width if less; lz = L
simply supported, 0.7 L continuous. EN 1992-1-1 cl. 5.3.2.1: beff,i = min(0.2 bi + 0.1 l0,
0.2 l0, bi), l0 = l / 0.85 l / 0.7 l (Fig. 5.2). All VERIFY in the code modules.
"""

import pytest

from engine.codes import DesignCode, get_code
from engine.codes.base import CodeSettings, FlangeWidthInput, SpanType
from engine.codes.errors import DesignCodeError

BS = get_code("BS8110")
EC2_UK = get_code("EC2")
EC2_CEN = get_code("EC2", CodeSettings(edition="Recommended (CEN)"))


def flange(span_type: SpanType, span_mm: float, *outstands_mm: float) -> FlangeWidthInput:
    return FlangeWidthInput("B1", "span1", 230.0, span_mm, span_type, outstands_mm)


def test_bs_t_beam_continuous_uses_lz_over_5() -> None:
    # lz = 0.7 × 6000 = 4200; bf = 230 + 4200/5 = 1070 < actual 230 + 2000 + 2000
    result = BS.beam_flange_width(flange("interior", 6000, 2000, 2000))
    assert result.bf_mm == pytest.approx(1070.0)
    values = {s.id.rsplit(".", 1)[1]: s.value for s in result.steps}
    assert values == {"lz": 4200.0, "bf_rule": 1070.0, "bf_actual": 4230.0, "bf": 1070.0}
    # an end span is continuous too
    assert BS.beam_flange_width(flange("end", 6000, 2000, 2000)).bf_mm == pytest.approx(1070.0)


def test_bs_l_beam_simply_supported_takes_the_actual_width_if_less() -> None:
    # lz = 6000; by rule 230 + 600 = 830; actual 230 + 400 = 630 governs
    result = BS.beam_flange_width(flange("simply_supported", 6000, 400))
    assert result.bf_mm == pytest.approx(630.0)
    rule = next(s for s in result.steps if s.id.endswith(".bf_rule"))
    assert (rule.value, rule.formula) == (830.0, "bf = bw + lz/10")
    assert rule.title == "Flange width by rule (L-beam)"


def test_ec2_interior_t_beam() -> None:
    # l0 = 0.7 × 6000 = 4200; beff,i = min(0.2 × 2000 + 420, 840, 2000) = 820; 230 + 2 × 820
    for code in (EC2_UK, EC2_CEN):
        result = code.beam_flange_width(flange("interior", 6000, 2000, 2000))
        assert result.bf_mm == pytest.approx(1870.0)
        assert [s.value for s in result.steps] == pytest.approx([4200.0, 820.0, 820.0, 1870.0])


def test_ec2_outstand_limited_by_bi_and_by_0_2_l0() -> None:
    # end span: l0 = 0.85 × 6000 = 5100; bi 300: min(60 + 510, 1020, 300) = 300 → 530
    assert EC2_UK.beam_flange_width(flange("end", 6000, 300)).bf_mm == pytest.approx(530.0)
    # simply supported 4 m: l0 4000; bi 3000: min(600 + 400, 800, 3000) = 800 → 1030
    assert EC2_UK.beam_flange_width(flange("simply_supported", 4000, 3000)).bf_mm == (
        pytest.approx(1030.0)
    )


def test_steps_cite_the_clause_with_the_edition_and_have_unique_ids() -> None:
    bs = BS.beam_flange_width(flange("interior", 6000, 2000, 2000)).steps
    ec2 = EC2_UK.beam_flange_width(flange("interior", 6000, 2000, 2000)).steps
    assert all("cl. 3.4.1.5" in s.clause and "BS 8110-1:1997" in s.clause for s in bs)
    assert all("cl. 5.3.2.1" in s.clause and "UK NA" in s.clause for s in ec2)
    for steps in (bs, ec2):
        assert len({s.id for s in steps}) == len(steps)
        assert all(s.id.startswith("beam.B1.geometry.span1.") for s in steps)
        assert all(s.group == "geometry" and s.unit == "mm" for s in steps)


@pytest.mark.parametrize("code", [BS, EC2_UK, EC2_CEN])
@pytest.mark.parametrize("span_type", ["simply_supported", "end", "interior"])
def test_width_lies_between_the_web_and_the_actual_width(
    code: DesignCode, span_type: SpanType
) -> None:
    for outstands in ((100.0,), (5000.0,), (150.0, 2500.0), (3000.0, 3000.0)):
        bf = code.beam_flange_width(flange(span_type, 7500, *outstands)).bf_mm
        assert 230.0 < bf <= 230.0 + sum(outstands) + 1e-9


def test_input_is_checked() -> None:
    with pytest.raises(DesignCodeError, match="one \\(L\\) or two \\(T\\)"):
        flange("end", 6000)
    with pytest.raises(DesignCodeError, match="must be > 0"):
        flange("end", 6000, 0.0)


def test_ec2_published_jrc_end_span_t_beam() -> None:
    """JRC report EUR 26566 EN (2014), "Eurocode 2: Background & Applications - Design of
    Concrete Buildings - Worked Examples", Ch. 3, p. 54: end span 7125 mm, l0 = 0.85 l,
    bi 2875 mm each side, bw 250: beff,i 1181, beff 2611 mm (CEN, same as UK NA here)."""
    ec2 = get_code("EC2", CodeSettings(edition="Recommended (CEN)"))
    width = ec2.beam_flange_width(
        FlangeWidthInput("B2", "span1", 250.0, 7125.0, "end", (2875.0, 2875.0))
    )
    assert width.bf_mm == pytest.approx(2611.0, rel=0.02)
