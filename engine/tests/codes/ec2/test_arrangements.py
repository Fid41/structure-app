"""EC2 pattern-loading arrangements (spec 03 step 2, unit 2.2).

EN 1992-1-1 cl. 5.1.3(1)P (VERIFY per NA, see factors.py):
- Recommended (CEN): alternate spans, and each pair of adjacent spans, at γG·Gk + γQ·Qk;
  other spans γG·Gk.
- UK NA: all spans, and alternate spans, at γG·Gk + γQ·Qk; other spans γG·Gk.
γG = γG,sup on every span. With the 6.10a/b rule both expressions are enveloped.
"""

import pytest

from engine.codes import CodeSettings, LoadArrangement
from engine.codes.ec2 import EC2, CombinationRule, EC2NationalAnnex

UK, CEN = EC2NationalAnnex.UK_NA, EC2NationalAnnex.CEN

ON = (1.35, 1.5)  # Expr. (6.10): (dead, imposed) on a loaded span
OFF = (1.35, 0.0)  # Expr. (6.10): on an unloaded span


def factors(a: LoadArrangement) -> list[tuple[float, float]]:
    return [
        (pytest.approx(g), pytest.approx(q))  # type: ignore[misc]
        for g, q in zip(a.dead_factors, a.imposed_factors, strict=True)
    ]


def by_name(
    na: EC2NationalAnnex, span_count: int, rule: CombinationRule = CombinationRule.EXPR_6_10
) -> dict[str, list[tuple[float, float]]]:
    code = EC2(CodeSettings(edition=na, combination_rule=rule))
    return {a.name: factors(a) for a in code.beam_load_arrangements(span_count)}


@pytest.mark.parametrize("na", [UK, CEN])
def test_single_span_is_all_loaded(na: EC2NationalAnnex) -> None:
    assert by_name(na, 1) == {"6.10: all spans loaded": [ON]}


def test_uk_na_three_spans_all_and_alternate() -> None:
    assert by_name(UK, 3) == {
        "6.10: all spans loaded": [ON, ON, ON],
        "6.10: alternate spans 1, 3 loaded": [ON, OFF, ON],
        "6.10: alternate span 2 loaded": [OFF, ON, OFF],
    }


def test_uk_na_four_spans_have_no_adjacent_arrangement() -> None:
    assert by_name(UK, 4) == {
        "6.10: all spans loaded": [ON] * 4,
        "6.10: alternate spans 1, 3 loaded": [ON, OFF, ON, OFF],
        "6.10: alternate spans 2, 4 loaded": [OFF, ON, OFF, ON],
    }


def test_cen_two_spans_adjacent_pair_is_all_spans() -> None:
    assert by_name(CEN, 2) == {
        "6.10: alternate span 1 loaded": [ON, OFF],
        "6.10: alternate span 2 loaded": [OFF, ON],
        "6.10: all spans loaded": [ON, ON],
    }


def test_cen_four_spans_alternate_and_adjacent() -> None:
    assert by_name(CEN, 4) == {
        "6.10: alternate spans 1, 3 loaded": [ON, OFF, ON, OFF],
        "6.10: alternate spans 2, 4 loaded": [OFF, ON, OFF, ON],
        "6.10: adjacent spans 1, 2 loaded": [ON, ON, OFF, OFF],
        "6.10: adjacent spans 2, 3 loaded": [OFF, ON, ON, OFF],
        "6.10: adjacent spans 3, 4 loaded": [OFF, OFF, ON, ON],
    }


def test_cen_has_no_all_spans_arrangement_beyond_two_spans() -> None:
    assert not any("all spans" in name for name in by_name(CEN, 3))


@pytest.mark.parametrize(("na", "xi"), [(UK, 0.925), (CEN, 0.85)])
def test_6_10ab_envelopes_both_expressions(na: EC2NationalAnnex, xi: float) -> None:
    result = by_name(na, 2, CombinationRule.EXPR_6_10AB)
    a_on, a_off = (1.35, 1.5 * 0.7), (1.35, 0.0)  # 6.10a: γG,sup; γQ·ψ0 (Category A/B)
    b_on, b_off = (xi * 1.35, 1.5), (xi * 1.35, 0.0)  # 6.10b: ξ·γG,sup; γQ
    if na is UK:
        assert result["6.10a: all spans loaded"] == [a_on, a_on]
        assert result["6.10b: all spans loaded"] == [b_on, b_on]
    else:
        assert result["6.10a: all spans loaded"] == [a_on, a_on]  # adjacent pair 1, 2
        assert result["6.10b: alternate span 1 loaded"] == [b_on, b_off]
    assert result["6.10a: alternate span 2 loaded"] == [a_off, a_on]
    assert result["6.10b: alternate span 2 loaded"] == [b_off, b_on]
    assert len(result) == 6


@pytest.mark.parametrize("na", [UK, CEN])
@pytest.mark.parametrize("rule", list(CombinationRule))
def test_clause_cites_5_1_3_with_the_na_and_expression(
    na: EC2NationalAnnex, rule: CombinationRule
) -> None:
    code = EC2(CodeSettings(edition=na, combination_rule=rule))
    for a in code.beam_load_arrangements(3):
        expr = a.name.split(":")[0]
        assert a.clause == code.clause_en1992(f"cl. 5.1.3(1)P, with EN 1990 Expr. ({expr})")
