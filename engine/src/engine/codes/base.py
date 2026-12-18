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
from engine.calc_trace.types import CalcStep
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


@dataclass(frozen=True)
class LoadArrangement:
    """One pattern-loading arrangement for a continuous beam (spec 03 §2).

    Each span gets its own factor on the dead and on the imposed load case, so loaded and
    unloaded spans can carry different design loads.
    """

    name: str
    clause: str
    dead_factors: tuple[float, ...]
    imposed_factors: tuple[float, ...]

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise DesignCodeError("load arrangement name must not be empty")
        if not self.clause.strip():
            raise DesignCodeError(f"load arrangement {self.name!r} must cite a clause")
        if not self.dead_factors or len(self.dead_factors) != len(self.imposed_factors):
            raise DesignCodeError(
                f"load arrangement {self.name!r} needs one dead and one imposed factor per span"
            )
        for value in (*self.dead_factors, *self.imposed_factors):
            if not math.isfinite(value) or value < 0:
                raise DesignCodeError(
                    f"load arrangement {self.name!r}: factors must be finite and >= 0, got {value}"
                )

    @property
    def span_count(self) -> int:
        return len(self.dead_factors)

    @classmethod
    def from_loaded_spans(
        cls,
        *,
        name: str,
        clause: str,
        loaded: tuple[bool, ...],
        dead: LoadFactor,
        imposed: LoadFactor,
        dead_on_unloaded: float,
    ) -> "LoadArrangement":
        """Loaded spans take the adverse factors; unloaded spans take `dead_on_unloaded` on
        dead and the imposed beneficial factor."""
        return cls(
            name=name,
            clause=clause,
            dead_factors=tuple(dead.adverse if on else dead_on_unloaded for on in loaded),
            imposed_factors=tuple(imposed.adverse if on else imposed.beneficial for on in loaded),
        )


@dataclass(frozen=True)
class AnalysisClauses:
    """Clauses behind the analysis assumptions printed on every beam calc sheet (spec 03 step 3)."""

    elastic_analysis: str  # linear elastic analysis, stiffness basis, support idealisation
    redistribution: str  # moment redistribution (not used in v1)
    column_loads: str  # beam reactions passed to columns (spec 15 step 2)
    column_moments: str  # column moments from the beams (spec 20 step 1b)
    column_end_restraint: str  # end conditions and clear height (spec 20 step 1b)

    def __post_init__(self) -> None:
        texts = (
            self.elastic_analysis,
            self.redistribution,
            self.column_loads,
            self.column_moments,
            self.column_end_restraint,
        )
        if not all(c.strip() for c in texts):
            raise DesignCodeError("analysis clauses must not be empty")


def require_span_count(span_count: int) -> None:
    """Raise `DesignCodeError` unless a beam has at least one span."""
    if span_count < 1:
        raise DesignCodeError(f"a beam needs at least one span, got {span_count}")


# Span patterns: which spans of a beam are loaded. Geometry only; each code chooses which
# patterns it requires and the factors on them.


def all_spans(span_count: int) -> tuple[bool, ...]:
    return (True,) * span_count


def alternate_spans(span_count: int, first: int) -> tuple[bool, ...]:
    """Spans `first`, `first + 2`, ... loaded (0-based)."""
    return tuple(i >= first and (i - first) % 2 == 0 for i in range(span_count))


def adjacent_spans(span_count: int, left: int) -> tuple[bool, ...]:
    """Spans `left` and `left + 1` loaded (0-based)."""
    return tuple(i in (left, left + 1) for i in range(span_count))


@dataclass(frozen=True)
class ImposedReduction:
    """Reduction of floor imposed load by the number of floors carried (spec 15 step 3).

    `factor` multiplies the imposed load of the floors counted; roof imposed is never reduced.
    `note` says how the reduced load combines with ψ factors in this code."""

    floors: int
    factor: float
    clause: str
    formula: str
    substituted: str
    note: str

    def __post_init__(self) -> None:
        if self.floors < 1:
            raise DesignCodeError(f"floors carried must be at least 1, got {self.floors}")
        if not (math.isfinite(self.factor) and 0 < self.factor <= 1):
            raise DesignCodeError(f"reduction factor must be in (0, 1], got {self.factor}")
        if not all(t.strip() for t in (self.clause, self.formula, self.substituted, self.note)):
            raise DesignCodeError("imposed reduction texts must not be empty")


SpanType = Literal["simply_supported", "end", "interior"]


