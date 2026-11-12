"""Input validation for the continuous-beam model (spec 03 step 1, unit 2.1)."""

import math

import pytest

from engine.analysis import (
    AnalysisInputError,
    BeamModel,
    DistributedLoad,
    LoadCase,
    PointLoad,
    SupportType,
    solve,
)

P, X, F = SupportType.PINNED, SupportType.FIXED, SupportType.FREE


def two_span() -> BeamModel:
    return BeamModel((5000.0, 5000.0), (P, P, P), 1e14)


@pytest.mark.parametrize(
    ("spans", "supports", "ei"),
    [
        ((), (P,), 1e14),
        ((0.0,), (P, P), 1e14),
        ((-1.0,), (P, P), 1e14),
        ((math.nan,), (P, P), 1e14),
        ((math.inf,), (P, P), 1e14),
        ((5000.0,), (P, P, P), 1e14),
        ((5000.0,), (P, P), 0.0),
        ((5000.0,), (P, P), -1e14),
        ((5000.0,), (P, P), math.nan),
        ((5000.0, 5000.0), (P, P, P), (1e14,)),
        ((5000.0, 5000.0), (P, P, P), (1e14, 0.0)),
    ],
)
def test_invalid_geometry_is_rejected(
    spans: tuple[float, ...], supports: tuple[SupportType, ...], ei: float | tuple[float, ...]
) -> None:
    with pytest.raises(AnalysisInputError):
        BeamModel(spans, supports, ei)


@pytest.mark.parametrize(
    "supports",
    [(P, F), (F, P), (F, F), (F, P, F), (F, F, F)],
)
def test_unstable_supports_are_rejected(supports: tuple[SupportType, ...]) -> None:
    spans = (5000.0,) * (len(supports) - 1)
    with pytest.raises(AnalysisInputError, match="unstable"):
        BeamModel(spans, supports, 1e14)


@pytest.mark.parametrize("supports", [(X, F), (F, X), (P, P), (F, P, P), (P, F, P)])
def test_stable_supports_are_accepted(supports: tuple[SupportType, ...]) -> None:
    BeamModel((5000.0,) * (len(supports) - 1), supports, 1e14)


def test_ei_per_span() -> None:
    model = BeamModel((5000.0, 5000.0), (P, P, P), (1e14, 2e14))
    assert model.ei_of_span(1) == 2e14
    assert two_span().ei_of_span(1) == 1e14


def test_udl_helper_covers_the_span() -> None:
    assert two_span().udl(1, 10.0) == DistributedLoad(1, 0.0, 5000.0, 10.0, 10.0)
    with pytest.raises(AnalysisInputError):
        two_span().udl(2, 10.0)


@pytest.mark.parametrize(
    "load",
    [
        PointLoad(2, 100.0, 1e3),
        PointLoad(-1, 100.0, 1e3),
        PointLoad(0, -1.0, 1e3),
        PointLoad(0, 5000.1, 1e3),
        PointLoad(0, 100.0, math.nan),
        PointLoad(0, math.nan, 1e3),
        DistributedLoad(0, 2000.0, 1000.0, 1.0, 1.0),
        DistributedLoad(0, 1000.0, 1000.0, 1.0, 1.0),
        DistributedLoad(0, -1.0, 1000.0, 1.0, 1.0),
        DistributedLoad(0, 0.0, 6000.0, 1.0, 1.0),
        DistributedLoad(0, 0.0, 1000.0, math.inf, 1.0),
        DistributedLoad(0, 0.0, 1000.0, 1.0, math.nan),
    ],
)
def test_invalid_loads_are_rejected(load: PointLoad | DistributedLoad) -> None:
    with pytest.raises(AnalysisInputError):
        solve(two_span(), LoadCase("bad", (load,)))


def test_too_few_stations_is_rejected() -> None:
    with pytest.raises(AnalysisInputError, match="stations_per_span"):
        solve(two_span(), LoadCase("none", ()), stations_per_span=20)
