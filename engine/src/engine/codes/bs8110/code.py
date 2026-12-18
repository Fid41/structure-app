"""BS 8110 implementation of the `DesignCode` interface."""

import math

from engine.calc_trace.format import format_number
from engine.codes.base import (
    AnalysisClauses,
    BondInput,
    BondLengths,
    CodeSettings,
    CurtailmentRules,
    DesignCode,
    DesignSituation,
    FlangeWidth,
    FlangeWidthInput,
    GammaMPurpose,
    ImposedReduction,
    LoadArrangement,
    LoadCombination,
    MemberKind,
    MinimumEccentricity,
    SideBarRule,
    StressBlock,
    all_spans,
    alternate_spans,
    loaded_label,
    require_floors,
    require_span_count,
)
from engine.codes.bs8110 import factors as f
from engine.codes.bs8110.edition import DEFAULT_EDITION, PART_1_LABEL, BS8110Edition
from engine.codes.bs8110.flange_width import flange_width
from engine.codes.errors import DesignCodeError, UnknownEditionError, UnsupportedSettingError


def _parse_edition(edition: str | None) -> BS8110Edition:
    if edition is None:
        return DEFAULT_EDITION
    try:
        return BS8110Edition(edition)
    except ValueError:
        valid = ", ".join(repr(e.value) for e in BS8110Edition)
        raise UnknownEditionError(f"unknown BS 8110 edition {edition!r} (valid: {valid})") from None


