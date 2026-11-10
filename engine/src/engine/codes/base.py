"""The swappable design code interface (spec 02 §2, architecture-context.md §2.3).

Designers call a `DesignCode`; BS 8110 and EC2 are separate implementations.
Code-specific values live only in `codes/bs8110/` and `codes/ec2/`.
"""

import math
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import Literal

from engine.calc_trace.format import format_number
from engine.codes.errors import DesignCodeError

LoadType = Literal["dead", "imposed", "wind"]
LimitState = Literal["ULS", "SLS"]
DesignSituation = Literal["persistent", "accidental"]


@dataclass(frozen=True)
class CodeSettings:
    """Project settings that choose how a code behaves. None means the code's default.

    Each code validates the fields it uses and rejects the ones it doesn't.
    - `edition`: BS 8110 edition, or the EC2 National Annex.
    - `combination_rule`: EC2 only, "6.10" or "6.10a/b".
    """

    edition: str | None = None
    combination_rule: str | None = None


class GammaMPurpose(StrEnum):
    """What a material partial factor is used for. Every code answers every purpose."""

    CONCRETE_FLEXURE_AXIAL = "concrete_flexure_axial"
    CONCRETE_SHEAR = "concrete_shear"
    CONCRETE_BOND = "concrete_bond"
    STEEL = "steel"


@dataclass(frozen=True)
class LoadFactor:
    """Partial factor on one load type.

    `adverse` applies where the load increases the effect, `beneficial` where it reduces it.
    """

    adverse: float
    beneficial: float
    # Optional parts of `adverse`: adverse = gamma × psi (a missing part counts as 1).
    # `psi` is any reduction on γ: ψ0/ψ1/ψ2, or ξ in EN 1990 Expr. (6.10b).
    # Not compared: two factors are equal when their values are equal.
    gamma: float | None = field(default=None, compare=False)
    gamma_label: str | None = field(default=None, compare=False)
    psi: float | None = field(default=None, compare=False)
    psi_label: str | None = field(default=None, compare=False)

    def __post_init__(self) -> None:
        for label, value in (("adverse", self.adverse), ("beneficial", self.beneficial)):
            if not math.isfinite(value) or value < 0:
                raise DesignCodeError(f"{label} load factor must be finite and >= 0, got {value}")
        if self.beneficial > self.adverse:
            raise DesignCodeError(
                f"beneficial factor {self.beneficial} exceeds adverse factor {self.adverse}"
            )
        self._check_parts()

    def _check_parts(self) -> None:
        for part, value, label in (
            ("gamma", self.gamma, self.gamma_label),
            ("psi", self.psi, self.psi_label),
        ):
            if (value is None) != (label is None or not label.strip()):
                raise DesignCodeError(f"{part} and {part}_label must be given together")
        if self.gamma is None and self.psi is None:
            return
        product = (self.gamma if self.gamma is not None else 1.0) * (
            self.psi if self.psi is not None else 1.0
        )
        if not math.isclose(self.adverse, product, rel_tol=1e-12, abs_tol=1e-12):
            raise DesignCodeError(
                f"adverse factor {self.adverse} does not equal its parts' product {product}"
            )

    @classmethod
    def from_parts(
        cls,
        *,
        beneficial: float,
        gamma: float | None = None,
        gamma_label: str | None = None,
        psi: float | None = None,
        psi_label: str | None = None,
    ) -> "LoadFactor":
        """Build a factor whose adverse value is gamma × psi."""
        adverse = (gamma if gamma is not None else 1.0) * (psi if psi is not None else 1.0)
        return cls(adverse, beneficial, gamma, gamma_label, psi, psi_label)

    def describe(self) -> str:
        """The adverse factor's working, e.g. "γQ·ψ0 = 1.5 × 0.5 = 0.75"."""
        result = format_number(self.adverse)
        labels = [lbl for lbl in (self.gamma_label, self.psi_label) if lbl is not None]
        values = [format_number(v) for v in (self.gamma, self.psi) if v is not None]
        if not labels:
            return result
        if len(values) == 1:
            return f"{labels[0]} = {result}"
        return f"{'·'.join(labels)} = {' × '.join(values)} = {result}"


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
    def edition(self) -> str:
        """Edition in use (project setting), e.g. "1997 + Amd 3 (2007)" or "UK NA"."""

    @abstractmethod
    def gamma_m(self, purpose: GammaMPurpose, situation: DesignSituation = "persistent") -> float:
        """Material partial safety factor for `purpose` in the given design situation."""

    @abstractmethod
    def uls_combinations(self) -> tuple[LoadCombination, ...]:
        """Ultimate limit state load combinations."""

    @abstractmethod
    def sls_combinations(self) -> tuple[LoadCombination, ...]:
        """Serviceability limit state load combinations."""
