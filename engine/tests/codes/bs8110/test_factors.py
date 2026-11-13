"""Verification: BS 8110 load and material factors equal the code tables (default edition).

Edition-dependent values (steel γm, clause text) are tested in test_editions.py.

Sources:
- BS 8110-1:1997 Table 2.1 (ULS load factors γf)
- BS 8110-1:1997 Table 2.2 (material factors γm, persistent)
- BS 8110-1:1997 cl. 2.4.4.2 (γm for accidental situations)       VERIFY
- BS 8110-2:1985 cl. 3.3.3 (SLS load factors)                     VERIFY
Expected values are exact table values; no tolerance needed.
"""

import pytest

from engine.codes import GammaMPurpose, LoadCombination, LoadFactor
from engine.codes.bs8110 import BS8110

CODE = BS8110()


def _by_name(combinations: tuple[LoadCombination, ...]) -> dict[str, LoadCombination]:
    return {c.name: c for c in combinations}


def test_name() -> None:
    assert CODE.name == "BS8110"


def test_uls_combinations_match_table_2_1() -> None:
    uls = _by_name(CODE.uls_combinations())
    assert dict(uls["ULS 1: dead + imposed"].factors) == {
        "dead": LoadFactor(1.4, 1.0),
        "imposed": LoadFactor(1.6, 0.0),
    }
    assert dict(uls["ULS 2: dead + wind"].factors) == {
        "dead": LoadFactor(1.4, 1.0),
        "wind": LoadFactor(1.4, 1.4),
    }
    assert dict(uls["ULS 3: dead + wind + imposed"].factors) == {
        "dead": LoadFactor(1.2, 1.2),
        "imposed": LoadFactor(1.2, 1.2),
        "wind": LoadFactor(1.2, 1.2),
    }
    assert len(uls) == 3
    assert all(c.clause == "BS 8110-1:1997 + Amd 3 (2007) Table 2.1" for c in uls.values())


def test_sls_combinations_match_part_2_cl_3_3_3() -> None:
    sls = _by_name(CODE.sls_combinations())
    assert dict(sls["SLS 1: dead + imposed"].factors) == {
        "dead": LoadFactor(1.0, 1.0),
        "imposed": LoadFactor(1.0, 0.0),
    }
    assert dict(sls["SLS 2: dead + wind"].factors) == {
        "dead": LoadFactor(1.0, 1.0),
        "wind": LoadFactor(1.0, 1.0),
    }
    assert dict(sls["SLS 3: dead + wind + imposed"].factors) == {
        "dead": LoadFactor(1.0, 1.0),
        "imposed": LoadFactor(0.8, 0.8),
        "wind": LoadFactor(0.8, 0.8),
    }
    assert len(sls) == 3
    assert all(c.clause == "BS 8110-2:1985 cl. 3.3.3" for c in sls.values())


def test_factors_are_single_gamma_f_without_psi() -> None:
    for combination in CODE.uls_combinations() + CODE.sls_combinations():
        for factor in combination.factors.values():
            assert factor.psi is None
            assert factor.gamma_label == "γf"
            assert factor.gamma == factor.adverse
    imposed = CODE.uls_combinations()[0].factors["imposed"]
    assert imposed.describe() == "γf = 1.6"


@pytest.mark.parametrize(
    ("purpose", "expected"),
    [
        (GammaMPurpose.CONCRETE_FLEXURE_AXIAL, 1.5),
        (GammaMPurpose.CONCRETE_SHEAR, 1.25),
        (GammaMPurpose.CONCRETE_BOND, 1.4),
    ],
)
def test_gamma_m_persistent_concrete_matches_table_2_2(
    purpose: GammaMPurpose, expected: float
) -> None:
    assert CODE.gamma_m(purpose) == expected


@pytest.mark.parametrize(
    ("purpose", "expected"),
    [
        (GammaMPurpose.CONCRETE_FLEXURE_AXIAL, 1.3),
        (GammaMPurpose.CONCRETE_SHEAR, 1.3),
        (GammaMPurpose.CONCRETE_BOND, 1.3),
        (GammaMPurpose.STEEL, 1.0),
    ],
)
def test_gamma_m_accidental_matches_cl_2_4_4_2(purpose: GammaMPurpose, expected: float) -> None:
    assert CODE.gamma_m(purpose, "accidental") == expected


def test_concrete_unit_weight_default() -> None:
    # Founder default 24 kN/m³ for BS 8110 projects (VERIFY: BS 648).
    assert BS8110().concrete_unit_weight_kN_per_m3 == 24.0
