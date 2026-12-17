"""Anchorage, lap and mandrel lengths (spec 25 step 1a).

BS 8110 source: docs/verification/bs8110-detailing.md. Equations 48 / 49 with fs = fy / γms
reproduce the printed Table 3.27 under the "1997 original" edition (fs = fy / 1.05, the 0.95 fy
the table is built on), rounded UP to whole multiples of φ. Columns checked: grade 250 plain,
grade 460 plain, grade 460 deformed type 2 (type 1 and fabric are not used by the engine; the
fcu 40 type 1 "2.0 × lap" 81 is the founder's likely misprint). EC2: hand calculations by Claude
from EN 1992-1-1 cl. 8.3 / 8.4 / 8.7 (every EC2 value VERIFY)."""

import pytest

from codes.fake_code import FakeCode
from engine.codes.base import BarSurface, BondInput, CodeSettings
from engine.codes.bs8110.code import BS8110
from engine.codes.bs8110.edition import BS8110Edition
from engine.codes.ec2.code import EC2
from engine.codes.errors import DesignCodeError
from engine.design.errors import DesignInputError

ORIGINAL = BS8110(CodeSettings(edition=BS8110Edition.ORIGINAL_1997.value))
AMD3 = BS8110()
EC = EC2()

# Table 3.27 (as printed): fcu → (250 plain, 460 plain, 460 type 2) per row.
TABLE_3_27 = {
    25: {"t": (43, 79, 44), "t14": (60, 110, 62), "t20": (85, 157, 88), "c": (34, 63, 35)},
    30: {"t": (39, 72, 40), "t14": (55, 100, 56), "t20": (78, 143, 80), "c": (32, 58, 32)},
    35: {"t": (36, 67, 38), "t14": (51, 93, 52), "t20": (72, 133, 75), "c": (29, 53, 30)},
    40: {"t": (34, 62, 35), "t14": (48, 87, 49), "t20": (68, 124, 70), "c": (27, 50, 28)},
}
COLUMNS: tuple[tuple[float, BarSurface], ...] = (
    (250.0, "plain"),
    (460.0, "plain"),
    (460.0, "deformed"),
)


def bs(
    fcu: float, fy: float, surface: BarSurface, poor_bond: bool = False, close_laps: bool = False
) -> BondInput:
    return BondInput(
        "B1", "span1", 20.0, fcu, fy, surface=surface, poor_bond=poor_bond, close_laps=close_laps
    )


@pytest.mark.parametrize("fcu", [25, 30, 35, 40])
def test_bs8110_reproduces_table_3_27_under_the_1997_original(fcu: int) -> None:
    row = TABLE_3_27[fcu]
    for k, (fy, surface) in enumerate(COLUMNS):
        plain = ORIGINAL.bond_lengths(bs(fcu, fy, surface))
        top = ORIGINAL.bond_lengths(bs(fcu, fy, surface, poor_bond=True))
        both = ORIGINAL.bond_lengths(bs(fcu, fy, surface, poor_bond=True, close_laps=True))
        for got, printed in (
            (plain.tension_anchorage_mm, row["t"][k]),
            (plain.compression_anchorage_mm, row["c"][k]),
            (top.tension_lap_mm, row["t14"][k]),
            (both.tension_lap_mm, row["t20"][k]),
            (plain.compression_lap_mm, row["t"][k]),  # printed compression lap = tension row
        ):
            # the table rounds 0.95 fy up to whole φ; fy / 1.05 is 0.25 % above 0.95 fy
            assert printed - 1 < got / 20 <= printed * 1.003


def test_bs8110_amd3_hand_calc() -> None:
    """Y16, fcu 30, fy 460, Amd 3: fs = 400, fbu = 0.5 √30 = 2.7386 (tension), 0.63 √30 = 3.4507
    (compression); lb = 400 × 16 / (4 fbu) = 584.24 / 463.68 mm; lap 584.24, compression lap
    max(1.25 × 463.68, 584.24) = 584.24; mandrel 64 mm (BS 8666 Table 2)."""
    r = AMD3.bond_lengths(BondInput("B1", "span1", 16, 30, 460))
    assert r.tension_anchorage_mm == pytest.approx(400 * 16 / (4 * 0.5 * 30**0.5))
    assert r.tension_anchorage_mm == pytest.approx(584.24, abs=0.01)
    assert r.compression_anchorage_mm == pytest.approx(463.68, abs=0.01)
    assert r.tension_lap_mm == r.tension_anchorage_mm
    assert r.compression_lap_mm == r.tension_anchorage_mm
    assert r.mandrel_mm == 64
    ids = [s.id for s in r.steps]
    assert ids == [
        f"beam.B1.detailing.span1.bond16.{k}"
        for k in ("fbu", "lb_t", "lb_c", "lap_t", "lap_c", "mandrel")
    ]
    assert all(s.clause.startswith("BS 8110-1:1997 + Amd 3 (2007)") for s in r.steps)


def test_bs8110_minimum_lap_and_bar_type_rules() -> None:
    # Y8, fcu 40: max(1.25 lc, lt) = 400 × 8 / (4 × 0.5 × √40) = 253.0 < 300 mm minimum
    small = AMD3.bond_lengths(BondInput("B1", "span1", 8, 40, 460))
    assert small.compression_lap_mm == 300
    # fy 250 bars are plain; fy 410 and 460 deformed
    mild = AMD3.bond_lengths(BondInput("B1", "span1", 16, 30, 250))
    assert mild.tension_anchorage_mm == pytest.approx(250 / 1.15 * 16 / (4 * 0.28 * 30**0.5))
    y410 = AMD3.bond_lengths(BondInput("B1", "span1", 16, 30, 410))
    assert y410.tension_anchorage_mm == pytest.approx(410 / 1.15 * 16 / (4 * 0.5 * 30**0.5))
    # beams without the minimum links take the plain β; slabs never do
    no_links = AMD3.bond_lengths(BondInput("B1", "span1", 16, 30, 460, beam_without_links=True))
    assert no_links.tension_anchorage_mm == pytest.approx(400 * 16 / (4 * 0.28 * 30**0.5))
    slab = AMD3.bond_lengths(
        BondInput("S1", "span1", 16, 30, 460, element_kind="slab", beam_without_links=True)
    )
    assert slab.tension_anchorage_mm == pytest.approx(584.24, abs=0.01)


