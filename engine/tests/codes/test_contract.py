"""Contract every DesignCode implementation must meet (spec 02 step 2).

Add each real code to CODES_UNDER_TEST: BS 8110 in unit 1.3, EC2 in unit 1.4.
These are structural sanity rules, not code values.
"""

import math
from collections.abc import Callable

import pytest

from engine.codes import DesignCode, LoadCombination

from .fake_code import FakeCode

CODES_UNDER_TEST: list[Callable[[], DesignCode]] = [FakeCode]


@pytest.fixture(params=CODES_UNDER_TEST, ids=lambda factory: factory().name)
def code(request: pytest.FixtureRequest) -> DesignCode:
    factory: Callable[[], DesignCode] = request.param
    return factory()


def _all(code: DesignCode) -> tuple[LoadCombination, ...]:
    return code.uls_combinations() + code.sls_combinations()


def test_has_a_name(code: DesignCode) -> None:
    assert code.name.strip()


@pytest.mark.parametrize("attr", ["gamma_m_concrete", "gamma_m_steel"])
def test_material_factors_are_finite_and_at_least_one(code: DesignCode, attr: str) -> None:
    value = getattr(code, attr)
    assert isinstance(value, float)
    assert math.isfinite(value)
    assert value >= 1.0


def test_has_uls_and_sls_combinations(code: DesignCode) -> None:
    assert code.uls_combinations()
    assert code.sls_combinations()


def test_combinations_are_labelled_with_their_limit_state(code: DesignCode) -> None:
    assert all(c.limit_state == "ULS" for c in code.uls_combinations())
    assert all(c.limit_state == "SLS" for c in code.sls_combinations())


def test_combination_names_are_unique(code: DesignCode) -> None:
    names = [c.name for c in _all(code)]
    assert len(names) == len(set(names))


def test_every_combination_includes_dead_load(code: DesignCode) -> None:
    assert all("dead" in c.factors for c in _all(code))


def test_every_combination_cites_a_clause(code: DesignCode) -> None:
    assert all(c.clause.strip() for c in _all(code))


def test_combinations_are_deterministic(code: DesignCode) -> None:
    assert code.uls_combinations() == code.uls_combinations()
    assert code.sls_combinations() == code.sls_combinations()


def test_combinations_cannot_be_mutated(code: DesignCode) -> None:
    combination = code.uls_combinations()[0]
    with pytest.raises(TypeError):
        combination.factors["wind"] = combination.factors["dead"]  # type: ignore[index]
