"""BS 8110-1 edition setting (founder decision, 2026-11-10).

Sources:
- BS 8110-1:1997 + Amd 3 (2007) Table 2.2: γm reinforcement = 1.15
- BS 8110-1:1997 (original) Table 2.2: γm reinforcement = 1.05
"""

import pytest

from engine.codes import (
    CodeSettings,
    GammaMPurpose,
    UnknownEditionError,
    UnsupportedSettingError,
    get_code,
)
from engine.codes.bs8110 import BS8110, DEFAULT_EDITION, BS8110Edition

CONCRETE_PURPOSES = [p for p in GammaMPurpose if p is not GammaMPurpose.STEEL]


def _bs8110(edition: str) -> BS8110:
    return BS8110(CodeSettings(edition=edition))


def test_default_edition_is_amd3_2007() -> None:
    assert DEFAULT_EDITION is BS8110Edition.AMD3_2007
    assert BS8110().edition == "1997 + Amd 3 (2007)"


@pytest.mark.parametrize(
    ("edition", "expected"),
    [(BS8110Edition.AMD3_2007, 1.15), (BS8110Edition.ORIGINAL_1997, 1.05)],
)
def test_steel_gamma_m_depends_on_edition(edition: BS8110Edition, expected: float) -> None:
    assert _bs8110(edition).gamma_m(GammaMPurpose.STEEL) == expected


@pytest.mark.parametrize("purpose", CONCRETE_PURPOSES)
def test_concrete_gamma_m_does_not_depend_on_edition(purpose: GammaMPurpose) -> None:
    values = {_bs8110(e).gamma_m(purpose) for e in BS8110Edition}
    assert len(values) == 1


@pytest.mark.parametrize(
    ("edition", "label"),
    [
        (BS8110Edition.AMD3_2007, "BS 8110-1:1997 + Amd 3 (2007)"),
        (BS8110Edition.ORIGINAL_1997, "BS 8110-1:1997"),
    ],
)
def test_edition_appears_in_part_1_clause_text(edition: BS8110Edition, label: str) -> None:
    code = _bs8110(edition)
    assert code.clause("Table 2.2") == f"{label} Table 2.2"
    assert all(c.clause == f"{label} Table 2.1" for c in code.uls_combinations())


def test_sls_clauses_cite_part_2_for_every_edition() -> None:
    for edition in BS8110Edition:
        assert all(
            c.clause == "BS 8110-2:1985 cl. 3.3.3" for c in _bs8110(edition).sls_combinations()
        )


def test_edition_accepts_its_text_value() -> None:
    assert _bs8110("1997 original").gamma_m(GammaMPurpose.STEEL) == 1.05


def test_get_code_uses_edition_setting() -> None:
    assert get_code("BS8110").gamma_m(GammaMPurpose.STEEL) == 1.15
    assert (
        get_code("BS8110", CodeSettings(edition="1997 original")).gamma_m(GammaMPurpose.STEEL)
        == 1.05
    )


def test_unknown_edition_raises() -> None:
    with pytest.raises(UnknownEditionError, match="valid: '1997 \\+ Amd 3 \\(2007\\)'"):
        _bs8110("1985")


def test_combination_rule_is_rejected() -> None:
    with pytest.raises(UnsupportedSettingError, match="combination_rule must be None"):
        BS8110(CodeSettings(combination_rule="6.10"))
