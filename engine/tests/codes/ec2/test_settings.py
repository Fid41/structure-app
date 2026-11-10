"""EC2 settings: National Annex (CodeSettings.edition) and combination rule (unit 1.4)."""

import re

import pytest

from engine.codes import (
    CodeSettings,
    UnknownCombinationRuleError,
    UnknownEditionError,
    get_code,
)
from engine.codes.ec2 import (
    DEFAULT_COMBINATION_RULE,
    DEFAULT_NATIONAL_ANNEX,
    EC2,
    CombinationRule,
    EC2NationalAnnex,
)


def test_defaults_are_uk_na_and_6_10() -> None:
    assert DEFAULT_NATIONAL_ANNEX is EC2NationalAnnex.UK_NA
    assert DEFAULT_COMBINATION_RULE is CombinationRule.EXPR_6_10
    code = EC2()
    assert (code.name, code.edition, code.combination_rule) == ("EC2", "UK NA", "6.10")


@pytest.mark.parametrize(
    ("na", "en1990", "en1992"),
    [
        ("UK NA", "BS EN 1990:2002 + UK NA", "BS EN 1992-1-1:2004 + UK NA"),
        (
            "Recommended (CEN)",
            "EN 1990:2002 (recommended values)",
            "EN 1992-1-1:2004 (recommended values)",
        ),
    ],
)
@pytest.mark.parametrize("rule", ["6.10", "6.10a/b"])
def test_national_annex_appears_in_every_clause(
    na: str, en1990: str, en1992: str, rule: str
) -> None:
    code = EC2(CodeSettings(edition=na, combination_rule=rule))
    combinations = code.uls_combinations() + code.sls_combinations()
    assert all(c.clause.startswith(f"{en1990} Expr. (") for c in combinations)
    assert code.clause_en1992("cl. 3.1.6(1)P") == f"{en1992} cl. 3.1.6(1)P"


def test_clause_names_the_expression() -> None:
    clauses = [c.clause for c in EC2(CodeSettings(combination_rule="6.10a/b")).uls_combinations()]
    assert clauses[0] == "BS EN 1990:2002 + UK NA Expr. (6.10a), Table A1.2(B)"
    assert clauses[-1] == "BS EN 1990:2002 + UK NA Expr. (6.10b), Table A1.2(B)"


@pytest.mark.parametrize(("rule", "count"), [("6.10", 4), ("6.10a/b", 7)])
def test_number_of_uls_combinations(rule: str, count: int) -> None:
    assert len(EC2(CodeSettings(combination_rule=rule)).uls_combinations()) == count


def test_unknown_national_annex_raises() -> None:
    with pytest.raises(UnknownEditionError, match="valid: 'UK NA', 'Recommended \\(CEN\\)'"):
        EC2(CodeSettings(edition="Nigerian NA"))


def test_unknown_combination_rule_raises() -> None:
    with pytest.raises(UnknownCombinationRuleError, match=re.escape("valid: '6.10', '6.10a/b'")):
        EC2(CodeSettings(combination_rule="6.11"))


def test_get_code_applies_settings() -> None:
    code = get_code("EC2", CodeSettings(edition="Recommended (CEN)", combination_rule="6.10a/b"))
    assert isinstance(code, EC2)
    assert code.alpha_cc == 1.0
    assert len(code.uls_combinations()) == 7
