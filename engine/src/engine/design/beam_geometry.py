"""Code-independent beam section geometry, shared by the BS 8110 and EC2 designers."""

import math
from dataclasses import dataclass
from typing import Literal

from engine.design.errors import DesignInputError

Face = Literal["sagging", "hogging"]


def require_positive(name: str, value: float) -> None:
    if not math.isfinite(value) or value <= 0:
        raise DesignInputError(f"{name} must be a positive finite number, got {value!r}")


@dataclass(frozen=True)
class Flange:
    """Flange of a T or L beam. `bf_mm` is the effective width, as given.
    `kind` matters only for minimum steel with the flange in tension."""

    bf_mm: float
    hf_mm: float
    kind: Literal["T", "L"] = "T"


@dataclass(frozen=True)
class BeamSection:
    """`b_mm` is the width (the web width bw for a flanged beam). `d2_mm` is d', the
    depth from the compression face to the compression steel."""

    b_mm: float
    h_mm: float
    d_mm: float
    d2_mm: float
    flange: Flange | None = None

    def __post_init__(self) -> None:
        for name in ("b_mm", "h_mm", "d_mm", "d2_mm"):
            require_positive(name, getattr(self, name))
        if self.d_mm >= self.h_mm:
            raise DesignInputError(f"d_mm ({self.d_mm}) must be less than h_mm ({self.h_mm})")
        if self.d2_mm >= self.d_mm:
            raise DesignInputError(f"d2_mm ({self.d2_mm}) must be less than d_mm ({self.d_mm})")
        if self.flange is not None:
            require_positive("bf_mm", self.flange.bf_mm)
            require_positive("hf_mm", self.flange.hf_mm)
            if self.flange.bf_mm < self.b_mm:
                raise DesignInputError("flange width bf_mm must not be less than web width b_mm")
            if self.flange.hf_mm >= self.h_mm:
                raise DesignInputError("flange depth hf_mm must be less than h_mm")
            if self.flange.kind not in ("T", "L"):
                raise DesignInputError(f"flange kind must be 'T' or 'L', got {self.flange.kind!r}")


@dataclass(frozen=True)
class Links:
    """Link bar size, number of vertical legs, and nominal cover to the links."""

    diameter_mm: float
    legs: int
    cover_mm: float

    def __post_init__(self) -> None:
        require_positive("diameter_mm", self.diameter_mm)
        require_positive("cover_mm", self.cover_mm)
        if isinstance(self.legs, bool) or not isinstance(self.legs, int) or self.legs < 2:
            raise DesignInputError(f"legs must be an integer ≥ 2, got {self.legs!r}")


def gross_area_mm2(section: BeamSection) -> float:
    """Gross concrete area: b h plus the flange outstand (bf - bw) hf."""
    flange = section.flange
    outstand = 0.0 if flange is None else (flange.bf_mm - section.b_mm) * flange.hf_mm
    return section.b_mm * section.h_mm + outstand
