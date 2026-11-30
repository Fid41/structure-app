"""Imposed load reduction with the number of floors carried (spec 15 step 3a).

Expected values from the documents as quoted by the founder (all VERIFY, see the tracker):
- BS 6399-1:1996 Table 2: 1 floor 0 %, 2: 10 %, 3: 20 %, 4: 30 %, 5-10: 40 %, over 10: 50 %.
- BS EN 1991-1-1 UK NA NA.2.6: αn = 1.1 - n/10 (n ≤ 5), 0.6 (5 < n ≤ 10), 0.5 (n > 10).
- EN 1991-1-1 cl. 6.3.1.2(11) Expr. (6.2): αn = (2 + (n - 2)ψ0)/n for n > 2, ψ0 = 0.7.
"""

import pytest

from engine.codes import CodeSettings, DesignCodeError, ImposedReduction
from engine.codes.bs8110 import BS8110, BS8110Edition
from engine.codes.ec2 import EC2, EC2NationalAnnex

BS = BS8110()
BS_ORIGINAL = BS8110(CodeSettings(edition=BS8110Edition.ORIGINAL_1997))
UK = EC2(CodeSettings(edition=EC2NationalAnnex.UK_NA))
CEN = EC2(CodeSettings(edition=EC2NationalAnnex.CEN))


@pytest.mark.parametrize(
    ("floors", "factor"),
    [(1, 1.0), (2, 0.9), (3, 0.8), (4, 0.7), (5, 0.6), (10, 0.6), (11, 0.5), (20, 0.5)],
)
def test_bs6399_table_2(floors: int, factor: float) -> None:
    for code in (BS, BS_ORIGINAL):  # the BS 8110 edition does not change BS 6399
        assert code.imposed_reduction(floors).factor == pytest.approx(factor)


@pytest.mark.parametrize(
    ("floors", "factor"),
    [(1, 1.0), (2, 0.9), (3, 0.8), (5, 0.6), (6, 0.6), (10, 0.6), (11, 0.5), (15, 0.5)],
)
def test_uk_na_alpha_n(floors: int, factor: float) -> None:
    assert UK.imposed_reduction(floors).factor == pytest.approx(factor)


@pytest.mark.parametrize(
    ("floors", "factor"),
    [
        (1, 1.0),
        (2, 1.0),
        (3, (2 + 1 * 0.7) / 3),  # 0.9
        (5, (2 + 3 * 0.7) / 5),  # 0.82
        (11, (2 + 9 * 0.7) / 11),  # 0.754545
    ],
)
def test_cen_alpha_n(floors: int, factor: float) -> None:
    assert CEN.imposed_reduction(floors).factor == pytest.approx(factor)
    assert CEN.imposed_reduction(5).factor == pytest.approx(0.82)
    assert CEN.imposed_reduction(11).factor == pytest.approx(0.754545, abs=1e-6)


def test_bs_texts() -> None:
    r = BS.imposed_reduction(5)
    assert r.floors == 5
    assert r.clause == "BS 6399-1:1996 Table 2"
    assert r.substituted == "n = 5: 1 - 40 % = 0.6"
    assert "no ψ factors" in r.note  # BS: no conflict with ψ, noted


def test_ec2_texts_name_the_annex_and_the_psi_rule() -> None:
    uk = UK.imposed_reduction(2)
    assert uk.clause == "BS EN 1991-1-1:2002 + UK NA cl. 6.3.1.2(11) and NA.2.6"
    assert uk.substituted == "αn = 1.1 - 2/10 = 0.9"
    assert UK.imposed_reduction(7).substituted == "n = 7: αn = 0.6"
    cen = CEN.imposed_reduction(5)
    assert cen.clause == "EN 1991-1-1:2002 (recommended values) cl. 6.3.1.2(11), Expr. (6.2)"
    assert cen.substituted == "αn = (2 + (5 - 2) × 0.7)/5 = 0.82"
    assert CEN.imposed_reduction(2).substituted == "n = 2 ≤ 2: αn = 1"
    for r in (uk, cen):
        assert "cl. 6.2.2(2)" in r.note
        assert "only one of ψ and αn" in r.note


@pytest.mark.parametrize("code", [BS, UK, CEN])
@pytest.mark.parametrize("floors", [0, -1])
def test_floors_must_be_at_least_one(code: BS8110 | EC2, floors: int) -> None:
    with pytest.raises(DesignCodeError, match="at least 1"):
        code.imposed_reduction(floors)


@pytest.mark.parametrize(
    "changes",
    [{"floors": 0}, {"factor": 0.0}, {"factor": 1.01}, {"factor": float("nan")}, {"note": " "}],
)
def test_record_rejects_bad_values(changes: dict[str, object]) -> None:
    fields: dict[str, object] = {
        "floors": 2,
        "factor": 0.9,
        "clause": "cl. 1",
        "formula": "f",
        "substituted": "s",
        "note": "n",
    } | changes
    with pytest.raises(DesignCodeError):
        ImposedReduction(**fields)  # type: ignore[arg-type]
