"""Combined and strap footing schedules (spec 25 step 2d-2) against the independent script
`bbs_hand_calc` (no engine imports), by bar size within 2 %. The script reads only the stored
design (sizes, bar choices, bands, the strap beam's bars) and the fixture geometry: 300 × 300
columns, C1 (0, 0) - C2 (0, 4500) combined, C4 (6000, 0) - C5 (6000, 4500) strapped."""

from collections import defaultdict
from typing import Any

import pytest

from design.test_two_column_footings import kind_of, two_column
from detailing.test_column_runs import designed
from engine.codes import get_code
from engine.detailing.footing_runs import footing_runs
from engine.detailing.shapes import scheduled
from verification import bbs_hand_calc as h

TOLERANCE = 0.02
SPACING = {"combined": 4500.0, "strap": 4500.0}


def by_size(rows: list[tuple[int, float]]) -> dict[int, float]:
    out: dict[int, float] = defaultdict(float)
    for size, kg in rows:
        out[size] += kg
    return dict(out)


@pytest.mark.parametrize("kind", ["combined", "strap"])
def test_two_column_footings_by_size_within_2_percent(kind: str) -> None:
    p = designed(two_column(kind))
    f = kind_of(p, kind)
    code = get_code(p.settings.code, p.settings.code_settings())
    runs = next(r for r in footing_runs(p, code) if r.foundation_id == f.id)
    engine = [
        (
            int(r.shape.bar_mm),
            r.count * 0.00617 * r.shape.bar_mm**2 * scheduled(r.shape).length_mm / 1000,
        )
        for r in runs.runs
    ]
    d: Any = next(r.data["design"] for r in p.results if r.element_id == f.id)
    if kind == "combined":
        places = {m["place"]: m for m in d["mats"]}
        hand = h.combined(f.id, d["length_mm"], d["width_mm"], d["thickness_mm"],
                          -d["start_mm"], SPACING[kind], 300.0, places)  # fmt: skip
    else:
        hand = h.strap(f.id, d["pads"], d["beam_mm"], SPACING[kind], 300.0, d["mats"],
                       d["strap_bars"])  # fmt: skip
    mine, theirs = by_size(engine), by_size([(b.size, b.kg) for b in hand])
    assert set(mine) == set(theirs)
    for size in mine:
        assert mine[size] == pytest.approx(theirs[size], rel=TOLERANCE), size
    assert sum(r.count for r in runs.runs) == sum(b.count for b in hand)
