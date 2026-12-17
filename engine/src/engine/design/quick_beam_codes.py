"""Design-code inputs of the quick beam: one adapter per code (spec 07 step 4, unit 2.9).

`design/quick_beam.py` is code-agnostic: everything that depends on the design code comes
from the `QuickBeamCode` the beam carries (`BS8110BeamInputs` or `EC2BeamInputs`):
materials, detailing inputs, the section and shear design functions, the support condition
used for span/depth, the quasi-permanent load ratio (EC2 crack control), the link spacing
of a shear result, the design-basis rows and the calc sheet header labels.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import ClassVar, Protocol

from engine.analysis.beam_model import SupportType
from engine.calc_trace import CalcStep, trace
from engine.calc_trace.format import format_number
from engine.calc_trace.types import ResultStatus
from engine.codes.base import DesignCode, LoadCombination
from engine.codes.bs8110.beam import BeamMaterials
from engine.codes.bs8110.beam_detailing import DetailingInputs, Exposure
from engine.codes.bs8110.beam_section import design_section_case
from engine.codes.bs8110.beam_shear import ShearMaterials, ShearResult, design_shear_case
from engine.codes.bs8110.edition import PART_1_LABEL, SHORT_LABEL, BS8110Edition
from engine.codes.ec2 import factors as ec2_factors
from engine.codes.ec2.beam import EC2BeamMaterials
from engine.codes.ec2.beam_detailing import EC2DetailingInputs
from engine.codes.ec2.beam_section import section_designer
from engine.codes.ec2.beam_shear import EC2ShearMaterials, EC2ShearResult
from engine.codes.ec2.beam_shear import design_shear_case as ec2_design_shear_case
from engine.codes.ec2.code import EC2
from engine.codes.ec2.settings import EN_1992_LABEL, EC2NationalAnnex
from engine.codes.ec2.settings import SHORT_LABEL as EC2_SHORT_LABEL
from engine.design.errors import DesignInputError
from engine.design.suggestions import (
    BeamMaterialsLike,
    DetailingSettings,
    GradedMaterials,
    SectionCase,
    ShearCase,
)
from engine.detailing.bars import BAR_DIAMETERS_MM, DEFAULT_LAYER_GAP_MM, BarArrangement, BarMark
from engine.units import n_to_kn

Row = tuple[str, str]
# VERIFY: σs basis for EC2 crack control (founder 2026-11-15, Concrete Centre How to: Beams).
QUASI_PERMANENT_REF = ec2_factors.CRACK_STRESS_REF
QUASI_PERMANENT_DECIMALS = 3


class DetailingLike(Protocol):
    @property
    def tension_bars(self) -> BarArrangement | None: ...

    @property
    def compression_bars(self) -> BarArrangement | None: ...

    @property
    def as_prov_mm2(self) -> float: ...

    @property
    def as_design_mm2(self) -> float: ...


class SectionDesignLike(Protocol):
    @property
    def steps(self) -> tuple[CalcStep, ...]: ...

    @property
    def status(self) -> ResultStatus: ...

    @property
    def detailing(self) -> DetailingLike | None: ...


class ShearResultLike(Protocol):
    @property
    def steps(self) -> tuple[CalcStep, ...]: ...

    @property
    def status(self) -> ResultStatus: ...


class QuickBeamCode(Protocol):
    """What the quick beam needs from a design code."""

    shear_required_key: ClassVar[str]
    # Section table heading of the required steel column (calc sheet).
    section_required_heading: ClassVar[str]

    def section_materials(self) -> BeamMaterialsLike: ...

    @property
    def strengths_MPa(self) -> tuple[float, float]:
        """Characteristic concrete and main steel strength (fcu, fy or fck, fyk)."""
        ...

    def shear_materials(self) -> GradedMaterials: ...

    def detailing_inputs(
        self,
        cover_mm: float,
        link_diameter_mm: float,
        aggregate_mm: float,
        min_main_bar_mm: float,
        bar_mark: BarMark,
        max_main_bar_mm: float = BAR_DIAMETERS_MM[-1],
        layer_gap_mm: float = DEFAULT_LAYER_GAP_MM,
    ) -> DetailingSettings: ...

    def section_designer(
        self, quasi_permanent_ratio: float | None
    ) -> Callable[[SectionCase], SectionDesignLike]: ...

    def shear_designer(self) -> Callable[[ShearCase], ShearResultLike]: ...

    @property
    def uses_quasi_permanent_ratio(self) -> bool: ...

    def span_support(self, supports: tuple[SupportType, ...], s: int) -> str: ...

    def hogging_support(
        self, supports: tuple[SupportType, ...], spans_mm: tuple[float, ...], i: int
    ) -> tuple[str, float]: ...

    def link_spacing_mm(self, result: ShearResultLike) -> float | None: ...

    def basis_rows(self, code: DesignCode, aggregate_mm: float) -> tuple[Row, ...]:
        """Design basis rows: concrete, steel, then the code's other inputs."""
        ...

    def header_labels(self, code: DesignCode) -> tuple[str, str]: ...


