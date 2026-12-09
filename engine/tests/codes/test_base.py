import dataclasses
import math

import pytest

from engine.codes import AnalysisClauses, DesignCode, DesignCodeError, LoadCombination, LoadFactor


def test_load_factor_accepts_equal_adverse_and_beneficial() -> None:
    assert LoadFactor(1.0, 1.0) == LoadFactor(adverse=1.0, beneficial=1.0)


@pytest.mark.parametrize(
    ("adverse", "beneficial"),
    [(-1.0, 0.0), (1.0, -0.1), (math.nan, 0.0), (math.inf, 0.0), (1.0, math.nan)],
)
def test_load_factor_rejects_negative_or_non_finite(adverse: float, beneficial: float) -> None:
    with pytest.raises(DesignCodeError):
        LoadFactor(adverse, beneficial)


def test_load_factor_rejects_beneficial_above_adverse() -> None:
    with pytest.raises(DesignCodeError, match="exceeds"):
        LoadFactor(adverse=1.0, beneficial=1.5)


def _combination(**overrides: object) -> LoadCombination:
    kwargs: dict[str, object] = {
        "name": "C1",
        "limit_state": "ULS",
        "clause": "cl. 1",
        "factors": {"dead": LoadFactor(1.0, 1.0)},
    }
    kwargs.update(overrides)
    return LoadCombination(**kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "overrides",
    [{"name": " "}, {"clause": ""}, {"factors": {}}],
    ids=["empty-name", "empty-clause", "no-factors"],
)
def test_load_combination_rejects_missing_fields(overrides: dict[str, object]) -> None:
    with pytest.raises(DesignCodeError):
        _combination(**overrides)


def test_load_combination_copies_factors() -> None:
    factors = {"dead": LoadFactor(1.0, 1.0)}
    combination = _combination(factors=factors)
    factors["imposed"] = LoadFactor(1.0, 0.0)
    assert "imposed" not in combination.factors


def test_load_combination_is_frozen() -> None:
    combination = _combination()
    with pytest.raises(dataclasses.FrozenInstanceError):
        combination.name = "C2"  # type: ignore[misc]


def test_design_code_is_abstract() -> None:
    with pytest.raises(TypeError):
        DesignCode()  # type: ignore[abstract]


# --- Factor parts and describe() (unit 1.4 follow-up) -------------------------------


def test_from_parts_multiplies_gamma_and_psi() -> None:
    factor = LoadFactor.from_parts(
        gamma=1.5, gamma_label="γQ", psi=0.5, psi_label="ψ0", beneficial=0
    )
    assert (factor.adverse, factor.beneficial) == (0.75, 0.0)
    assert (factor.gamma, factor.psi) == (1.5, 0.5)


@pytest.mark.parametrize(
    ("factor", "text"),
    [
        (
            LoadFactor.from_parts(
                gamma=1.5, gamma_label="γQ", psi=0.5, psi_label="ψ0", beneficial=0.0
            ),
            "γQ·ψ0 = 1.5 × 0.5 = 0.75",
        ),
        (
            LoadFactor.from_parts(
                gamma=1.35, gamma_label="γG,sup", psi=0.925, psi_label="ξ", beneficial=1.0
            ),
            "γG,sup·ξ = 1.35 × 0.925 = 1.249",
        ),
        (LoadFactor(1.4, 1.0, gamma=1.4, gamma_label="γf"), "γf = 1.4"),
        (LoadFactor.from_parts(psi=0.3, psi_label="ψ2", beneficial=0.0), "ψ2 = 0.3"),
        (LoadFactor.from_parts(psi=0.0, psi_label="ψ2", beneficial=0.0), "ψ2 = 0"),
        (LoadFactor(1.0, 1.0), "1"),
    ],
    ids=["gamma-psi", "gamma-xi", "gamma-only", "psi-only", "psi-zero", "no-parts"],
)
def test_describe(factor: LoadFactor, text: str) -> None:
    assert factor.describe() == text


@pytest.mark.parametrize(
    "kwargs",
    [
        {"gamma": 1.5},
        {"gamma_label": "γQ"},
        {"psi": 0.5},
        {"psi_label": "ψ0"},
        {"gamma": 1.5, "gamma_label": " "},
    ],
    ids=["gamma-no-label", "label-no-gamma", "psi-no-label", "label-no-psi", "blank-label"],
)
def test_part_and_label_must_come_together(kwargs: dict[str, object]) -> None:
    with pytest.raises(DesignCodeError, match="given together"):
        LoadFactor(1.5, 0.0, **kwargs)  # type: ignore[arg-type]


def test_adverse_must_equal_parts_product() -> None:
    with pytest.raises(DesignCodeError, match="does not equal"):
        LoadFactor(0.8, 0.0, gamma=1.5, gamma_label="γQ", psi=0.5, psi_label="ψ0")


def test_equality_ignores_parts() -> None:
    with_parts = LoadFactor(1.4, 1.0, gamma=1.4, gamma_label="γf")
    assert with_parts == LoadFactor(1.4, 1.0)


@pytest.mark.parametrize(
    ("elastic", "redistribution", "columns"),
    [("", "cl. 2", "cl. 3"), ("cl. 1", "  ", "cl. 3"), ("cl. 1", "cl. 2", "")],
)
def test_analysis_clauses_reject_empty_text(
    elastic: str, redistribution: str, columns: str
) -> None:
    with pytest.raises(DesignCodeError):
        AnalysisClauses(
            elastic_analysis=elastic,
            redistribution=redistribution,
            column_loads=columns,
            column_moments="cl. 4",
            column_end_restraint="cl. 5",
        )
