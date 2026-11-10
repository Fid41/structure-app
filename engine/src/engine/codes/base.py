"""The swappable design code interface (spec 02 §2, architecture-context.md §2.3).

Designers call a `DesignCode`; BS 8110 and EC2 are separate implementations.
Code-specific values live only in `codes/bs8110/` and `codes/ec2/`.
"""

import math
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from engine.codes.errors import DesignCodeError

LoadType = Literal["dead", "imposed", "wind"]
LimitState = Literal["ULS", "SLS"]


@dataclass(frozen=True)
class LoadFactor:
    """Partial factor on one load type.

    `adverse` applies where the load increases the effect, `beneficial` where it reduces it.
    """

    adverse: float
    beneficial: float

    def __post_init__(self) -> None:
        for label, value in (("adverse", self.adverse), ("beneficial", self.beneficial)):
            if not math.isfinite(value) or value < 0:
                raise DesignCodeError(f"{label} load factor must be finite and >= 0, got {value}")
        if self.beneficial > self.adverse:
            raise DesignCodeError(
                f"beneficial factor {self.beneficial} exceeds adverse factor {self.adverse}"
            )


@dataclass(frozen=True)
class LoadCombination:
    """One code load combination, with the clause it comes from."""

    name: str
    limit_state: LimitState
    clause: str
    factors: Mapping[LoadType, LoadFactor]

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise DesignCodeError("load combination name must not be empty")
        if not self.clause.strip():
            raise DesignCodeError(f"load combination {self.name!r} must cite a clause")
        if not self.factors:
            raise DesignCodeError(f"load combination {self.name!r} has no load factors")
        # Read-only copy so a combination cannot be changed after it is built.
        object.__setattr__(self, "factors", MappingProxyType(dict(self.factors)))


class DesignCode(ABC):
    """A design code: load combinations and material factors, plus element checks in later specs."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Registry name, e.g. "BS8110" or "EC2"."""

    @property
    @abstractmethod
    def gamma_m_concrete(self) -> float:
        """Partial safety factor for concrete."""

    @property
    @abstractmethod
    def gamma_m_steel(self) -> float:
        """Partial safety factor for reinforcement."""

    @abstractmethod
    def uls_combinations(self) -> tuple[LoadCombination, ...]:
        """Ultimate limit state load combinations."""

    @abstractmethod
    def sls_combinations(self) -> tuple[LoadCombination, ...]:
        """Serviceability limit state load combinations."""
