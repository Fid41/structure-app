"""EC2 implementation of the `DesignCode` interface (EN 1990 combinations, STR / Set B).

Variable actions take a beneficial factor of 0 (omitted where favourable).
Accompanying variable actions carry γQ·ψ0 at ULS.
"""

from collections.abc import Mapping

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
    LimitState,
    LoadArrangement,
    LoadCombination,
    LoadFactor,
    LoadType,
    MemberKind,
    MinimumEccentricity,
    SideBarRule,
    StressBlock,
    adjacent_spans,
    all_spans,
    alternate_spans,
    loaded_label,
    require_floors,
    require_span_count,
)
from engine.codes.ec2 import factors as f
from engine.codes.ec2.flange_width import flange_width
from engine.codes.ec2.settings import (
    DEFAULT_COMBINATION_RULE,
    DEFAULT_NATIONAL_ANNEX,
    EN_1990_LABEL,
    EN_1991_1_1_LABEL,
    EN_1992_LABEL,
    CombinationRule,
    EC2NationalAnnex,
)
from engine.codes.errors import (
    DesignCodeError,
    UnknownCombinationRuleError,
    UnknownEditionError,
)


def _valid(options: type[EC2NationalAnnex] | type[CombinationRule]) -> str:
    return ", ".join(repr(o.value) for o in options)


def _parse_national_annex(value: str | None) -> EC2NationalAnnex:
    if value is None:
        return DEFAULT_NATIONAL_ANNEX
    try:
        return EC2NationalAnnex(value)
    except ValueError:
        raise UnknownEditionError(
            f"unknown EC2 National Annex {value!r} (valid: {_valid(EC2NationalAnnex)})"
        ) from None


def _parse_rule(value: str | None) -> CombinationRule:
    if value is None:
        return DEFAULT_COMBINATION_RULE
    try:
        return CombinationRule(value)
    except ValueError:
        raise UnknownCombinationRuleError(
            f"unknown EC2 combination rule {value!r} (valid: {_valid(CombinationRule)})"
        ) from None


def _variable(
    gamma: float | None = None, psi: float | None = None, psi_label: str | None = None
) -> LoadFactor:
    """A variable action: γQ·ψ where unfavourable, 0 where favourable.

    A missing part counts as 1.
    """
    return LoadFactor.from_parts(
        gamma=gamma,
        gamma_label=None if gamma is None else "γQ",
        psi=psi,
        psi_label=psi_label,
        beneficial=0.0,  # EN 1990 Table A1.2(B): favourable variable action, γQ = 0
    )


def _permanent(gamma_sup: float, gamma_inf: float, xi: float | None = None) -> LoadFactor:
    """A permanent action: γG,sup (times ξ for Expr. 6.10b) unfavourable, γG,inf favourable."""
    return LoadFactor.from_parts(
        gamma=gamma_sup,
        gamma_label="γG,sup",
        psi=xi,
        psi_label=None if xi is None else "ξ",
        beneficial=gamma_inf,
    )


