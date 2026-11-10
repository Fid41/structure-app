"""Contract every DesignCode implementation must meet (spec 02 step 2).

Every real code (and each of its settings) is listed in CODES_UNDER_TEST.
These are structural sanity rules, not code values.
"""

import math
from collections.abc import Callable
from functools import partial
from typing import get_args

import pytest

from engine.calc_trace import format_number
from engine.codes import (
    CodeSettings,
    DesignCode,
    DesignSituation,
    GammaMPurpose,
    LoadCombination,
)
from engine.codes.bs8110 import BS8110, BS8110Edition
from engine.codes.ec2 import EC2, CombinationRule, EC2NationalAnnex

from .fake_code import FakeCode

CODES_UNDER_TEST: list[Callable[[], DesignCode]] = [
    FakeCode,
    partial(BS8110, CodeSettings(edition=BS8110Edition.AMD3_2007)),
    partial(BS8110, CodeSettings(edition=BS8110Edition.ORIGINAL_1997)),
    *(
        partial(EC2, CodeSettings(edition=na, combination_rule=rule))
        for na in EC2NationalAnnex
        for rule in CombinationRule
    ),
]
SITUATIONS: tuple[DesignSituation, ...] = get_args(DesignSituation)


def _code_id(factory: Callable[[], DesignCode]) -> str:
    code = factory()
    rule = getattr(code, "combination_rule", None)
    return "-".join(str(part) for part in (code.name, code.edition, rule) if part)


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


def test_every_factor_describes_its_value(code: DesignCode) -> None:
    for combination in _all(code):
        for factor in combination.factors.values():
            text = factor.describe()
            assert text.endswith(format_number(factor.adverse)), text


def test_combinations_are_deterministic(code: DesignCode) -> None:
    assert code.uls_combinations() == code.uls_combinations()
    assert code.sls_combinations() == code.sls_combinations()


def test_combinations_cannot_be_mutated(code: DesignCode) -> None:
    combination = code.uls_combinations()[0]
    with pytest.raises(TypeError):
        combination.factors["wind"] = combination.factors["dead"]  # type: ignore[index]