def _n(x: float) -> str:
    return format_number(x)


def _is_cantilever(supports: tuple[SupportType, ...], s: int) -> bool:
    return SupportType.FREE in (supports[s], supports[s + 1])


def _cantilever_root(
    supports: tuple[SupportType, ...], spans_mm: tuple[float, ...], i: int
) -> tuple[list[int], list[int]]:
    """Spans either side of support i, and those that are cantilevers."""
    adjacent = [s for s in (i - 1, i) if 0 <= s < len(spans_mm)]
    return adjacent, [s for s in adjacent if _is_cantilever(supports, s)]


# --- BS 8110 ----------------------------------------------------------------------------


@dataclass(frozen=True)
class BS8110BeamInputs:
    fcu_MPa: float
    fy_MPa: float
    fyv_MPa: float
    exposure: Exposure

    shear_required_key: ClassVar[str] = "asv_sv"
    section_required_heading: ClassVar[str] = "As,req / Asv/sv"

    @property
    def strengths_MPa(self) -> tuple[float, float]:
        return self.fcu_MPa, self.fy_MPa

    def section_materials(self) -> BeamMaterials:
        return BeamMaterials(self.fcu_MPa, self.fy_MPa)

    def shear_materials(self) -> ShearMaterials:
        return ShearMaterials(self.fcu_MPa, self.fyv_MPa)

    def detailing_inputs(
        self,
        cover_mm: float,
        link_diameter_mm: float,
        aggregate_mm: float,
        min_main_bar_mm: float,
        bar_mark: BarMark,
        max_main_bar_mm: float = BAR_DIAMETERS_MM[-1],
        layer_gap_mm: float = DEFAULT_LAYER_GAP_MM,
    ) -> DetailingInputs:
        return DetailingInputs(
            cover_mm,
            link_diameter_mm,
            aggregate_mm,
            self.exposure,
            min_main_bar_mm,
            bar_mark,
            max_main_bar_mm,
            layer_gap_mm,
        )

    def section_designer(
        self, quasi_permanent_ratio: float | None
    ) -> Callable[[SectionCase], SectionDesignLike]:
        return design_section_case

    def shear_designer(self) -> Callable[[ShearCase], ShearResultLike]:
        return design_shear_case

    @property
    def uses_quasi_permanent_ratio(self) -> bool:
        return False

    def span_support(self, supports: tuple[SupportType, ...], s: int) -> str:
        if _is_cantilever(supports, s):
            return "cantilever"
        if len(supports) == 2 and supports == (SupportType.PINNED, SupportType.PINNED):
            return "simply_supported"
        return "continuous"

    def hogging_support(
        self, supports: tuple[SupportType, ...], spans_mm: tuple[float, ...], i: int
    ) -> tuple[str, float]:
        """A support next to a cantilever governs its deflection (the longest cantilever)."""
        adjacent, cantilevers = _cantilever_root(supports, spans_mm, i)
        if cantilevers:
            return "cantilever", max(spans_mm[s] for s in cantilevers)
        return "continuous", max(spans_mm[s] for s in adjacent)

    def link_spacing_mm(self, result: ShearResultLike) -> float | None:
        return result.sv_prov_mm if isinstance(result, ShearResult) else None

    def basis_rows(self, code: DesignCode, aggregate_mm: float) -> tuple[Row, ...]:
        return (
            ("Concrete", f"fcu = {_n(self.fcu_MPa)} N/mm²"),
            ("Steel", f"fy = {_n(self.fy_MPa)} N/mm², fyv = {_n(self.fyv_MPa)} N/mm²"),
            ("Aggregate, exposure", f"{_n(aggregate_mm)} mm, {self.exposure}"),
        )

    def header_labels(self, code: DesignCode) -> tuple[str, str]:
        edition = BS8110Edition(code.edition)
        return PART_1_LABEL[edition], SHORT_LABEL[edition]


