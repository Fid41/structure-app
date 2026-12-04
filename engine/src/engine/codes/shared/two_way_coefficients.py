"""Two-way slab coefficient tables, as data (spec 19 step 2, founder).

BS 8110-1 Tables 3.13 (simply supported, corners free to lift), 3.14 (restrained panels,
moments) and 3.15 (restrained panels, shear) are used by BS 8110 projects and, per UK
practice (Concrete Centre), by EC2 projects; each code cites them its own way. The values
are entered by the founder from the code: none are written here from memory.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

from engine.design.errors import DesignInputError

PANEL_CASES = (
    "interior panel",
    "one short edge discontinuous",
    "one long edge discontinuous",
    "two adjacent edges discontinuous",
    "two short edges discontinuous",
    "two long edges discontinuous",
    "three edges discontinuous (one long edge continuous)",
    "three edges discontinuous (one short edge continuous)",
    "four edges discontinuous",
)

_CASE_ORDER = ((0, 0), (1, 0), (0, 1), (1, 1), (2, 0), (0, 2), (2, 1), (1, 2), (2, 2))


def panel_case_name(short_discontinuous: int, long_discontinuous: int) -> str:
    """The Table 3.14 type of panel from its counts of discontinuous short and long edges."""
    return PANEL_CASES[_CASE_ORDER.index((short_discontinuous, long_discontinuous))]


@dataclass(frozen=True)
class RestrainedCase:
    """One Table 3.14 / 3.15 row set; None where the table gives no value (no edge of
    that kind is continuous, or none is discontinuous). βsx and βvx vary with ly/lx."""

    bsx_negative: tuple[float, ...] | None
    bsx_positive: tuple[float, ...]
    bsy_negative: float | None
    bsy_positive: float
    bvx_continuous: tuple[float, ...] | None
    bvx_discontinuous: tuple[float, ...] | None
    bvy_continuous: float | None
    bvy_discontinuous: float | None


@dataclass(frozen=True)
class TwoWayTables:
    source: str  # where the values were entered from (printed nowhere, kept for review)
    moment_ratios: tuple[float, ...]  # Table 3.14 ly/lx columns
    shear_ratios: tuple[float, ...]  # Table 3.15 ly/lx columns
    cases: Mapping[str, RestrainedCase]
    simple_ratios: tuple[float, ...]  # Table 3.13 ly/lx columns
    alpha_sx: tuple[float, ...]
    alpha_sy: tuple[float, ...]

    def __post_init__(self) -> None:
        if set(self.cases) != set(PANEL_CASES):
            raise DesignInputError("two-way tables need exactly the nine panel cases")
        object.__setattr__(self, "cases", MappingProxyType(dict(self.cases)))
        for ratios, rows in (
            (self.simple_ratios, (self.alpha_sx, self.alpha_sy)),
            (self.moment_ratios, [c.bsx_positive for c in self.cases.values()]),
            (self.moment_ratios, [c.bsx_negative for c in self.cases.values()]),
            (self.shear_ratios, [c.bvx_continuous for c in self.cases.values()]),
            (self.shear_ratios, [c.bvx_discontinuous for c in self.cases.values()]),
        ):
            _check_columns(ratios, rows)


def _check_columns(ratios: Sequence[float], rows: Sequence[Sequence[float] | None]) -> None:
    if list(ratios) != sorted(set(ratios)) or not ratios or ratios[0] != 1.0:
        raise DesignInputError("ly/lx columns must rise from 1.0")
    if any(row is not None and len(row) != len(ratios) for row in rows):
        raise DesignInputError("every coefficient row needs one value per ly/lx column")


def interpolate(ratios: Sequence[float], values: Sequence[float], ratio: float) -> float:
    """Linear interpolation in ly/lx between the table's columns (no extrapolation)."""
    if not ratios[0] <= ratio <= ratios[-1]:
        raise DesignInputError(f"ly/lx {ratio:.3f} is outside the table ({ratios[-1]:g} max)")
    for (r0, v0), (r1, v1) in zip(
        zip(ratios, values, strict=True), zip(ratios[1:], values[1:], strict=True), strict=False
    ):
        if ratio <= r1:
            return v0 + (v1 - v0) * (ratio - r0) / (r1 - r0)
    return values[0]  # a single-column table at ly/lx 1.0


@dataclass(frozen=True)
class PanelCoefficients:
    """Coefficients of one panel at its ly/lx: moments β n lx², shears βv n lx."""

    bsx: float
    bsy: float
    bsx_negative: float | None
    bsy_negative: float | None
    bvx_continuous: float | None
    bvx_discontinuous: float | None
    bvy_continuous: float | None
    bvy_discontinuous: float | None


def _at(ratios: Sequence[float], values: Sequence[float] | None, ratio: float) -> float | None:
    return None if values is None else interpolate(ratios, values, ratio)


def restrained(tables: TwoWayTables, case: str, ratio: float) -> PanelCoefficients:
    """Table 3.14 moments and Table 3.15 shears of a restrained panel."""
    c, m, v = tables.cases[case], tables.moment_ratios, tables.shear_ratios
    return PanelCoefficients(
        interpolate(m, c.bsx_positive, ratio),
        c.bsy_positive,
        _at(m, c.bsx_negative, ratio),
        c.bsy_negative,
        _at(v, c.bvx_continuous, ratio),
        _at(v, c.bvx_discontinuous, ratio),
        c.bvy_continuous,
        c.bvy_discontinuous,
    )


def simply_supported(tables: TwoWayTables, ratio: float) -> PanelCoefficients:
    """Table 3.13 span moments; shears as a panel with four discontinuous edges (Table
    3.15, VERIFY); no support moments."""
    shear = restrained(tables, "four edges discontinuous", ratio)
    r = tables.simple_ratios
    return PanelCoefficients(
        interpolate(r, tables.alpha_sx, ratio),
        interpolate(r, tables.alpha_sy, ratio),
        None,
        None,
        None,
        shear.bvx_discontinuous,
        None,
        shear.bvy_discontinuous,
    )


# VERIFY: the founder enters BS 8110-1 Tables 3.13, 3.14 and 3.15 here; until then two-way
# slabs are refused with a message (never designed with recalled values).
ENTERED_TABLES: TwoWayTables | None = None