@dataclass(frozen=True)
class FlangeWidthInput:
    """A span of a beam with slab on one side (L) or both sides (T), for its effective flange
    width (spec 18). `outstands_mm` holds, per flanged side, the actual width available: half
    the clear distance to the next beam (BS 8110 "actual flange width", EC2 bi)."""

    element_id: str
    location: str  # "span1"
    bw_mm: float
    span_mm: float
    span_type: SpanType
    outstands_mm: tuple[float, ...]

    def __post_init__(self) -> None:
        if len(self.outstands_mm) not in (1, 2):
            raise DesignCodeError("a flange has one (L) or two (T) outstands")
        if min(self.bw_mm, self.span_mm, *self.outstands_mm) <= 0:
            raise DesignCodeError("web width, span and outstands must be > 0")


@dataclass(frozen=True)
class FlangeWidth:
    bf_mm: float
    steps: tuple[CalcStep, ...]


MemberKind = Literal["beam", "slab"]


@dataclass(frozen=True)
class SideBarRule:
    """Longitudinal bars on the side faces of a deep beam: at most `max_spacing_mm` apart
    over `zone_mm` from the tension face, each at least `min_diameter_mm`. A `warning` alone
    (no bars detailed) where the code needs reinforcement the engine does not detail."""

    clause: str
    zone_mm: float
    max_spacing_mm: float
    min_diameter_mm: float
    formula: str
    warning: str | None = None


@dataclass(frozen=True)
class CurtailmentRules:
    """Simplified curtailment of a code (BS 8110 Fig. 3.24 beams, 3.25 slabs) as ratios of
    the span l and fractions of the bars. Top steel is measured from the support FACE, bottom
    steel from the support CENTRE-LINE (founder, spec 25 step 1c)."""

    clause: str
    top_full_ratio: float  # 100 % of top bars to this × l from the face, ≥ min_bar_ratio φ
    top_part_ratio: float  # top_part_fraction of them to this × l from the face
    top_part_fraction: float
    top_through_fraction: float  # continuous through the span (0: none)
    min_bar_ratio: float  # 45φ
    bottom_cut_interior_ratio: float  # 100 % stops this × l from an interior support
    bottom_cut_end_ratio: float  # … from an end support of a continuous member
    bottom_continue_fraction: float  # into the supports
    simple_cut_ratio: float  # simply supported member
    simple_continue_fraction: float
    cantilever_full_ratio: float  # 100 % of top bars to this × l from the face
    cantilever_tip_fraction: float  # to the free end
    end_anchorage_ratio: float  # 12φ beyond the centre-line of an end support
    equal_span_tolerance: float  # "approximately equal spans"


@dataclass(frozen=True)
class MinimumEccentricity:
    """A column's minimum (nominal) eccentricity in one plane of bending (spec 20 step 1b)."""

    e_mm: float
    formula: str  # "emin = min(0.05 × 300, 20)"
    clause: str


BarSurface = Literal["plain", "deformed"]


@dataclass(frozen=True)
class BondInput:
    """One bar size for anchorage, lap and mandrel lengths (spec 25 step 1a).

    `concrete_strength_MPa` / `steel_strength_MPa` are characteristic (fcu, fy for BS 8110;
    fck, fyk for EC2). `surface` None: by the steel (plain for mild steel, else deformed).
    `poor_bond`: EC2 η1 0.7; BS 8110 a lap at the top of a section as cast with cover < 2φ.
    `close_laps`: BS 8110 a lap at a corner with cover < 2φ or close to adjacent laps.
    `cover_mm` / `lap_clear_mm` (spec 25 step 2b): the actual cover to the lapped bar and the
    clear distance between adjacent laps; given, BS 8110 decides cl. 3.12.8.13 from them, with
    `poor_bond` meaning "at the top as cast" and `close_laps` "at a corner" (EC2 ignores them).
    `lapped_percent`: EC2 α6, the share of bars lapped within 0.65 l0. `beam_without_links`:
    BS 8110 Table 3.26 note (plain-bar β in beams without the minimum links). Step ids:
    `{element_kind}.{element_id}.detailing.{location}.bond{φ}.…`."""

    element_id: str
    location: str
    bar_mm: float
    concrete_strength_MPa: float
    steel_strength_MPa: float
    element_kind: str = "beam"
    surface: BarSurface | None = None
    poor_bond: bool = False
    close_laps: bool = False
    lapped_percent: float = 100.0
    beam_without_links: bool = False
    cover_mm: float | None = None
    lap_clear_mm: float | None = None

    def __post_init__(self) -> None:
        if min(self.bar_mm, self.concrete_strength_MPa, self.steel_strength_MPa) <= 0:
            raise DesignCodeError("bar size and strengths must be > 0")
        if not 0 < self.lapped_percent <= 100:
            raise DesignCodeError("lapped percent must be in (0, 100]")


