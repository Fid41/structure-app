"""PLACEHOLDER two-way slab tables for tests: NOT BS 8110 values.

Synthetic round numbers shaped like Tables 3.13-3.15 (a value where the table has one,
None where it has none), so the orchestration, interpolation and lookups can be tested
before the founder enters the real tables. Never import this outside tests.
"""

from engine.codes.shared.two_way_coefficients import (
    PANEL_CASES,
    RestrainedCase,
    TwoWayTables,
)

_COUNTS = ((0, 0), (1, 0), (0, 1), (1, 1), (2, 0), (0, 2), (2, 1), (1, 2), (2, 2))


def _case(short_discontinuous: int, long_discontinuous: int) -> RestrainedCase:
    long_continuous = long_discontinuous < 2
    short_continuous = short_discontinuous < 2
    return RestrainedCase(
        bsx_negative=(0.05, 0.075, 0.10) if long_continuous else None,
        bsx_positive=(0.04, 0.06, 0.08),
        bsy_negative=0.04 if short_continuous else None,
        bsy_positive=0.03,
        bvx_continuous=(0.30, 0.50) if long_continuous else None,
        bvx_discontinuous=(0.20, 0.40) if long_discontinuous else None,
        bvy_continuous=0.35 if short_continuous else None,
        bvy_discontinuous=0.25 if short_discontinuous else None,
    )


PLACEHOLDER_TABLES = TwoWayTables(
    source="PLACEHOLDER for tests: not code values",
    moment_ratios=(1.0, 1.5, 2.0),
    shear_ratios=(1.0, 2.0),
    cases={name: _case(*counts) for name, counts in zip(PANEL_CASES, _COUNTS, strict=True)},
    simple_ratios=(1.0, 2.0),
    alpha_sx=(0.06, 0.12),
    alpha_sy=(0.05, 0.03),
)
