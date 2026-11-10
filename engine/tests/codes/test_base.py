import dataclasses
import math

import pytest

from engine.codes import DesignCode, DesignCodeError, LoadCombination, LoadFactor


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
