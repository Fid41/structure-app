"""Unit conversions (spec 02 step 5). Factors are exact SI definitions."""

from collections.abc import Callable

import pytest

from engine import units

Conversion = Callable[[float], float]


@pytest.mark.parametrize(
    ("convert", "value", "expected"),
    [
        (units.kn_to_n, 1.0, 1000.0),
        (units.n_to_kn, 2500.0, 2.5),
        (units.knm_to_nmm, 185.0, 185e6),
        (units.nmm_to_knm, 1e6, 1.0),
        (units.m_to_mm, 5.4, 5400.0),
        (units.mm_to_m, 300.0, 0.3),
        (units.n_per_mm_to_kn_per_m, 25.0, 25.0),
        (units.kn_per_m_to_n_per_mm, 51.0, 51.0),
        (units.kpa_to_n_per_mm2, 25.0, 0.025),
        (units.n_per_mm2_to_kpa, 0.15, 150.0),
        (units.kn_per_m2_to_n_per_mm2, 1.5, 0.0015),
        (units.n_per_mm2_to_kn_per_m2, 0.004, 4.0),
    ],
)
def test_known_values(convert: Conversion, value: float, expected: float) -> None:
    assert convert(value) == pytest.approx(expected)


PAIRS: list[tuple[Conversion, Conversion]] = [
    (units.kn_to_n, units.n_to_kn),
    (units.knm_to_nmm, units.nmm_to_knm),
    (units.m_to_mm, units.mm_to_m),
    (units.n_per_mm_to_kn_per_m, units.kn_per_m_to_n_per_mm),
    (units.kpa_to_n_per_mm2, units.n_per_mm2_to_kpa),
    (units.kn_per_m2_to_n_per_mm2, units.n_per_mm2_to_kn_per_m2),
]


@pytest.mark.parametrize(("there", "back"), PAIRS, ids=lambda f: f.__name__)
@pytest.mark.parametrize("value", [0.0, 1.0, -12.5, 3.75e4])
def test_round_trip(there: Conversion, back: Conversion, value: float) -> None:
    assert back(there(value)) == pytest.approx(value)
    assert there(back(value)) == pytest.approx(value)


@pytest.mark.parametrize("value", [0.0, 1.0, 25.0, -7.5])
def test_kpa_and_kn_per_m2_agree(value: float) -> None:
    assert units.kpa_to_n_per_mm2(value) == units.kn_per_m2_to_n_per_mm2(value)