# --- EC2 --------------------------------------------------------------------------------


@dataclass(frozen=True)
class EC2BeamInputs:
    fck_MPa: float
    fyk_MPa: float
    fywk_MPa: float
    delta_c_dev_mm: float = ec2_factors.DELTA_C_DEV_DEFAULT_MM
    supports_brittle_partitions: bool = True

    shear_required_key: ClassVar[str] = "asw_s"
    section_required_heading: ClassVar[str] = "As,req / Asw/s"

    @property
    def strengths_MPa(self) -> tuple[float, float]:
        return self.fck_MPa, self.fyk_MPa

    def section_materials(self) -> EC2BeamMaterials:
        return EC2BeamMaterials(self.fck_MPa, self.fyk_MPa)

    def shear_materials(self) -> EC2ShearMaterials:
        return EC2ShearMaterials(self.fck_MPa, self.fywk_MPa)

    def detailing_inputs(
        self,
        cover_mm: float,
        link_diameter_mm: float,
        aggregate_mm: float,
        min_main_bar_mm: float,
        bar_mark: BarMark,
        max_main_bar_mm: float = BAR_DIAMETERS_MM[-1],
        layer_gap_mm: float = DEFAULT_LAYER_GAP_MM,
    ) -> EC2DetailingInputs:
        return EC2DetailingInputs(
            cover_mm,
            link_diameter_mm,
            aggregate_mm,
            min_main_bar_mm,
            self.delta_c_dev_mm,
            bar_mark,
            max_main_bar_mm,
            layer_gap_mm,
        )

    def section_designer(
        self, quasi_permanent_ratio: float | None
    ) -> Callable[[SectionCase], SectionDesignLike]:
        if quasi_permanent_ratio is None:
            raise DesignInputError("EC2 section design needs the quasi-permanent load ratio")
        return section_designer(quasi_permanent_ratio, self.supports_brittle_partitions)

    def shear_designer(self) -> Callable[[ShearCase], ShearResultLike]:
        return ec2_design_shear_case

    @property
    def uses_quasi_permanent_ratio(self) -> bool:
        return True

    def span_support(self, supports: tuple[SupportType, ...], s: int) -> str:
        """Table 7.4N system (founder, VERIFY): a span with a free end is a cantilever; one
        pinned-pinned span is simply supported; a span with a supported span (not a
        cantilever) on both sides is interior; any other span, including one next to a
        cantilever or with a fixed beam end, is an end span (conservative)."""
        if _is_cantilever(supports, s):
            return "cantilever"
        if len(supports) == 2:
            pinned = supports == (SupportType.PINNED, SupportType.PINNED)
            return "simply_supported" if pinned else "end_span"
        last = len(supports) - 2
        neighbours = [n for n in (s - 1, s + 1) if 0 <= n <= last]
        continuous = [n for n in neighbours if not _is_cantilever(supports, n)]
        return "interior_span" if len(continuous) == 2 else "end_span"

    def hogging_support(
        self, supports: tuple[SupportType, ...], spans_mm: tuple[float, ...], i: int
    ) -> tuple[str, float]:
        """Only a cantilever root checks span/depth at a support (the longest cantilever);
        otherwise the support type is not used."""
        adjacent, cantilevers = _cantilever_root(supports, spans_mm, i)
        if cantilevers:
            return "cantilever", max(spans_mm[s] for s in cantilevers)
        return "end_span", max(spans_mm[s] for s in adjacent)

    def link_spacing_mm(self, result: ShearResultLike) -> float | None:
        return result.s_prov_mm if isinstance(result, EC2ShearResult) else None

    def basis_rows(self, code: DesignCode, aggregate_mm: float) -> tuple[Row, ...]:
        grade = self.section_materials().grade_label(self.fck_MPa)
        partitions = "yes" if self.supports_brittle_partitions else "no"
        rule = code.combination_rule if isinstance(code, EC2) else ""
        return (
            ("Concrete", f"fck = {_n(self.fck_MPa)} N/mm² ({grade})"),
            ("Steel", f"fyk = {_n(self.fyk_MPa)} N/mm², fywk = {_n(self.fywk_MPa)} N/mm²"),
            (
                "Aggregate, cover deviation",
                f"dg {_n(aggregate_mm)} mm, Δcdev {_n(self.delta_c_dev_mm)} mm",
            ),
            ("Supports partitions liable to damage", partitions),
            ("Load combination", f"EN 1990 Expr. ({rule})"),
        )

    def header_labels(self, code: DesignCode) -> tuple[str, str]:
        annex = EC2NationalAnnex(code.edition)
        return EN_1992_LABEL[annex], EC2_SHORT_LABEL[annex]