class BS8110(DesignCode):
    """BS 8110-1 (ULS, edition per project setting) and BS 8110-2:1985 (SLS)."""

    def __init__(self, settings: CodeSettings | None = None) -> None:
        settings = settings or CodeSettings()
        if settings.combination_rule is not None:
            raise UnsupportedSettingError(
                "BS 8110 has one set of load combinations (Table 2.1); "
                f"combination_rule must be None, got {settings.combination_rule!r}"
            )
        self._edition = _parse_edition(settings.edition)

    @property
    def name(self) -> str:
        return "BS8110"

    @property
    def edition(self) -> str:
        return self._edition.value

    def clause(self, ref: str) -> str:
        """Part 1 clause text with the edition, e.g. "BS 8110-1:1997 + Amd 3 (2007) Table 2.2"."""
        return f"{PART_1_LABEL[self._edition]} {ref}"

    def gamma_m(self, purpose: GammaMPurpose, situation: DesignSituation = "persistent") -> float:
        if situation == "accidental":
            return f.GAMMA_M_ACCIDENTAL[purpose]
        if purpose is GammaMPurpose.STEEL:
            return f.GAMMA_M_PERSISTENT_STEEL[self._edition]
        return f.GAMMA_M_PERSISTENT_CONCRETE[purpose]

    def uls_combinations(self) -> tuple[LoadCombination, ...]:
        return (
            LoadCombination(
                name="ULS 1: dead + imposed",
                limit_state="ULS",
                clause=self.clause(f.ULS_TABLE),
                factors={"dead": f.ULS_DI_DEAD, "imposed": f.ULS_DI_IMPOSED},
            ),
            LoadCombination(
                name="ULS 2: dead + wind",
                limit_state="ULS",
                clause=self.clause(f.ULS_TABLE),
                factors={"dead": f.ULS_DW_DEAD, "wind": f.ULS_DW_WIND},
            ),
            LoadCombination(
                name="ULS 3: dead + wind + imposed",
                limit_state="ULS",
                clause=self.clause(f.ULS_TABLE),
                factors={
                    "dead": f.ULS_DWI_DEAD,
                    "imposed": f.ULS_DWI_IMPOSED,
                    "wind": f.ULS_DWI_WIND,
                },
            ),
        )

    def sls_combinations(self) -> tuple[LoadCombination, ...]:
        return (
            LoadCombination(
                name="SLS 1: dead + imposed",
                limit_state="SLS",
                clause=f.SLS_CLAUSE,
                factors={"dead": f.SLS_DI_DEAD, "imposed": f.SLS_DI_IMPOSED},
            ),
            LoadCombination(
                name="SLS 2: dead + wind",
                limit_state="SLS",
                clause=f.SLS_CLAUSE,
                factors={"dead": f.SLS_DW_DEAD, "wind": f.SLS_DW_WIND},
            ),
            LoadCombination(
                name="SLS 3: dead + wind + imposed",
                limit_state="SLS",
                clause=f.SLS_CLAUSE,
                factors={
                    "dead": f.SLS_DWI_DEAD,
                    "imposed": f.SLS_DWI_IMPOSED,
                    "wind": f.SLS_DWI_WIND,
                },
            ),
        )

    def beam_load_arrangements(self, span_count: int) -> tuple[LoadArrangement, ...]:
        """Cl. 3.2.1.2.2: all spans loaded, and alternate spans loaded (both ways round)."""
        require_span_count(span_count)
        patterns = [("all spans loaded", all_spans(span_count))]
        if span_count > 1:
            for first in (0, 1):
                loaded = alternate_spans(span_count, first)
                patterns.append((f"alternate {loaded_label(loaded)}", loaded))
        return tuple(
            LoadArrangement.from_loaded_spans(
                name=name,
                clause=self.clause(f.PATTERN_CLAUSE),
                loaded=loaded,
                dead=f.ULS_DI_DEAD,
                imposed=f.ULS_DI_IMPOSED,
                dead_on_unloaded=f.ULS_DI_DEAD.beneficial,  # minimum design load 1.0Gk
            )
            for name, loaded in patterns
        )

    def analysis_clauses(self) -> AnalysisClauses:
        return AnalysisClauses(
            elastic_analysis=self.clause(f.ELASTIC_ANALYSIS_CLAUSE),
            redistribution=self.clause(f.REDISTRIBUTION_CLAUSE),
            column_loads=self.clause(f.COLUMN_LOADS_CLAUSE),
            column_moments=self.clause(f.COLUMN_MOMENTS_CLAUSE),
            column_end_restraint=self.clause(f.COLUMN_END_RESTRAINT_CLAUSE),
        )

    def column_stress_block(
        self, concrete_strength_MPa: float, steel_strength_MPa: float
    ) -> StressBlock:
        """0.45 fcu over 0.9x, εcu 0.0035, Es 200 kN/mm², fyd = fy/γms; no pivot."""
        if min(concrete_strength_MPa, steel_strength_MPa) <= 0:
            raise DesignCodeError("fcu and fy must be > 0")
        return StressBlock(
            concrete_stress_MPa=f.STRESS_BLOCK_STRESS_RATIO * concrete_strength_MPa,
            depth_ratio=f.STRESS_BLOCK_DEPTH_RATIO,
            ultimate_strain=f.CONCRETE_ULTIMATE_STRAIN,
            es_MPa=f.ES_MPa,
            fyd_MPa=steel_strength_MPa / self.gamma_m(GammaMPurpose.STEEL),
            pivot_strain=None,
            clause=self.clause(f.COLUMN_SECTION_CLAUSE),
        )

    def bond_lengths(self, bond: BondInput) -> BondLengths:
        from engine.codes.bs8110.bond import bond_lengths  # bond imports this module

        return bond_lengths(bond, self)

    def beam_side_bars(self, b_mm: float, h_mm: float, fy_MPa: float) -> SideBarRule | None:
        if h_mm <= f.SIDE_BARS_MIN_DEPTH_mm:
            return None
        b = min(b_mm, f.SIDE_BARS_MAX_BREADTH_mm)
        sb = f.SIDE_BARS_MAX_SPACING_mm
        return SideBarRule(
            self.clause(f.SIDE_BARS_CLAUSE),
            f.SIDE_BARS_ZONE_RATIO * h_mm,
            sb,
            math.sqrt(sb * b / fy_MPa),
            f"cl. 3.12.5.4: φ ≥ √(sb b / fy) = √({sb:g} × {b:g} / {fy_MPa:g}), sb ≤ {sb:g}",
        )

    def simplified_curtailment(self, kind: MemberKind) -> CurtailmentRules:
        values = f.CURTAILMENT[kind]
        return CurtailmentRules(
            self.clause(f.CURTAILMENT_CLAUSE[kind]),
            *values[:4],
            f.CURTAILMENT_MIN_BAR_RATIO,
            *values[4:],
            f.END_ANCHORAGE_BAR_RATIO,
            f.CURTAILMENT_EQUAL_SPAN_TOLERANCE,
        )

    def column_minimum_eccentricity(self, depth_mm: float) -> MinimumEccentricity:
        """emin = 0.05 h ≤ 20 mm (cl. 3.8.2.4)."""
        if depth_mm <= 0:
            raise DesignCodeError("column depth must be > 0")
        ratio, cap = f.COLUMN_EMIN_DEPTH_RATIO, f.COLUMN_EMIN_MAX_mm
        return MinimumEccentricity(
            e_mm=min(ratio * depth_mm, cap),
            formula=f"emin = min({format_number(ratio)} × {format_number(depth_mm)}, {cap:g})",
            clause=self.clause(f.COLUMN_EMIN_CLAUSE),
        )

    def beam_flange_width(self, flange: FlangeWidthInput) -> FlangeWidth:
        return flange_width(flange, self.clause("cl. 3.4.1.5"))

    def imposed_reduction(self, floors: int) -> ImposedReduction:
        require_floors(floors)
        reduction = next(
            (r for upto, r in f.IMPOSED_REDUCTION_ROWS if floors <= upto),
            f.IMPOSED_REDUCTION_OVER_10,
        )
        factor = 1.0 - reduction
        percent = format_number(reduction * 100)
        return ImposedReduction(
            floors=floors,
            factor=factor,
            clause=f.IMPOSED_REDUCTION_CLAUSE,
            formula="factor = 1 - reduction for n floors carried",
            substituted=f"n = {floors}: 1 - {percent} % = {format_number(factor)}",
            note=f.IMPOSED_REDUCTION_NOTE,
        )

    @property
    def concrete_unit_weight_kN_per_m3(self) -> float:
        return f.CONCRETE_UNIT_WEIGHT_kN_per_m3