def test_bs8110_mandrel_from_bs8666_table_2() -> None:
    expected = {6: 24, 8: 32, 10: 40, 12: 48, 16: 64, 20: 140, 25: 175, 32: 224, 40: 280}
    for d, m in expected.items():
        assert AMD3.bond_lengths(BondInput("B1", "span1", d, 30, 460)).mandrel_mm == m
    with pytest.raises(DesignInputError, match="Table 2"):
        AMD3.bond_lengths(BondInput("B1", "span1", 14, 30, 460))


def test_ec2_hand_calc() -> None:
    """Y16, fck 30, fyk 500, good bond: fctm = 0.30 × 30^(2/3) = 2.8965, fctd = 0.7 × 2.8965 / 1.5
    = 1.3517, fbd = 2.25 × 1.3517 = 3.0413, fyd = 434.78; lb,rqd = 16/4 × 434.78 / 3.0413 = 571.8;
    l0 = 1.5 × 571.8 = 857.7 (100 % lapped); mandrel 4 × 16 = 64 mm."""
    r = EC.bond_lengths(BondInput("B1", "span1", 16, 30, 500))
    fctd = 0.7 * 0.30 * 30 ** (2 / 3) / 1.5
    lb = 16 / 4 * (500 / 1.15) / (2.25 * fctd)
    assert lb == pytest.approx(571.8, abs=0.1)
    assert r.tension_anchorage_mm == pytest.approx(lb)
    assert r.compression_anchorage_mm == pytest.approx(lb)
    assert r.tension_lap_mm == pytest.approx(1.5 * lb)
    assert r.mandrel_mm == 64
    assert all("EN 1992-1-1" in s.clause for s in r.steps)


def test_ec2_bond_conditions_alpha6_and_floors() -> None:
    good = EC.bond_lengths(BondInput("B1", "span1", 16, 30, 500))
    poor = EC.bond_lengths(BondInput("B1", "span1", 16, 30, 500, poor_bond=True))
    assert poor.tension_anchorage_mm == pytest.approx(good.tension_anchorage_mm / 0.7)
    half = EC.bond_lengths(BondInput("B1", "span1", 16, 30, 500, lapped_percent=50))
    assert half.tension_lap_mm == pytest.approx(2**0.5 * good.tension_anchorage_mm)
    # φ40: η2 = (132 - 40) / 100 = 0.92; mandrel 7 × 40 = 280
    big = EC.bond_lengths(BondInput("B1", "span1", 40, 30, 500))
    assert big.tension_anchorage_mm == pytest.approx(good.tension_anchorage_mm * 40 / 16 / 0.92)
    assert big.mandrel_mm == 280
    # φ6, fck 50, 20 % lapped: α6 = 1.0, l0 = lb,rqd ≈ 144 mm < the 200 mm floor
    floor = EC.bond_lengths(BondInput("B1", "span1", 6, 50, 410, lapped_percent=20))
    assert floor.tension_lap_mm == 200
    with pytest.raises(DesignCodeError, match="fck ≤ 50"):
        EC.bond_lengths(BondInput("B1", "span1", 16, 55, 500))


def test_inputs_are_checked_and_the_fake_code_answers() -> None:
    with pytest.raises(DesignCodeError):
        BondInput("B1", "span1", 0, 30, 460)
    with pytest.raises(DesignCodeError):
        BondInput("B1", "span1", 16, 30, 460, lapped_percent=0)
    assert FakeCode().bond_lengths(BondInput("B1", "span1", 10, 30, 460)).tension_lap_mm == 500


def test_lap_factor_from_the_actual_cover_and_lap_spacing() -> None:
    """cl. 3.12.8.13 (founder, spec 25 step 2b): × 1.4 only where the actual cover (nominal +
    link) is < 2φ at the top as cast or at a corner, or adjacent laps are closer than
    max(75, 6φ); both conditions × 2.0."""
    from engine.codes.bs8110.code import BS8110

    code = BS8110()

    def lap(cover: float, clear: float | None, top: bool = True) -> float:
        bond = BondInput("B1", "bbs", 20, 30, 460, poor_bond=top, close_laps=True,
                         cover_mm=cover, lap_clear_mm=clear)  # fmt: skip
        return code.bond_lengths(bond).tension_lap_mm

    lt = 400 * 20 / (4 * 0.5 * 30**0.5)  # 730.3
    assert lap(30 + 10, None) == pytest.approx(lt)  # Y20, 30 cover + Y10 link = 40 = 2φ: × 1.0
    assert lap(30 + 10, 200) == pytest.approx(lt)  # laps 200 apart ≥ 120
    assert lap(30 + 8, None) == pytest.approx(2.0 * lt)  # 38 < 40: top as cast (a) and corner (b)
    assert lap(30 + 10, 70) == pytest.approx(1.4 * lt)  # laps 70 apart < max(75, 120)
    assert lap(30 + 8, 70) == pytest.approx(2.0 * lt)  # both
    assert lap(30 + 8, None, top=False) == pytest.approx(1.4 * lt)  # corner only