# --- quasi-permanent load ratio (EC2 crack control) -------------------------------------


def _combination(
    combos: tuple[LoadCombination, ...], name_part: str, loads: set[str]
) -> list[LoadCombination]:
    return [c for c in combos if name_part in c.name and set(c.factors) == loads]


def quasi_permanent_ratio(
    code: DesignCode,
    element_id: str,
    span_index: int,
    dead_N: float,
    imposed_N: float,
    element_kind: str = "beam",
) -> tuple[float, CalcStep]:
    """(Gk + ψ2 Qk)/(γG Gk + γQ Qk) for one span's characteristic loads, with ψ2 from the
    code's quasi-permanent combination and γG, γQ from its ULS dead + imposed combination
    (the larger denominator where there are two, Expr. 6.10a/b)."""
    quasi = [c for c in code.sls_combinations() if "quasi-permanent" in c.name]
    uls = _combination(code.uls_combinations(), "dead + imposed", {"dead", "imposed"})
    if not quasi or not uls:
        raise DesignInputError(f"{code.name} has no quasi-permanent or ULS gravity combination")
    psi2 = quasi[0].factors["imposed"].adverse
    governing = max(
        uls,
        key=lambda c: c.factors["dead"].adverse * dead_N + c.factors["imposed"].adverse * imposed_N,
    )
    g_dead, g_imposed = governing.factors["dead"].adverse, governing.factors["imposed"].adverse
    denominator = g_dead * dead_N + g_imposed * imposed_N
    values = {
        "G": n_to_kn(dead_N),
        "Q": n_to_kn(imposed_N),
        "psi": psi2,
        "gG": g_dead,
        "gQ": g_imposed,
    }
    if denominator > 0:
        ratio = (dead_N + psi2 * imposed_N) / denominator
        template = "({G} + {psi} × {Q}) / ({gG} × {G} + {gQ} × {Q})"
    else:
        ratio, template = 1.0, "no load on the span: 1.0 (conservative)"
    step = trace.step(
        id=f"{element_kind}.{element_id}.analysis.span{span_index + 1}.quasi_permanent_ratio",
        group="analysis",
        title="Quasi-permanent / ULS load ratio (steel stress for crack control)",
        clause=f"{quasi[0].clause}; {governing.clause}; {QUASI_PERMANENT_REF}",
        formula="(Gk + ψ2 Qk) / (γG Gk + γQ Qk), span characteristic totals",
        template=template,
        values=values,
        value=ratio,
        unit="-",
        decimals=QUASI_PERMANENT_DECIMALS,
    )
    return ratio, step
