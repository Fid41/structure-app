"""Verification: EC2 / EN 1990 factors equal the code tables for each National Annex.

Sources (all VERIFY until the founder confirms against the documents):
- EN 1990:2002 Expr. (6.10), (6.10a), (6.10b), (6.14b), (6.15b), (6.16b)
- EN 1990:2002 Table A1.1 (ψ, Category A/B and wind) and Table A1.2(B) (γG, γQ, ξ)
- UK NA to BS EN 1990 Tables NA.A1.1 and NA.A1.2(B)
- EN 1992-1-1:2004 Table 2.1N (γc, γs) and cl. 3.1.6(1)P (αcc), plus UK NA
Expected values are the founder's figures (unit 1.4 decision). Products such as
1.5 × 0.7 are compared with pytest.approx (float rounding only).
"""

import pytest

from engine.codes import CodeSettings, GammaMPurpose, LoadCombination, LoadType
from engine.codes.ec2 import EC2

UK, CEN = "UK NA", "Recommended (CEN)"

Expected = dict[LoadType, tuple[float, float]]


def _ec2(na: str, rule: str = "6.10") -> EC2:
    return EC2(CodeSettings(edition=na, combination_rule=rule))


def _factors(combinations: tuple[LoadCombination, ...]) -> dict[str, Expected]:
    return {
        c.name: {load: (lf.adverse, lf.beneficial) for load, lf in c.factors.items()}
        for c in combinations
    }


def _assert_factors(actual: dict[str, Expected], expected: dict[str, Expected]) -> None:
    assert actual.keys() == expected.keys()
    for name, loads in expected.items():
        assert actual[name].keys() == loads.keys(), name
        for load, pair in loads.items():
            assert actual[name][load] == pytest.approx(pair), (name, load)


# ψ0 wind: UK 0.5, CEN 0.6. ψ0 imposed: 0.7 (Category A/B, both).
@pytest.mark.parametrize(("na", "acc_wind"), [(UK, 1.5 * 0.5), (CEN, 1.5 * 0.6)])
def test_uls_6_10(na: str, acc_wind: float) -> None:
    dead = (1.35, 1.0)
    _assert_factors(
        _factors(_ec2(na).uls_combinations()),
        {
            "ULS 6.10: dead + imposed": {"dead": dead, "imposed": (1.5, 0.0)},
            "ULS 6.10: dead + wind": {"dead": dead, "wind": (1.5, 0.0)},
            "ULS 6.10: dead + imposed (leading) + wind": {
                "dead": dead,
                "imposed": (1.5, 0.0),
                "wind": (acc_wind, 0.0),
            },
            "ULS 6.10: dead + wind (leading) + imposed": {
                "dead": dead,
                "wind": (1.5, 0.0),
                "imposed": (1.5 * 0.7, 0.0),
            },
        },
    )


# ξ: UK 0.925, CEN 0.85.
@pytest.mark.parametrize(("na", "xi", "acc_wind"), [(UK, 0.925, 1.5 * 0.5), (CEN, 0.85, 1.5 * 0.6)])
def test_uls_6_10a_b(na: str, xi: float, acc_wind: float) -> None:
    dead_a = (1.35, 1.0)
    dead_b = (xi * 1.35, 1.0)
    acc_imposed = 1.5 * 0.7
    _assert_factors(
        _factors(_ec2(na, "6.10a/b").uls_combinations()),
        {
            "ULS 6.10a: dead + imposed": {"dead": dead_a, "imposed": (acc_imposed, 0.0)},
            "ULS 6.10a: dead + wind": {"dead": dead_a, "wind": (acc_wind, 0.0)},
            "ULS 6.10a: dead + imposed + wind": {
                "dead": dead_a,
                "imposed": (acc_imposed, 0.0),
                "wind": (acc_wind, 0.0),
            },
            "ULS 6.10b: dead + imposed": {"dead": dead_b, "imposed": (1.5, 0.0)},
            "ULS 6.10b: dead + wind": {"dead": dead_b, "wind": (1.5, 0.0)},
            "ULS 6.10b: dead + imposed (leading) + wind": {
                "dead": dead_b,
                "imposed": (1.5, 0.0),
                "wind": (acc_wind, 0.0),
            },
            "ULS 6.10b: dead + wind (leading) + imposed": {
                "dead": dead_b,
                "wind": (1.5, 0.0),
                "imposed": (acc_imposed, 0.0),
            },
        },
    )


def test_uk_6_10b_dead_factor_is_1_25() -> None:
    # Hand check: ξ γG,sup = 0.925 × 1.35 = 1.24875 ≈ 1.25 (UK NA).
    combo = _ec2(UK, "6.10a/b").uls_combinations()[3]
    assert combo.factors["dead"].adverse == pytest.approx(1.24875)


