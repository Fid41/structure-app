"""BS 8110 pattern-loading arrangements (spec 03 step 2, unit 2.2).

BS 8110-1:1997 cl. 3.2.1.2.2 (VERIFY wording, see factors.py): all spans at
1.4Gk + 1.6Qk, and alternate spans at 1.4Gk + 1.6Qk with the other spans at 1.0Gk.
No adjacent-spans arrangement.
"""

import pytest

from engine.codes import CodeSettings, LoadArrangement
from engine.codes.bs8110 import BS8110, BS8110Edition

MAX = (1.4, 1.6)  # (dead, imposed) on a loaded span
MIN = (1.0, 0.0)  # on an unloaded span


def factors(a: LoadArrangement) -> list[tuple[float, float]]:
    return list(zip(a.dead_factors, a.imposed_factors, strict=True))


def by_name(span_count: int) -> dict[str, list[tuple[float, float]]]:
    return {a.name: factors(a) for a in BS8110().beam_load_arrangements(span_count)}


def test_single_span_is_all_loaded() -> None:
    assert by_name(1) == {"all spans loaded": [MAX]}


def test_two_spans() -> None:
    assert by_name(2) == {
        "all spans loaded": [MAX, MAX],
        "alternate span 1 loaded": [MAX, MIN],
        "alternate span 2 loaded": [MIN, MAX],
    }


def test_three_spans() -> None:
    assert by_name(3) == {
        "all spans loaded": [MAX, MAX, MAX],
        "alternate spans 1, 3 loaded": [MAX, MIN, MAX],
        "alternate span 2 loaded": [MIN, MAX, MIN],
    }


def test_four_spans_have_no_adjacent_arrangement() -> None:
    assert by_name(4) == {
        "all spans loaded": [MAX] * 4,
        "alternate spans 1, 3 loaded": [MAX, MIN, MAX, MIN],
        "alternate spans 2, 4 loaded": [MIN, MAX, MIN, MAX],
    }


@pytest.mark.parametrize("edition", list(BS8110Edition))
def test_clause_cites_cl_3_2_1_2_2_with_the_edition(edition: BS8110Edition) -> None:
    code = BS8110(CodeSettings(edition=edition))
    for a in code.beam_load_arrangements(3):
        assert a.clause == code.clause("cl. 3.2.1.2.2")
