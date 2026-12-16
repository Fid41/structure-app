"""BS 8666:2005 shape codes (spec 25 step 1b): hand calculations by Claude from the Table 3
formulas and Table 2 radii as transcribed in docs/verification/bs8666-shapes.md."""

import pytest

from engine.design.errors import DesignInputError
from engine.detailing.shapes import bar_mass_kg, shape


def test_straight_and_stock() -> None:
    assert shape("00", 12, A=3450).length_mm == 3450
    assert shape("01", 16, A=12000).length_mm == 12000


def test_l_bar_11_hand_calc() -> None:
    # Y16, r 32: 1000 + 500 - 0.5 × 32 - 16 = 1468; Y20, r 70: 1500 - 35 - 20 = 1445
    assert shape("11", 16, A=1000, B=500).length_mm == pytest.approx(1468)
    assert shape("11", 20, A=1000, B=500).length_mm == pytest.approx(1445)
    with pytest.raises(DesignInputError, match=r"shape 11: A 180 mm is less than P = 190 mm"):
        shape("11", 20, A=180, B=500)


def test_hooked_end_13_hand_calc() -> None:
    # Y12, r 24: B ≥ 2(24 + 12) = 72; C ≥ max(P 125, 72/2 + 60 = 96) = 125
    # L = 500 + 0.57 × 72 + 200 - 1.6 × 12 = 721.84
    assert shape("13", 12, A=500, B=72, C=200).length_mm == pytest.approx(721.84)
    with pytest.raises(DesignInputError, match=r"B 70 mm is less than 2\(r \+ d\) = 72 mm"):
        shape("13", 12, A=500, B=70, C=200)
    with pytest.raises(DesignInputError, match="C 120 mm is less than P and B/2 \\+ 5d = 125 mm"):
        shape("13", 12, A=500, B=72, C=120)
    with pytest.raises(DesignInputError, match="largest practical 400 mm"):
        shape("13", 12, A=900, B=410, C=900)


def test_u_bar_21_hand_calc() -> None:
    # Y16, r 32: L = 300 + 400 + 300 - 32 - 32 = 936; B ≥ 2(32 + 16) + 4 × 16 = 160
    assert shape("21", 16, A=300, B=400, C=300).length_mm == pytest.approx(936)
    assert shape("21", 16, A=300, B=160, C=300).length_mm == pytest.approx(696)
    with pytest.raises(DesignInputError, match=r"B 150 mm is less than 2\(r \+ d\) \+ 4d = 160"):
        shape("21", 16, A=300, B=150, C=300)


def test_crank_26_rules() -> None:
    assert shape("26", 20, A=1000, B=400, C=1000, D=150).length_mm == 2400
    # angled length ≥ 13d above 16 mm, 10d at 16 mm and below; offset ≥ 2d and less than B
    with pytest.raises(DesignInputError, match=r"B 250 mm is less than 13d \(cl. 8.9\) = 260"):
        shape("26", 20, A=1000, B=250, C=1000, D=150)
    assert shape("26", 16, A=1000, B=160, C=1000, D=40).length_mm == 2160
    with pytest.raises(DesignInputError, match=r"D 30 mm is less than 2d"):
        shape("26", 16, A=1000, B=160, C=1000, D=30)
    with pytest.raises(DesignInputError, match="offset D 200 mm must be less"):
        shape("26", 16, A=1000, B=200, C=1000, D=200)


def test_closed_link_51_minimised_equals_the_full_formula() -> None:
    # Y10: 2 × 400 + 2 × 200 + max(160, 160) = 1360; the full formula with (C) = (D) = 130 (the
    # Table 2 link projection P) gives 2(400 + 200 + 130) - 2.5 × 20 - 5 × 10 = 1360 as well
    assert shape("51", 10, A=400, B=200).length_mm == pytest.approx(1360)
    assert 2 * (400 + 200 + 130) - 2.5 * 20 - 5 * 10 == 1360
    # Y12: 16d = 192 governs: 1200 + 192
    assert shape("51", 12, A=400, B=200).length_mm == pytest.approx(1392)
    # outside dimension ≥ 2(r + d) + 4d = 2 × 30 + 40 = 100 mm for Y10
    with pytest.raises(DesignInputError, match="B 90 mm"):
        shape("51", 10, A=400, B=90)


def test_mass_and_bad_inputs() -> None:
    assert bar_mass_kg(16, 12000) == pytest.approx(0.00617 * 256 * 12)
    assert shape("00", 16, A=12000).mass_kg == pytest.approx(18.95424)
    with pytest.raises(DesignInputError, match="not one of"):
        shape("99", 16, A=100)  # type: ignore[arg-type]
    with pytest.raises(DesignInputError, match="takes dimensions A, B"):
        shape("11", 16, A=100)
    with pytest.raises(DesignInputError, match="A must be more than 0"):
        shape("00", 16, A=0)
    with pytest.raises(DesignInputError, match="Table 2"):
        shape("00", 14, A=1000)
