"""Project load combinations (spec 14 step 1): every row is the design code's own
combination, with each selected project load type taking its code action's factor;
unticked variable load types drop their combinations; dead-only rows when no variable load
type is selected (founder: BS 1.4Gk, EC2 6.10 1.35Gk, 6.10a/b the governing 1.35Gk from
6.10a over ξ·1.35Gk from 6.10b; SLS 1.0Gk)."""

from collections.abc import Callable
from functools import partial

import pytest

from engine.codes.base import CodeSettings, DesignCode, LoadCombination
from engine.codes.bs8110 import BS8110, BS8110Edition
from engine.codes.ec2 import EC2, CombinationRule, EC2NationalAnnex
from engine.loads.combinations import CombinationRow, project_combinations
from engine.model.loads import CODE_ACTION, PROJECT_LOAD_TYPES, ProjectLoadType

SETUPS: list[Callable[[], DesignCode]] = [
    partial(BS8110, CodeSettings(edition=BS8110Edition.AMD3_2007)),
    partial(BS8110, CodeSettings(edition=BS8110Edition.ORIGINAL_1997)),
    *(
        partial(EC2, CodeSettings(edition=na, combination_rule=rule))
        for na in EC2NationalAnnex
        for rule in CombinationRule
    ),
]


def _id(factory: Callable[[], DesignCode]) -> str:
    code = factory()
    return "-".join(
        str(p) for p in (code.name, code.edition, getattr(code, "combination_rule", ""))
    )


@pytest.fixture(params=SETUPS, ids=_id)
def code(request: pytest.FixtureRequest) -> DesignCode:
    factory: Callable[[], DesignCode] = request.param
    return factory()


def code_combos(code: DesignCode) -> tuple[LoadCombination, ...]:
    return (*code.uls_combinations(), *code.sls_combinations())


def assert_row_is(
    row: CombinationRow, combo: LoadCombination, chosen: list[ProjectLoadType]
) -> None:
    assert (row.name, row.limit_state, row.clause) == (combo.name, combo.limit_state, combo.clause)
    expected = [
        (t, combo.factors[CODE_ACTION[t]]) for t in chosen if CODE_ACTION[t] in combo.factors
    ]
    assert list(row.factors) == expected
    for _, factor in row.factors:  # the same object: parts and working text are the code's
        assert factor.describe() == combo.factors[CODE_ACTION[_]].describe()


def test_every_type_selected_gives_every_code_combination_with_its_factors(
    code: DesignCode,
) -> None:
    chosen = list(PROJECT_LOAD_TYPES)
    rows = project_combinations(code, chosen)
    combos = code_combos(code)
    assert len(rows) == len(combos)
    for row, combo in zip(rows, combos, strict=True):
        assert_row_is(row, combo, chosen)
    # superimposed dead takes the dead factor, roof imposed the imposed one
    for row in rows:
        factors = dict(row.factors)
        assert factors["superimposed_dead"] == factors["dead"]
        if "imposed" in factors:
            assert factors["roof_imposed"] == factors["imposed"]


def test_unticked_wind_drops_every_combination_with_wind(code: DesignCode) -> None:
    chosen: list[ProjectLoadType] = ["dead", "imposed"]
    rows = project_combinations(code, chosen)
    kept = [c for c in code_combos(code) if "wind" not in c.factors]
    assert len(rows) == len(kept)
    for row, combo in zip(rows, kept, strict=True):
        assert_row_is(row, combo, chosen)
    assert all(t != "wind" for row in rows for t, _ in row.factors)


def test_unticked_imposed_keeps_only_dead_and_wind(code: DesignCode) -> None:
    chosen: list[ProjectLoadType] = ["dead", "wind"]
    rows = project_combinations(code, chosen)
    kept = [c for c in code_combos(code) if "imposed" not in c.factors]
    assert [r.name for r in rows] == [c.name for c in kept]
    assert all({t for t, _ in r.factors} == {"dead", "wind"} for r in rows)


def test_roof_imposed_alone_keeps_the_imposed_combinations(code: DesignCode) -> None:
    rows = project_combinations(code, ["dead", "roof_imposed"])
    kept = [c for c in code_combos(code) if "wind" not in c.factors]
    assert [r.name for r in rows] == [c.name for c in kept]
    for row, combo in zip(rows, kept, strict=True):
        assert dict(row.factors)["roof_imposed"] == combo.factors["imposed"]


def test_selection_order_does_not_matter_rows_follow_the_type_order(code: DesignCode) -> None:
    a = project_combinations(code, ["wind", "imposed", "superimposed_dead", "dead"])
    b = project_combinations(code, ["dead", "superimposed_dead", "imposed", "wind"])
    assert a == b
    assert [t for t, _ in a[0].factors] == ["dead", "superimposed_dead", "imposed"][
        : len(a[0].factors)
    ]


def dead_only(code: DesignCode) -> tuple[CombinationRow, ...]:
    return project_combinations(code, ["dead", "superimposed_dead"])


def test_dead_only_bs8110_is_1_4_gk_and_1_0_gk() -> None:
    for edition in BS8110Edition:
        code = BS8110(CodeSettings(edition=edition))
        uls, sls = dead_only(code)
        assert (uls.name, uls.limit_state) == ("ULS: dead only", "ULS")
        assert dict(uls.factors)["dead"].adverse == pytest.approx(1.4)
        assert dict(uls.factors)["superimposed_dead"].adverse == pytest.approx(1.4)
        assert uls.clause == code.uls_combinations()[0].clause  # Table 2.1, dead + imposed
        assert (sls.name, dict(sls.factors)["dead"].adverse) == ("SLS: dead only", 1.0)


@pytest.mark.parametrize("na", list(EC2NationalAnnex))
def test_dead_only_ec2_6_10_is_1_35_gk(na: EC2NationalAnnex) -> None:
    code = EC2(CodeSettings(edition=na, combination_rule=CombinationRule("6.10")))
    uls, sls = dead_only(code)
    assert dict(uls.factors)["dead"].adverse == pytest.approx(1.35)
    assert dict(sls.factors)["dead"].adverse == pytest.approx(1.0)
    assert len(dead_only(code)) == 2


@pytest.mark.parametrize("na", list(EC2NationalAnnex))
def test_dead_only_ec2_6_10ab_takes_the_governing_1_35_gk_from_6_10a(na: EC2NationalAnnex) -> None:
    code = EC2(CodeSettings(edition=na, combination_rule=CombinationRule("6.10a/b")))
    uls, sls = dead_only(code)
    by_name = {c.name: c for c in code.uls_combinations()}
    six_b = by_name["ULS 6.10b: dead + imposed"]
    # 6.10b: ξ·γG,sup = 0.925 × 1.35 = 1.249 (UK NA) or 0.85 × 1.35 = 1.148 (CEN) < 1.35
    assert six_b.factors["dead"].adverse < 1.35
    assert dict(uls.factors)["dead"].adverse == pytest.approx(1.35)
    assert uls.clause == by_name["ULS 6.10a: dead + imposed"].clause
    assert dict(sls.factors)["dead"].adverse == pytest.approx(1.0)


def test_dead_only_appears_only_when_no_variable_type_is_selected(code: DesignCode) -> None:
    choices: list[list[ProjectLoadType]] = [
        ["dead", "imposed"],
        ["dead", "wind"],
        ["dead", "roof_imposed"],
    ]
    for chosen in choices:
        names = [r.name for r in project_combinations(code, chosen)]
        assert "ULS: dead only" not in names