@dataclass(frozen=True)
class BondLengths:
    """Design anchorage and lap lengths for bars at full design stress, and the minimum mandrel
    (former) diameter, with the CalcSteps that give them."""

    tension_anchorage_mm: float
    compression_anchorage_mm: float
    tension_lap_mm: float
    compression_lap_mm: float
    mandrel_mm: float
    steps: tuple[CalcStep, ...]


@dataclass(frozen=True)
class StressBlock:
    """A code's section model for columns (spec 20 step 1a): rectangular concrete block of
    `concrete_stress_MPa` over `depth_ratio` × x, ultimate strain `ultimate_strain` at the
    compression face, steel elastic-perfectly plastic (`es_MPa`, `fyd_MPa`). With
    `pivot_strain` set, a section wholly in compression pivots about the strain at
    (1 - pivot_strain / ultimate_strain) × h (EC2 cl. 6.1(5)); None: no pivot."""

    concrete_stress_MPa: float
    depth_ratio: float
    ultimate_strain: float
    es_MPa: float
    fyd_MPa: float
    pivot_strain: float | None
    clause: str

    def __post_init__(self) -> None:
        positive = (
            self.concrete_stress_MPa,
            self.depth_ratio,
            self.ultimate_strain,
            self.es_MPa,
            self.fyd_MPa,
        )
        if min(positive) <= 0 or self.depth_ratio > 1:
            raise DesignCodeError("stress block values must be > 0 and depth ratio ≤ 1")
        if self.pivot_strain is not None and not 0 < self.pivot_strain < self.ultimate_strain:
            raise DesignCodeError("pivot strain must lie between 0 and the ultimate strain")


def require_floors(floors: int) -> None:
    """Raise `DesignCodeError` unless at least one floor is carried."""
    if floors < 1:
        raise DesignCodeError(f"floors carried must be at least 1, got {floors}")


def loaded_label(loaded: tuple[bool, ...]) -> str:
    """Loaded spans, 1-based, e.g. "spans 1, 3 loaded"."""
    numbers = [str(i + 1) for i, on in enumerate(loaded) if on]
    noun = "span" if len(numbers) == 1 else "spans"
    return f"{noun} {', '.join(numbers)} loaded"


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

    @abstractmethod
    def beam_load_arrangements(self, span_count: int) -> tuple[LoadArrangement, ...]:
        """Pattern-loading arrangements for a continuous beam of `span_count` spans.

        A cantilever counts as an ordinary span. No two arrangements are the same, and
        every arrangement loads at least one span.
        """

    @abstractmethod
    def analysis_clauses(self) -> AnalysisClauses:
        """Clauses for the analysis assumptions (elastic analysis, no redistribution)."""

    @abstractmethod
    def imposed_reduction(self, floors: int) -> ImposedReduction:
        """Reduction of floor imposed load on a column, wall or foundation carrying `floors`
        floors (at least 1)."""

    @abstractmethod
    def beam_flange_width(self, flange: FlangeWidthInput) -> FlangeWidth:
        """Effective flange width of a beam span in sagging, with its calc steps."""

    @abstractmethod
    def column_stress_block(
        self, concrete_strength_MPa: float, steel_strength_MPa: float
    ) -> StressBlock:
        """Section model for column design from the characteristic strengths (fcu and fy
        for BS 8110, fck and fyk for EC2)."""

    @abstractmethod
    def column_minimum_eccentricity(self, depth_mm: float) -> MinimumEccentricity:
        """Minimum eccentricity of a column's axial load for bending across `depth_mm`."""

    @abstractmethod
    def bond_lengths(self, bond: BondInput) -> BondLengths:
        """Anchorage and lap lengths and the minimum mandrel diameter of one bar size."""

    @abstractmethod
    def simplified_curtailment(self, kind: MemberKind) -> CurtailmentRules:
        """The code's simplified curtailment rules for beams or slabs."""

    @abstractmethod
    def beam_side_bars(self, b_mm: float, h_mm: float, fy_MPa: float) -> SideBarRule | None:
        """Side-face bars a beam of breadth b and depth h needs, None where it needs none."""

    @property
    @abstractmethod
    def concrete_unit_weight_kN_per_m3(self) -> float:
        """Default unit weight of reinforced concrete for self-weight (a project input may
        replace it)."""