# ψ imposed (A/B) 0.7 / 0.5 / 0.3; ψ wind UK 0.5 / 0.2 / 0, CEN 0.6 / 0.2 / 0.
@pytest.mark.parametrize(("na", "psi0_wind"), [(UK, 0.5), (CEN, 0.6)])
def test_sls_combinations(na: str, psi0_wind: float) -> None:
    dead = (1.0, 1.0)
    _assert_factors(
        _factors(_ec2(na).sls_combinations()),
        {
            "SLS characteristic: dead + imposed (leading) + wind": {
                "dead": dead,
                "imposed": (1.0, 0.0),
                "wind": (psi0_wind, 0.0),
            },
            "SLS characteristic: dead + wind (leading) + imposed": {
                "dead": dead,
                "wind": (1.0, 0.0),
                "imposed": (0.7, 0.0),
            },
            "SLS frequent: dead + imposed (leading) + wind": {
                "dead": dead,
                "imposed": (0.5, 0.0),
                "wind": (0.0, 0.0),
            },
            "SLS frequent: dead + wind (leading) + imposed": {
                "dead": dead,
                "wind": (0.2, 0.0),
                "imposed": (0.3, 0.0),
            },
            "SLS quasi-permanent: dead + imposed + wind": {
                "dead": dead,
                "imposed": (0.3, 0.0),
                "wind": (0.0, 0.0),
            },
        },
    )


def test_sls_does_not_depend_on_combination_rule() -> None:
    assert _ec2(UK, "6.10").sls_combinations() == _ec2(UK, "6.10a/b").sls_combinations()


CONCRETE = [p for p in GammaMPurpose if p is not GammaMPurpose.STEEL]


@pytest.mark.parametrize("na", [UK, CEN])
@pytest.mark.parametrize("purpose", CONCRETE)
def test_gamma_c_for_every_concrete_purpose(na: str, purpose: GammaMPurpose) -> None:
    code = _ec2(na)
    assert code.gamma_m(purpose) == 1.5
    assert code.gamma_m(purpose, "accidental") == 1.2


@pytest.mark.parametrize("na", [UK, CEN])
def test_gamma_s(na: str) -> None:
    code = _ec2(na)
    assert code.gamma_m(GammaMPurpose.STEEL) == 1.15
    assert code.gamma_m(GammaMPurpose.STEEL, "accidental") == 1.0


@pytest.mark.parametrize(("na", "expected"), [(UK, 0.85), (CEN, 1.0)])
def test_alpha_cc(na: str, expected: float) -> None:
    assert _ec2(na).alpha_cc == expected


# --- Stored factor parts and describe() (unit 1.4 follow-up) ------------------------


def _describe(code: EC2, name: str, load: LoadType) -> str:
    combos = {c.name: c for c in code.uls_combinations() + code.sls_combinations()}
    return combos[name].factors[load].describe()


@pytest.mark.parametrize(
    ("na", "text"),
    [(UK, "γQ·ψ0 = 1.5 × 0.5 = 0.75"), (CEN, "γQ·ψ0 = 1.5 × 0.6 = 0.9")],
)
def test_describe_accompanying_wind(na: str, text: str) -> None:
    assert _describe(_ec2(na), "ULS 6.10: dead + imposed (leading) + wind", "wind") == text


def test_describe_leading_and_permanent() -> None:
    code = _ec2(UK)
    assert _describe(code, "ULS 6.10: dead + imposed", "imposed") == "γQ = 1.5"
    assert _describe(code, "ULS 6.10: dead + imposed", "dead") == "γG,sup = 1.35"


# Display only: 1.35 × 0.85 = 1.1475 exactly (1.14749999... in binary). The formatter rounds
# the decimal value half away from zero, so it prints 1.148 as a hand calc does. The factor
# value itself is unchanged.
@pytest.mark.parametrize(
    ("na", "text"), [(UK, "1.35 × 0.925 = 1.249"), (CEN, "1.35 × 0.85 = 1.148")]
)
def test_describe_6_10b_dead(na: str, text: str) -> None:
    code = _ec2(na, "6.10a/b")
    assert _describe(code, "ULS 6.10b: dead + imposed", "dead") == f"γG,sup·ξ = {text}"


def test_describe_sls() -> None:
    code = _ec2(UK)
    frequent = "SLS frequent: dead + imposed (leading) + wind"
    assert _describe(code, frequent, "imposed") == "ψ1 = 0.5"
    assert _describe(code, frequent, "wind") == "ψ2 = 0"
    characteristic = "SLS characteristic: dead + imposed (leading) + wind"
    assert _describe(code, characteristic, "imposed") == "1"
    assert _describe(code, characteristic, "wind") == "ψ0 = 0.5"


@pytest.mark.parametrize("na", ["UK NA", "Recommended (CEN)"])
def test_concrete_unit_weight_default(na: str) -> None:
    # Founder default 25 kN/m³ for EC2 projects (VERIFY: EN 1991-1-1 Table A.1).
    assert _ec2(na).concrete_unit_weight_kN_per_m3 == 25.0
