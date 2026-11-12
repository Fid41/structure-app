"""Continuous-beam analysis inputs (spec 03 §2, unit 2.1).

Units: N and mm. Loads are positive downward. Load positions are measured from the
left support of their own span.
"""

import math
from dataclasses import dataclass
from enum import StrEnum

from engine.analysis.errors import AnalysisInputError


class SupportType(StrEnum):
    """Vertical support at a beam node. FREE means no support (e.g. a cantilever tip)."""

    PINNED = "pinned"
    FIXED = "fixed"
    FREE = "free"


@dataclass(frozen=True)
class PointLoad:
    """Concentrated load `force_N` at `position_mm` from the left support of the span."""

    span_index: int
    position_mm: float
    force_N: float


@dataclass(frozen=True)
class DistributedLoad:
    """Load varying linearly from `load_start_N_per_mm` at `start_mm` to `load_end_N_per_mm`
    at `end_mm`. Equal ends give a (partial) UDL; a zero end gives a triangle."""

    span_index: int
    start_mm: float
    end_mm: float
    load_start_N_per_mm: float
    load_end_N_per_mm: float


Load = PointLoad | DistributedLoad


@dataclass(frozen=True)
class LoadCase:
    """A named set of loads analysed together."""

    name: str
    loads: tuple[Load, ...]


def _require_finite(value: float, what: str) -> None:
    if not math.isfinite(value):
        raise AnalysisInputError(f"{what} must be finite, got {value!r}")


def _require_positive(value: float, what: str) -> None:
    _require_finite(value, what)
    if value <= 0:
        raise AnalysisInputError(f"{what} must be > 0, got {value!r}")


@dataclass(frozen=True)
class BeamModel:
    """A line of spans on supports. `supports` has one entry per node (spans + 1).

    `ei_N_mm2` is one flexural rigidity for every span (constant EI, the default) or one
    value per span.
    """

    spans_mm: tuple[float, ...]
    supports: tuple[SupportType, ...]
    ei_N_mm2: float | tuple[float, ...]

    def __post_init__(self) -> None:
        if not self.spans_mm:
            raise AnalysisInputError("a beam needs at least one span")
        for i, span_mm in enumerate(self.spans_mm):
            _require_positive(span_mm, f"span {i} length")
        if len(self.supports) != len(self.spans_mm) + 1:
            raise AnalysisInputError(
                f"{len(self.spans_mm)} spans need {len(self.spans_mm) + 1} supports, "
                f"got {len(self.supports)}"
            )
        if isinstance(self.ei_N_mm2, tuple):
            if len(self.ei_N_mm2) != len(self.spans_mm):
                raise AnalysisInputError(
                    f"EI needs one value per span ({len(self.spans_mm)}), got {len(self.ei_N_mm2)}"
                )
            for i, ei in enumerate(self.ei_N_mm2):
                _require_positive(ei, f"EI of span {i}")
        else:
            _require_positive(self.ei_N_mm2, "EI")
        self._require_stable()

    def _require_stable(self) -> None:
        # A continuous beam without hinges is a rigid body with two in-plane modes
        # (vertical translation, rotation). One fixed support, or two supports, stops both.
        fixed = self.supports.count(SupportType.FIXED)
        supported = len(self.supports) - self.supports.count(SupportType.FREE)
        if fixed == 0 and supported < 2:
            raise AnalysisInputError(
                "beam is unstable: it needs a fixed support or at least two supports"
            )

    @property
    def span_count(self) -> int:
        return len(self.spans_mm)

    def ei_of_span(self, span_index: int) -> float:
        if isinstance(self.ei_N_mm2, tuple):
            return self.ei_N_mm2[span_index]
        return self.ei_N_mm2

    def udl(self, span_index: int, load_N_per_mm: float) -> DistributedLoad:
        """A uniform load over the whole of one span."""
        self._require_span_index(span_index)
        span_mm = self.spans_mm[span_index]
        return DistributedLoad(span_index, 0.0, span_mm, load_N_per_mm, load_N_per_mm)

    def check_case(self, case: LoadCase) -> None:
        """Raise `AnalysisInputError` if any load does not fit this beam."""
        for load in case.loads:
            self._require_span_index(load.span_index)
            span_mm = self.spans_mm[load.span_index]
            if isinstance(load, PointLoad):
                _require_finite(load.force_N, "point load")
                self._require_within(load.position_mm, span_mm, "point load position")
            else:
                _require_finite(load.load_start_N_per_mm, "distributed load start value")
                _require_finite(load.load_end_N_per_mm, "distributed load end value")
                self._require_within(load.start_mm, span_mm, "distributed load start")
                self._require_within(load.end_mm, span_mm, "distributed load end")
                if load.start_mm >= load.end_mm:
                    raise AnalysisInputError(
                        f"distributed load start ({load.start_mm}) must be before "
                        f"its end ({load.end_mm})"
                    )

    def _require_span_index(self, span_index: int) -> None:
        if not 0 <= span_index < self.span_count:
            raise AnalysisInputError(
                f"span index {span_index} is out of range (0..{self.span_count - 1})"
            )

    @staticmethod
    def _require_within(position_mm: float, span_mm: float, what: str) -> None:
        _require_finite(position_mm, what)
        if not 0 <= position_mm <= span_mm:
            raise AnalysisInputError(f"{what} {position_mm} mm is outside the span 0..{span_mm}")