class EC2(DesignCode):
    """EN 1992-1-1 with EN 1990 combinations, values per the chosen National Annex."""

    def __init__(self, settings: CodeSettings | None = None) -> None:
        settings = settings or CodeSettings()
        self._na = _parse_national_annex(settings.edition)
        self._rule = _parse_rule(settings.combination_rule)
        self._v = f.VALUES[self._na]

    @property
    def name(self) -> str:
        return "EC2"

    @property
    def edition(self) -> str:
        """The National Annex in use."""
        return self._na.value

    @property
    def combination_rule(self) -> str:
        return self._rule.value

    @property
    def alpha_cc(self) -> float:
        """αcc for compression in flexure and axial load (EN 1992-1-1 cl. 3.1.6(1)P)."""
        return self._v.alpha_cc

    def clause_en1990(self, ref: str) -> str:
        """EN 1990 clause text with the NA, e.g. "BS EN 1990:2002 + UK NA Expr. (6.10)"."""
        return f"{EN_1990_LABEL[self._na]} {ref}"

    def clause_en1992(self, ref: str) -> str:
        """EN 1992-1-1 clause text with the NA, e.g. "BS EN 1992-1-1:2004 + UK NA cl. 3.1.6(1)P"."""
        return f"{EN_1992_LABEL[self._na]} {ref}"

    def bond_lengths(self, bond: BondInput) -> BondLengths:
        from engine.codes.ec2.bond import bond_lengths  # bond imports this module

        return bond_lengths(bond, self)

    def beam_side_bars(self, b_mm: float, h_mm: float, fy_MPa: float) -> SideBarRule | None:
        # VERIFY: EN 1992-1-1 cl. 7.3.3 / 9.2.4 surface (skin) reinforcement of beams 1 m deep
        # or more; not transcribed, so it is not detailed: a warning only (founder).
        if h_mm < f.SURFACE_REINFORCEMENT_MIN_DEPTH_mm:
            return None
        return SideBarRule(
            f.SURFACE_REINFORCEMENT_CLAUSE, 0.0, 0.0, 0.0, "",
            warning="surface reinforcement needed (cl. 7.3.3/9.2.4), not detailed",
        )  # fmt: skip

    def simplified_curtailment(self, kind: MemberKind) -> CurtailmentRules:
        values = f.CURTAILMENT[kind]
        return CurtailmentRules(
            f.CURTAILMENT_CLAUSE[kind],
            *values[:4],
            f.CURTAILMENT_MIN_BAR_RATIO,
            *values[4:],
            f.END_ANCHORAGE_BAR_RATIO,
            f.CURTAILMENT_EQUAL_SPAN_TOLERANCE,
        )

    def column_minimum_eccentricity(self, depth_mm: float) -> MinimumEccentricity:
        """e0 = max(h/30, 20 mm) (cl. 6.1(4))."""
        if depth_mm <= 0:
            raise DesignCodeError("column depth must be > 0")
        divisor, floor = f.COLUMN_E0_DEPTH_DIVISOR, f.COLUMN_E0_MIN_mm
        return MinimumEccentricity(
            e_mm=max(depth_mm / divisor, floor),
            formula=f"e0 = max({format_number(depth_mm)} / {divisor:g}, {floor:g})",
            clause=self.clause_en1992(f.COLUMN_E0_CLAUSE),
        )

    def column_stress_block(
        self, concrete_strength_MPa: float, steel_strength_MPa: float
    ) -> StressBlock:
        """η αcc fck/γc over λx, εcu3, Es, fyd = fyk/γs; a section wholly in compression
        pivots about εc2 (cl. 6.1(5)). fck ≤ 50 MPa only."""
        if min(concrete_strength_MPa, steel_strength_MPa) <= 0:
            raise DesignCodeError("fck and fyk must be > 0")
        if concrete_strength_MPa > f.FCK_MAX_MPa:
            raise DesignCodeError(
                f"fck {concrete_strength_MPa:g} MPa is above C50/60: the stress block values"
                " for higher grades are not implemented yet"
            )
        concrete = GammaMPurpose.CONCRETE_FLEXURE_AXIAL
        return StressBlock(
            concrete_stress_MPa=f.STRESS_BLOCK_STRENGTH_FACTOR
            * self.alpha_cc
            * concrete_strength_MPa
            / self.gamma_m(concrete),
            depth_ratio=f.STRESS_BLOCK_DEPTH_FACTOR,
            ultimate_strain=f.CONCRETE_ULTIMATE_STRAIN,
            es_MPa=f.ES_MPa,
            fyd_MPa=steel_strength_MPa / self.gamma_m(GammaMPurpose.STEEL),
            pivot_strain=f.CONCRETE_PIVOT_STRAIN,
            clause=self.clause_en1992(f.COLUMN_SECTION_CLAUSE),
        )

    def gamma_m(self, purpose: GammaMPurpose, situation: DesignSituation = "persistent") -> float:
        # EC2 uses γc for every concrete purpose (founder decision, unit 1.3).
        accidental = situation == "accidental"
        if purpose is GammaMPurpose.STEEL:
            return self._v.gamma_s_accidental if accidental else self._v.gamma_s
        return self._v.gamma_c_accidental if accidental else self._v.gamma_c

    def _combo(
        self, name: str, limit_state: LimitState, expr: str, factors: Mapping[LoadType, LoadFactor]
    ) -> LoadCombination:
        table = f.TABLE_A1_2B if limit_state == "ULS" else f.TABLE_A1_1
        return LoadCombination(
            name=f"{limit_state} {name}",
            limit_state=limit_state,
            clause=self.clause_en1990(f"Expr. ({expr}), {table}"),
            factors=factors,
        )

    def _uls_set(self, expr: str, dead: LoadFactor) -> tuple[LoadCombination, ...]:
        """Expr. (6.10) or (6.10b): each variable action leading in turn."""
        v = self._v
        lead = _variable(v.gamma_q)
        acc_q = _variable(v.gamma_q, v.psi_imposed.psi0, "ψ0")
        acc_w = _variable(v.gamma_q, v.psi_wind.psi0, "ψ0")
        return (
            self._combo(f"{expr}: dead + imposed", "ULS", expr, {"dead": dead, "imposed": lead}),
            self._combo(f"{expr}: dead + wind", "ULS", expr, {"dead": dead, "wind": lead}),
            self._combo(
                f"{expr}: dead + imposed (leading) + wind",
                "ULS",
                expr,
                {"dead": dead, "imposed": lead, "wind": acc_w},
            ),
            self._combo(
                f"{expr}: dead + wind (leading) + imposed",
                "ULS",
                expr,
                {"dead": dead, "wind": lead, "imposed": acc_q},
            ),
        )

    def _uls_6_10a(self) -> tuple[LoadCombination, ...]:
        """Expr. (6.10a): every variable action at γQ·ψ0."""
        v = self._v
        dead = _permanent(v.gamma_g_sup, v.gamma_g_inf)
        acc_q = _variable(v.gamma_q, v.psi_imposed.psi0, "ψ0")
        acc_w = _variable(v.gamma_q, v.psi_wind.psi0, "ψ0")
        return (
            self._combo("6.10a: dead + imposed", "ULS", "6.10a", {"dead": dead, "imposed": acc_q}),
            self._combo("6.10a: dead + wind", "ULS", "6.10a", {"dead": dead, "wind": acc_w}),
            self._combo(
                "6.10a: dead + imposed + wind",
                "ULS",
                "6.10a",
                {"dead": dead, "imposed": acc_q, "wind": acc_w},
            ),
        )

    # VERIFY: expression numbers (6.10), (6.10a), (6.10b) against EN 1990:2002 cl. 6.4.3.2.
    def uls_combinations(self) -> tuple[LoadCombination, ...]:
        v = self._v
        if self._rule is CombinationRule.EXPR_6_10:
            return self._uls_set("6.10", _permanent(v.gamma_g_sup, v.gamma_g_inf))
        return self._uls_6_10a() + self._uls_set(
            "6.10b", _permanent(v.gamma_g_sup, v.gamma_g_inf, xi=v.xi)
        )

    # VERIFY: expression numbers (6.14b) characteristic, (6.15b) frequent, (6.16b)
    # quasi-permanent against EN 1990:2002 cl. 6.5.3.
    def sls_combinations(self) -> tuple[LoadCombination, ...]:
        q, w = self._v.psi_imposed, self._v.psi_wind
        dead = LoadFactor(1.0, 1.0)  # EN 1990 Expr. (6.14b)-(6.16b): permanent actions at 1.0
        one = _variable()  # EN 1990 Expr. (6.14b): leading variable action at 1.0
        return (
            self._combo(
                "characteristic: dead + imposed (leading) + wind",
                "SLS",
                "6.14b",
                {"dead": dead, "imposed": one, "wind": _variable(psi=w.psi0, psi_label="ψ0")},
            ),
            self._combo(
                "characteristic: dead + wind (leading) + imposed",
                "SLS",
                "6.14b",
                {"dead": dead, "wind": one, "imposed": _variable(psi=q.psi0, psi_label="ψ0")},
            ),
            self._combo(
                "frequent: dead + imposed (leading) + wind",
                "SLS",
                "6.15b",
                {
                    "dead": dead,
                    "imposed": _variable(psi=q.psi1, psi_label="ψ1"),
                    "wind": _variable(psi=w.psi2, psi_label="ψ2"),
                },
            ),
            self._combo(
                "frequent: dead + wind (leading) + imposed",
                "SLS",
                "6.15b",
                {
                    "dead": dead,
                    "wind": _variable(psi=w.psi1, psi_label="ψ1"),
                    "imposed": _variable(psi=q.psi2, psi_label="ψ2"),
                },
            ),
            self._combo(
                "quasi-permanent: dead + imposed + wind",
                "SLS",
                "6.16b",
                {
                    "dead": dead,
                    "imposed": _variable(psi=q.psi2, psi_label="ψ2"),
                    "wind": _variable(psi=w.psi2, psi_label="ψ2"),
                },
            ),
        )

    def _gravity_factors(self) -> tuple[tuple[str, LoadFactor, LoadFactor], ...]:
        """(expression, dead, imposed) for each ULS dead + imposed combination in use."""
        v = self._v
        if self._rule is CombinationRule.EXPR_6_10:
            return (("6.10", _permanent(v.gamma_g_sup, v.gamma_g_inf), _variable(v.gamma_q)),)
        return (
            (
                "6.10a",
                _permanent(v.gamma_g_sup, v.gamma_g_inf),
                _variable(v.gamma_q, v.psi_imposed.psi0, "ψ0"),
            ),
            ("6.10b", _permanent(v.gamma_g_sup, v.gamma_g_inf, xi=v.xi), _variable(v.gamma_q)),
        )

    def _span_patterns(self, span_count: int) -> list[tuple[str, tuple[bool, ...]]]:
        """Cl. 5.1.3(1)P: UK NA all + alternate; CEN alternate + adjacent pairs."""
        candidates: list[tuple[str, tuple[bool, ...]]] = []
        if self._na is EC2NationalAnnex.UK_NA:
            candidates.append(("all spans loaded", all_spans(span_count)))
        for first in (0, 1):
            loaded = alternate_spans(span_count, first)
            candidates.append((f"alternate {loaded_label(loaded)}", loaded))
        if self._na is EC2NationalAnnex.CEN:
            for left in range(span_count - 1):
                loaded = adjacent_spans(span_count, left)
                candidates.append((f"adjacent {loaded_label(loaded)}", loaded))
        # Short beams repeat patterns (one span: alternate = all; two spans: adjacent = all).
        patterns: list[tuple[str, tuple[bool, ...]]] = []
        for name, loaded in candidates:
            if any(loaded) and loaded not in (seen for _, seen in patterns):
                patterns.append(("all spans loaded" if all(loaded) else name, loaded))
        return patterns

    def beam_load_arrangements(self, span_count: int) -> tuple[LoadArrangement, ...]:
        require_span_count(span_count)
        return tuple(
            LoadArrangement.from_loaded_spans(
                name=f"{expr}: {name}",
                clause=self.clause_en1992(f"{f.CL_5_1_3}, with EN 1990 Expr. ({expr})"),
                loaded=loaded,
                dead=dead,
                imposed=imposed,
                dead_on_unloaded=dead.adverse,  # γG,sup on every span (see factors.py)
            )
            for expr, dead, imposed in self._gravity_factors()
            for name, loaded in self._span_patterns(span_count)
        )

    def analysis_clauses(self) -> AnalysisClauses:
        return AnalysisClauses(
            elastic_analysis=self.clause_en1992(f.CL_5_4),
            redistribution=self.clause_en1992(f.CL_5_5),
            column_loads=f.COLUMN_LOADS_PRACTICE,
            column_moments=f.COLUMN_MOMENTS_PRACTICE,
            column_end_restraint=self.clause_en1992(f.COLUMN_END_RESTRAINT_CLAUSE),
        )

    def clause_en1991_1_1(self, ref: str) -> str:
        """EN 1991-1-1 clause text with the National Annex."""
        return f"{EN_1991_1_1_LABEL[self._na]} {ref}"

    def beam_flange_width(self, flange: FlangeWidthInput) -> FlangeWidth:
        return flange_width(flange, self.clause_en1992("cl. 5.3.2.1"))

    def imposed_reduction(self, floors: int) -> ImposedReduction:
        require_floors(floors)
        n = format_number(floors)
        if self._na is EC2NationalAnnex.UK_NA:
            clause = self.clause_en1991_1_1(f.CL_6_3_1_2_11_UK)
            formula = "αn = 1.1 - n/10 (n ≤ 5); 0.6 (5 < n ≤ 10); 0.5 (n > 10)"
            if floors <= f.ALPHA_N_UK_LINEAR_UP_TO:
                alpha = f.ALPHA_N_UK_INTERCEPT - floors * f.ALPHA_N_UK_PER_STOREY
                substituted = f"αn = 1.1 - {n}/10 = {format_number(alpha)}"
            else:
                middle = floors <= f.ALPHA_N_UK_MIDDLE_UP_TO
                alpha = f.ALPHA_N_UK_MIDDLE if middle else f.ALPHA_N_UK_ABOVE
                substituted = f"n = {n}: αn = {format_number(alpha)}"
        else:
            clause = self.clause_en1991_1_1(f.CL_6_3_1_2_11)
            formula = "αn = (2 + (n - 2)ψ0)/n (n > 2); 1.0 (n ≤ 2)"
            psi0 = self._v.psi_imposed.psi0
            if floors <= f.ALPHA_N_MIN_STOREYS_CEN:
                alpha = 1.0
                substituted = f"n = {n} ≤ 2: αn = 1"
            else:
                alpha = (2 + (floors - 2) * psi0) / floors
                substituted = (
                    f"αn = (2 + ({n} - 2) × {format_number(psi0)})/{n} = {format_number(alpha)}"
                )
        return ImposedReduction(
            floors=floors,
            factor=alpha,
            clause=clause,
            formula=formula,
            substituted=substituted,
            note=f.IMPOSED_REDUCTION_NOTE,
        )

    @property
    def concrete_unit_weight_kN_per_m3(self) -> float:
        return f.CONCRETE_UNIT_WEIGHT_kN_per_m3
