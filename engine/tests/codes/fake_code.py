"""A test-only DesignCode.

Every number here is a placeholder chosen for the tests. None comes from BS 8110,
EC2 or any other code document. Never use FakeCode for design.
"""

from engine.codes import (
    AnalysisClauses,
    CodeSettings,
    DesignCode,
    DesignSituation,
    GammaMPurpose,
    ImposedReduction,
    LoadArrangement,
    LoadCombination,
    LoadFactor,
    UnknownEditionError,
    UnsupportedSettingError,
)
from engine.codes.base import (
    BondInput,
    BondLengths,
    CurtailmentRules,
    FlangeWidth,
    FlangeWidthInput,
    MemberKind,
    MinimumEccentricity,
    SideBarRule,
    StressBlock,
    require_floors,
    require_span_count,
)


class FakeCode(DesignCode):
    def __init__(self, settings: CodeSettings | None = None) -> None:
        settings = settings or CodeSettings()
        if settings.edition not in (None, "FAKE-1"):
            raise UnknownEditionError(f"unknown fake edition {settings.edition!r}")
        if settings.combination_rule is not None:
            raise UnsupportedSettingError("FakeCode has no combination rules")

    @property
    def name(self) -> str:
        return "FAKE"

    @property
    def edition(self) -> str:
        return "FAKE-1"

    def gamma_m(self, purpose: GammaMPurpose, situation: DesignSituation = "persistent") -> float:
        # Placeholders, not code values.
        if purpose is GammaMPurpose.STEEL:
            return 1.0
        return 2.0 if situation == "persistent" else 1.5

    def uls_combinations(self) -> tuple[LoadCombination, ...]:
        return (
            LoadCombination(
                name="FAKE-ULS-1",
                limit_state="ULS",
                clause="Fake code cl. 1",
                factors={"dead": LoadFactor(2.0, 1.0), "imposed": LoadFactor(3.0, 0.0)},
            ),
            LoadCombination(
                name="FAKE-ULS-2",
                limit_state="ULS",
                clause="Fake code cl. 2",
                factors={
                    "dead": LoadFactor(2.0, 1.0),
                    "imposed": LoadFactor(2.0, 0.0),
                    "wind": LoadFactor(2.0, 0.0),
                },
            ),
        )

    def sls_combinations(self) -> tuple[LoadCombination, ...]:
        return (
            LoadCombination(
                name="FAKE-SLS-1",
                limit_state="SLS",
                clause="Fake code cl. 3",
                factors={"dead": LoadFactor(1.0, 1.0), "imposed": LoadFactor(1.0, 0.0)},
            ),
        )

    def beam_load_arrangements(self, span_count: int) -> tuple[LoadArrangement, ...]:
        require_span_count(span_count)
        # Placeholders, not code values: every span loaded.
        return (
            LoadArrangement(
                name="FAKE all spans",
                clause="Fake code cl. 4",
                dead_factors=(2.0,) * span_count,
                imposed_factors=(3.0,) * span_count,
            ),
        )

    def analysis_clauses(self) -> AnalysisClauses:
        return AnalysisClauses(
            elastic_analysis="Fake code cl. 5",
            redistribution="Fake code cl. 6",
            column_loads="Fake code cl. 7",
            column_moments="Fake code cl. 8",
            column_end_restraint="Fake code cl. 9",
        )

    def beam_flange_width(self, flange: FlangeWidthInput) -> FlangeWidth:
        return FlangeWidth(flange.bw_mm + sum(flange.outstands_mm), ())  # fake: actual width

    def imposed_reduction(self, floors: int) -> ImposedReduction:
        require_floors(floors)
        return ImposedReduction(
            floors=floors,
            factor=1.0,
            clause="Fake code cl. 8",
            formula="factor = 1",
            substituted="factor = 1",
            note="Fake note",
        )

    @property
    def concrete_unit_weight_kN_per_m3(self) -> float:
        return 20.0  # placeholder, not a code value

    def column_stress_block(
        self, concrete_strength_MPa: float, steel_strength_MPa: float
    ) -> StressBlock:
        # Placeholders, not code values.
        return StressBlock(
            concrete_stress_MPa=0.5 * concrete_strength_MPa,
            depth_ratio=1.0,
            ultimate_strain=0.003,
            es_MPa=200_000.0,
            fyd_MPa=steel_strength_MPa,
            pivot_strain=None,
            clause="Fake code cl. 6",
        )

    def bond_lengths(self, bond: BondInput) -> BondLengths:
        # Placeholders, not code values.
        d = bond.bar_mm
        return BondLengths(40 * d, 30 * d, 50 * d, 40 * d, 4 * d, ())

    def beam_side_bars(self, b_mm: float, h_mm: float, fy_MPa: float) -> SideBarRule | None:
        return None

    def simplified_curtailment(self, kind: MemberKind) -> CurtailmentRules:
        # Placeholders, not code values.
        return CurtailmentRules(
            "fake", 0.1, 0.2, 0.5, 0.2, 40, 0.1, 0.1, 0.3, 0.1, 0.5, 0.5, 0.5, 10, 0.1
        )

    def column_minimum_eccentricity(self, depth_mm: float) -> MinimumEccentricity:
        # Placeholder, not a code value.
        return MinimumEccentricity(0.1 * depth_mm, "e = 0.1 h", "Fake code cl. 7")
