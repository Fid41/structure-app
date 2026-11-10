"""Contract every DesignCode implementation must meet (spec 02 step 2).

Add each real code to CODES_UNDER_TEST: BS 8110 in unit 1.3, EC2 in unit 1.4.
These are structural sanity rules, not code values.
"""

import math
from collections.abc import Callable
from functools import partial
from typing import get_args

import pytest

from engine.codes import DesignCode, DesignSituation, GammaMPurpose, LoadCombination
from engine.codes.bs8110 import BS8110, BS8110Edition

from .fake_code import FakeCode

CODES_UNDER_TEST: list[Callable[[], DesignCode]] = [
    FakeCode,
    partial(BS8110, BS8110Edition.AMD3_2007),
    partial(BS8110, BS8110Edition.ORIGINAL_1997),
]
SITUATIONS: tuple[DesignSituation, ...] = get_args(DesignSituation)


def _code_id(factory: Callable[[], DesignCode]) -> str:
    code = factory()
    return f"{code.name}-{code.edition}"


@pytest.fixture(params=CODES_UNDER_TEST, ids=_code_id)
def code(request: pytest.FixtureRequest) -> DesignCode:
    factory: Callable[[], DesignCode] = request.param
    return factory()


def _all(code: DesignCode) -> tuple[LoadCombination, ...]:
    return code.uls_combinations() + code.sls_combinations()


def test_has_a_name(code: DesignCode) -> None:
    assert code.name.strip()


def test_has_an_edition(code: DesignCode) -> None:
    assert code.edition.strip()


@pytest.mark.parametrize("situation", SITUATIONS)
@pytest.mark.parametrize("purpose", list(GammaMPurpose))
def test_gamma_m_answers_every_purpose_and_situation(
    code: DesignCode, purpose: GammaMPurpose, situation: DesignSituation
) -> None:
    value = code.gamma_m(purpose, situation)
    assert isinstance(value, float)
    assert math.isfinite(value)
    assert value >= 1.0


def test_gamma_m_defaults_to_persistent(code: DesignCode) -> None:
    for purpose in GammaMPurpose:
        assert code.gamma_m(purpose) == code.gamma_m(purpose, "persistent")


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
