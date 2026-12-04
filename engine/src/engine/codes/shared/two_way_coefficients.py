"""Two-way slab coefficient tables, as data (spec 19 step 2, founder).

BS 8110-1 Tables 3.13 (simply supported, corners free to lift), 3.14 (restrained panels,
moments) and 3.15 (restrained panels, shear) are used by BS 8110 projects and, per UK
practice (Concrete Centre), by EC2 projects; each code cites them its own way. The values
are the founder's transcription (docs/verification/bs8110-tables.md), never recalled ones.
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


# BS 8110-1:1997 Tables 3.13, 3.14 and 3.15 as transcribed in docs/verification/
# bs8110-tables.md (founder's copy, cross-checked against equations 12, 13 and 16).
_RATIOS = (1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.75, 2.0)
_CASES = {
    "interior panel": RestrainedCase(
        (0.031, 0.037, 0.042, 0.046, 0.050, 0.053, 0.059, 0.063),
        (0.024, 0.028, 0.032, 0.035, 0.037, 0.040, 0.044, 0.048),
        0.032,
        0.024,
        (0.33, 0.36, 0.39, 0.41, 0.43, 0.45, 0.48, 0.50),
        None,
        0.33,
        None,
    ),
    "one short edge discontinuous": RestrainedCase(
        (0.039, 0.044, 0.048, 0.052, 0.055, 0.058, 0.063, 0.067),
        (0.029, 0.033, 0.036, 0.039, 0.041, 0.043, 0.047, 0.050),
        0.037,
        0.028,
        (0.36, 0.39, 0.42, 0.44, 0.45, 0.47, 0.50, 0.52),
        None,
        0.36,
        0.24,
    ),
    "one long edge discontinuous": RestrainedCase(
        (0.039, 0.049, 0.056, 0.062, 0.068, 0.073, 0.082, 0.089),
        (0.030, 0.036, 0.042, 0.047, 0.051, 0.055, 0.062, 0.067),
        0.037,
        0.028,
        (0.36, 0.40, 0.44, 0.47, 0.49, 0.51, 0.55, 0.59),
        (0.24, 0.27, 0.29, 0.31, 0.32, 0.34, 0.36, 0.38),
        0.36,
        None,
    ),
    "two adjacent edges discontinuous": RestrainedCase(
        (0.047, 0.056, 0.063, 0.069, 0.074, 0.078, 0.087, 0.093),
        (0.036, 0.042, 0.047, 0.051, 0.055, 0.059, 0.065, 0.070),
        0.045,
        0.034,
        (0.40, 0.44, 0.47, 0.50, 0.52, 0.54, 0.57, 0.60),
        (0.26, 0.29, 0.31, 0.33, 0.34, 0.35, 0.38, 0.40),
        0.40,
        0.26,
    ),
    "two short edges discontinuous": RestrainedCase(
        (0.046, 0.050, 0.054, 0.057, 0.060, 0.062, 0.067, 0.070),
        (0.034, 0.038, 0.040, 0.043, 0.045, 0.047, 0.050, 0.053),
        None,
        0.034,
        (0.40, 0.43, 0.45, 0.47, 0.48, 0.49, 0.52, 0.54),
        None,
        None,
        0.26,
    ),
    "two long edges discontinuous": RestrainedCase(
        None,
        (0.034, 0.046, 0.056, 0.065, 0.072, 0.078, 0.091, 0.100),
        0.045,
        0.034,
        None,
        (0.26, 0.30, 0.33, 0.36, 0.38, 0.40, 0.44, 0.47),
        0.40,
        None,
    ),
    # Table 3.15 prints rows 7 and 8 as "(one long / short edge discontinuous)"; their
    # values (βvx continuous on a long edge, βvy continuous on a short edge) are cases 7
    # and 8 of Table 3.14, mapped here by the edge conditions (founder).
    "three edges discontinuous (one long edge continuous)": RestrainedCase(
        (0.057, 0.065, 0.071, 0.076, 0.081, 0.084, 0.092, 0.098),
        (0.043, 0.048, 0.053, 0.057, 0.060, 0.063, 0.069, 0.074),
        None,
        0.044,
        (0.45, 0.48, 0.51, 0.53, 0.55, 0.57, 0.60, 0.63),
        (0.30, 0.32, 0.34, 0.35, 0.36, 0.37, 0.39, 0.41),
        None,
        0.29,
    ),
    "three edges discontinuous (one short edge continuous)": RestrainedCase(
        None,
        (0.042, 0.054, 0.063, 0.071, 0.078, 0.084, 0.096, 0.105),
        0.058,
        0.044,
        None,
        (0.29, 0.33, 0.36, 0.38, 0.40, 0.42, 0.45, 0.48),
        0.45,
        0.30,
    ),
    "four edges discontinuous": RestrainedCase(
        None,
        (0.055, 0.065, 0.074, 0.081, 0.087, 0.092, 0.103, 0.111),
        None,
        0.056,
        None,
        (0.33, 0.36, 0.39, 0.41, 0.43, 0.45, 0.48, 0.50),
        None,
        0.33,
    ),
}
ENTERED_TABLES: TwoWayTables | None = TwoWayTables(
    source="BS 8110-1:1997 Tables 3.13-3.15 (docs/verification/bs8110-tables.md)",
    moment_ratios=_RATIOS,
    shear_ratios=_RATIOS,
    cases=_CASES,
    simple_ratios=_RATIOS,
    alpha_sx=(0.062, 0.074, 0.084, 0.093, 0.099, 0.104, 0.113, 0.118),
    alpha_sy=(0.062, 0.061, 0.059, 0.055, 0.051, 0.046, 0.037, 0.029),
)
