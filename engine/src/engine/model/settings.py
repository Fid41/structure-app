"""Project settings (spec 08 §2, architecture-context.md §3).

Both codes' material values are kept, so switching the design code and back restores them.
The values a new project starts with are PRACTICE DEFAULTS (founder, unit 3.1), not code
values: the engineer edits them on the project setup screen.

Material and cover limits (unit 3.3, founder): what the designers accept (BS 8110 fy 250 or
460, EC2 fck ≤ 50, fyk 400-600) plus PRACTICE ranges, which are founder decisions and not
code values (fcu 20-50, fyv 250, 410 or 460, fck ≥ 16, fywk 400-600, Δcdev 0-15 mm, covers
15-100 mm). Each limit appears as minimum/maximum or enum in the OpenAPI schema, which the
setup screen reads; the engine stays the authority (422 with the message below).
"""

from typing import Annotated, Any, Literal, Self

from pydantic import AfterValidator, Field, model_validator

from engine.codes.base import CodeSettings
from engine.codes.bs8110.edition import (
    DEFAULT_EDITION,
    PART_1_LABEL,
    SHORT_LABEL,
    BS8110Edition,
)
from engine.codes.bs8110.factors import STEEL_CLASS_BY_FY
from engine.codes.bs8110.grades import MILD_STEEL_MAX_FY_MPa
from engine.codes.ec2.factors import FCK_MAX_MPa, FYK_MAX_MPa, FYK_MIN_MPa
from engine.codes.ec2.settings import (
    DEFAULT_COMBINATION_RULE,
    DEFAULT_NATIONAL_ANNEX,
    EN_1992_LABEL,
    CombinationRule,
    EC2NationalAnnex,
)
from engine.codes.ec2.settings import SHORT_LABEL as EC2_SHORT_LABEL
from engine.detailing.bars import BAR_DIAMETERS_MM, DEFAULT_BAR_MARK, BarMark
from engine.detailing.slab_bars import SLAB_BAR_OPTIONS_MM
from engine.model.base import Finite, Frozen, Positive, Text, WholeMm
from engine.model.elements import MAX_LINK_LEGS

DesignCodeName = Literal["BS8110", "EC2"]
BS8110Exposure = Literal["mild", "moderate", "severe", "very_severe", "most_severe"]
# EN 1992-1-1 Table 4.1 exposure classes. Stored only; EC2 durability is not automated.
EC2ExposureClass = Literal[
    "X0",
    "XC1",
    "XC2",
    "XC3",
    "XC4",
    "XD1",
    "XD2",
    "XD3",
    "XS1",
    "XS2",
    "XS3",
    "XF1",
    "XF2",
    "XF3",
    "XF4",
    "XA1",
    "XA2",
    "XA3",
]
# One display unit system in v1: forces kN, lengths m (plan) and mm (sections).
DisplayUnits = Literal["kN_m_mm"]
# Unit for plan lengths typed and shown in the grid and storey tables (founder, unit 3.4).
# Storage stays mm; levels are always shown in m.
LengthUnit = Literal["mm", "m"]


def _in_range(name: str, low: float, high: float, unit: str, basis: str) -> AfterValidator:
    """Reject values outside [low, high] with a message naming the limit and its basis."""

    def check(value: float) -> float:
        if not low <= value <= high:
            limit = f"{low:g} to {high:g} {unit} ({basis})"
            raise ValueError(f"{name} must be {limit}, got {value:g}")
        return value

    return AfterValidator(check)


def _one_of(name: str, values: tuple[float, ...], unit: str, basis: str) -> AfterValidator:
    """Reject values other than `values`."""

    def check(value: float) -> float:
        if value not in values:
            texts = [f"{v:g}" for v in values]
            allowed = ", ".join(texts[:-1]) + f" or {texts[-1]}" if len(texts) > 1 else texts[0]
            raise ValueError(f"{name} must be {allowed} {unit} ({basis}), got {value:g}")
        return value

    return AfterValidator(check)


def _schema_range(low: float, high: float) -> Any:
    """The limits as JSON schema minimum/maximum, read by the setup screen."""
    return Field(allow_inf_nan=False, json_schema_extra={"minimum": low, "maximum": high})


def _schema_enum(values: tuple[float, ...]) -> Any:
    return Field(allow_inf_nan=False, json_schema_extra={"enum": list(values)})


# Practice ranges (founder, unit 3.3; decisions log), not code values.
COVER_MIN_mm = 15.0
COVER_MAX_mm = 100.0
FCU_MIN_MPa = 20.0
FCU_MAX_MPa = 50.0
FCK_MIN_MPa = 16.0
DELTA_C_DEV_MIN_mm = 0.0
DELTA_C_DEV_MAX_mm = 15.0
PRACTICE = "practice range"

# BS 8110 steel strengths the detailing tables cover (Table 3.25 / 3.28; fy 500 open).
# Links use the same two grades (practice, founder).
BS8110_FY_VALUES_MPa = tuple(sorted(STEEL_CLASS_BY_FY))

N_MM2 = "N/mm²"
Cover = Annotated[
    float,
    _schema_range(COVER_MIN_mm, COVER_MAX_mm),
    _in_range("cover", COVER_MIN_mm, COVER_MAX_mm, "mm", PRACTICE),
]
Fcu = Annotated[
    float,
    _schema_range(FCU_MIN_MPa, FCU_MAX_MPa),
    _in_range("fcu", FCU_MIN_MPa, FCU_MAX_MPa, N_MM2, PRACTICE),
]
Fy = Annotated[
    float,
    _schema_enum(BS8110_FY_VALUES_MPa),
    _one_of("fy", BS8110_FY_VALUES_MPa, N_MM2, "BS 8110 Table 3.25 / 3.28"),
]
Fyv = Annotated[
    float,
    _schema_enum(BS8110_FY_VALUES_MPa),
    _one_of("fyv", BS8110_FY_VALUES_MPa, N_MM2, PRACTICE),
]
# fck above 50: the stress block changes (not implemented); below 16: practice.
Fck = Annotated[
    float,
    _schema_range(FCK_MIN_MPa, FCK_MAX_MPa),
    _in_range("fck", FCK_MIN_MPa, FCK_MAX_MPa, N_MM2, "practice minimum, C50/60 maximum"),
]
Fyk = Annotated[
    float,
    _schema_range(FYK_MIN_MPa, FYK_MAX_MPa),
    _in_range("fyk", FYK_MIN_MPa, FYK_MAX_MPa, N_MM2, "EN 1992-1-1 Annex C"),
]
Fywk = Annotated[
    float,
    _schema_range(FYK_MIN_MPa, FYK_MAX_MPa),
    _in_range("fywk", FYK_MIN_MPa, FYK_MAX_MPa, N_MM2, PRACTICE),
]
DeltaCDev = Annotated[
    float,
    _schema_range(DELTA_C_DEV_MIN_mm, DELTA_C_DEV_MAX_mm),
    _in_range("Δcdev", DELTA_C_DEV_MIN_mm, DELTA_C_DEV_MAX_mm, "mm", PRACTICE),
]


class BS8110Settings(Frozen):
    """BS 8110 edition and materials. Practice defaults: C30, fy 460, fyv 460, mild."""

    edition: BS8110Edition = DEFAULT_EDITION
    fcu_MPa: Fcu = 30.0
    fy_MPa: Fy = 460.0
    fyv_MPa: Fyv = 460.0
    exposure: BS8110Exposure = "mild"


class EC2Settings(Frozen):
    """EC2 National Annex, combination rule and materials.

    Practice defaults: C30/37, fyk 500, fywk 500, Δcdev 10 mm, XC1.
    """

    national_annex: EC2NationalAnnex = DEFAULT_NATIONAL_ANNEX
    combination_rule: CombinationRule = DEFAULT_COMBINATION_RULE
    fck_MPa: Fck = 30.0
    fyk_MPa: Fyk = 500.0
    fywk_MPa: Fywk = 500.0
    delta_c_dev_mm: DeltaCDev = 10.0
    exposure_class: EC2ExposureClass = "XC1"


class Covers(Frozen):
    """Nominal cover by element type. Practice defaults, checked by each designer."""

    slab_mm: Cover = 25.0
    beam_mm: Cover = 30.0
    column_mm: Cover = 40.0
    wall_mm: Cover = 30.0
    foundation_mm: Cover = 50.0


class DefaultSizes(Frozen):
    """Sizes a newly placed element starts with (founder practice defaults, spec 10; editable
    in project setup later). Not part of the design basis: elements store their own sizes."""

    column_b_mm: WholeMm = 230.0
    column_h_mm: WholeMm = 230.0
    beam_b_mm: WholeMm = 230.0
    beam_h_mm: WholeMm = 450.0
    slab_thickness_mm: WholeMm = 150.0
    wall_thickness_mm: WholeMm = 200.0


# Link sizes offered for beams (practice range, not a code value)
LINK_DIAMETERS_MM = (6.0, 8.0, 10.0, 12.0, 16.0)
AGGREGATE_MIN_MM, AGGREGATE_MAX_MM = 10.0, 40.0  # practice range
LAYER_GAP_MIN_MM, LAYER_GAP_MAX_MM = 10.0, 60.0  # practice range (spacer bars)


class BeamDetailing(Frozen):
    """Beam detailing inputs for the building design (founder, spec 18; the quick beam form's
    defaults). Practice values, editable; part of the design basis."""

    link_diameter_mm: Annotated[
        float,
        _schema_enum(LINK_DIAMETERS_MM),
        _one_of("link size", LINK_DIAMETERS_MM, "mm", PRACTICE),
    ] = 10.0
    link_legs: Annotated[int, Field(ge=2, le=MAX_LINK_LEGS)] = 2
    aggregate_mm: Annotated[float, Field(ge=AGGREGATE_MIN_MM, le=AGGREGATE_MAX_MM)] = 20.0
    # bar size assumed for d before bars are chosen; d is recomputed with the bars chosen
    assumed_main_bar_mm: Annotated[
        float,
        _schema_enum(BAR_DIAMETERS_MM),
        _one_of("assumed main bar", BAR_DIAMETERS_MM, "mm", PRACTICE),
    ] = 20.0
    min_main_bar_mm: Annotated[
        float,
        _schema_enum(BAR_DIAMETERS_MM),
        _one_of("smallest main bar", BAR_DIAMETERS_MM, "mm", PRACTICE),
    ] = 12.0
    # bar selection and bar suggestions never pick a larger main bar (founder, spec 18)
    max_main_bar_mm: Annotated[
        float,
        _schema_enum(BAR_DIAMETERS_MM),
        _one_of("largest main bar", BAR_DIAMETERS_MM, "mm", PRACTICE),
    ] = 25.0
    # clear gap between two layers of tension bars, for d (founder, spec 18 step 4: spacer bar
    # practice); each code checks it against its minimum
    layer_gap_mm: Annotated[float, Field(ge=LAYER_GAP_MIN_MM, le=LAYER_GAP_MAX_MM)] = 25.0
    # EC2 Expr. (7.16) 7/l factor for spans over 7 m with partitions liable to damage
    supports_brittle_partitions: bool = True

    @model_validator(mode="after")
    def _bar_range(self) -> Self:
        if self.max_main_bar_mm < self.min_main_bar_mm:
            raise ValueError(
                f"largest main bar ({self.max_main_bar_mm:g} mm) must not be smaller than the "
                f"smallest ({self.min_main_bar_mm:g} mm)"
            )
        return self


_SLAB = SLAB_BAR_OPTIONS_MM


class SlabDetailing(Frozen):
    """Slab bar sizes for the building design (spec 19 step 3): Y10-Y16 by default, Y20 may
    be allowed (founder); practice values, editable; part of the design basis."""

    assumed_bar_mm: Annotated[
        float, _schema_enum(_SLAB), _one_of("assumed slab bar", _SLAB, "mm", PRACTICE)
    ] = 12.0
    min_bar_mm: Annotated[
        float, _schema_enum(_SLAB), _one_of("smallest slab bar", _SLAB, "mm", PRACTICE)
    ] = 10.0
    max_bar_mm: Annotated[
        float, _schema_enum(_SLAB), _one_of("largest slab bar", _SLAB, "mm", PRACTICE)
    ] = 16.0

    @model_validator(mode="after")
    def _bar_range(self) -> Self:
        if self.max_bar_mm < self.min_bar_mm:
            raise ValueError(
                f"largest slab bar ({self.max_bar_mm:g} mm) must not be smaller than the "
                f"smallest ({self.min_bar_mm:g} mm)"
            )
        return self

    def bar_sizes_mm(self) -> tuple[float, ...]:
        return tuple(d for d in SLAB_BAR_OPTIONS_MM if self.min_bar_mm <= d <= self.max_bar_mm)


# Column bars and links offered (spec 20 step 2a). The code minimum bar is 12 mm (BS 8110
# cl. 3.12.5.3, EC2 cl. 9.5.2(1)), a hard limit; link sizes are a practice range.
COLUMN_BAR_OPTIONS_MM = tuple(d for d in BAR_DIAMETERS_MM if d >= 12.0)
COLUMN_LINK_OPTIONS_MM = (6.0, 8.0, 10.0, 12.0)
CREEP_RATIO_MAX = 5.0  # practice range for φef (EC2); VERIFY


KICKER_MAX_MM = 300.0  # practice range of the column kicker (spec 25 step 2c)
BBS_WASTAGE_MAX_PERCENT = 15.0  # practice range of schedule wastage (spec 25 step 3, VERIFY)


class ColumnDetailing(Frozen):
    """Column detailing inputs for the building design (founder, spec 20 step 2): smallest bar
    Y16 and largest Y32 by default (practice), link size, maximum aggregate, and EC2 φef
    (default 2.0, VERIFY). Part of the design basis; a change marks the columns alone."""

    creep_ratio: Annotated[float, Field(ge=0.0, le=CREEP_RATIO_MAX)] = 2.0
    min_bar_mm: Annotated[
        float,
        _schema_enum(COLUMN_BAR_OPTIONS_MM),
        _one_of("smallest column bar", COLUMN_BAR_OPTIONS_MM, "mm", "code minimum 12 mm"),
    ] = 16.0
    max_bar_mm: Annotated[
        float,
        _schema_enum(COLUMN_BAR_OPTIONS_MM),
        _one_of("largest column bar", COLUMN_BAR_OPTIONS_MM, "mm", PRACTICE),
    ] = 32.0
    link_mm: Annotated[
        float,
        _schema_enum(COLUMN_LINK_OPTIONS_MM),
        _one_of("column link size", COLUMN_LINK_OPTIONS_MM, "mm", PRACTICE),
    ] = 8.0
    aggregate_mm: Annotated[float, Field(ge=AGGREGATE_MIN_MM, le=AGGREGATE_MAX_MM)] = 20.0
    # Kicker height for the bar bending schedule (spec 25 step 2c, practice, VERIFY): not part
    # of the design (`design_part`), so a change marks nothing.
    kicker_mm: Annotated[float, Field(ge=0.0, le=KICKER_MAX_MM)] = 75.0

    def design_part(self) -> dict[str, object]:
        """The fields the column design depends on (all but the kicker)."""
        return self.model_dump(mode="json", exclude={"kicker_mm"})

    @model_validator(mode="after")
    def _bar_range(self) -> Self:
        if self.max_bar_mm < self.min_bar_mm:
            raise ValueError(
                f"largest column bar ({self.max_bar_mm:g} mm) must not be smaller than the "
                f"smallest ({self.min_bar_mm:g} mm)"
            )
        return self


# Foundation bottom bars offered (spec 22 step 1a, practice range, founder).
FOUNDATION_BAR_OPTIONS_MM = (12.0, 16.0, 20.0, 25.0)
MIN_GAP_MAX_MM = 2000.0  # practice range for the pad gap warning


class FoundationDetailing(Frozen):
    """Foundation bar sizes for the building design (spec 22, founder): Y12 to Y25 by
    default (practice). Part of the design basis; a change marks the foundations alone."""

    min_bar_mm: Annotated[
        float,
        _schema_enum(FOUNDATION_BAR_OPTIONS_MM),
        _one_of("smallest foundation bar", FOUNDATION_BAR_OPTIONS_MM, "mm", PRACTICE),
    ] = 12.0
    max_bar_mm: Annotated[
        float,
        _schema_enum(FOUNDATION_BAR_OPTIONS_MM),
        _one_of("largest foundation bar", FOUNDATION_BAR_OPTIONS_MM, "mm", PRACTICE),
    ] = 25.0
    # Pads closer than this (clear gap) get a "consider a combined footing" warning (practice
    # value, founder, spec 22 step 1e).
    min_gap_mm: Annotated[float, Field(ge=0.0, le=MIN_GAP_MAX_MM)] = 300.0

    @model_validator(mode="after")
    def _bar_range(self) -> Self:
        if self.max_bar_mm < self.min_bar_mm:
            raise ValueError(
                f"largest foundation bar ({self.max_bar_mm:g} mm) must not be smaller than the "
                f"smallest ({self.min_bar_mm:g} mm)"
            )
        return self

    def bar_sizes_mm(self) -> tuple[float, ...]:
        return tuple(
            d for d in FOUNDATION_BAR_OPTIONS_MM if self.min_bar_mm <= d <= self.max_bar_mm
        )


class ProjectSettings(Frozen):
    name: Text = "Untitled project"
    client: Text = ""
    engineer: Text = ""
    code: DesignCodeName = "BS8110"
    bs8110: BS8110Settings = BS8110Settings()
    ec2: EC2Settings = EC2Settings()
    covers: Covers = Covers()
    bar_mark: BarMark = DEFAULT_BAR_MARK
    display_units: DisplayUnits = "kN_m_mm"
    # Level of the lowest storey; every storey level is stacked from it (unit 3.4, founder).
    base_level_mm: Finite = 0.0
    # Suggested grid labels skip I and O (drafting practice, founder, unit 3.4).
    skip_io_labels: bool = True
    # Grid spacings, offsets, origin and storey heights are entered and shown in this unit.
    length_unit: LengthUnit = "mm"
    default_sizes: DefaultSizes = DefaultSizes()
    # Reinforced concrete unit weight for self-weight (spec 14); None = the design code's
    # default (`DesignCode.concrete_unit_weight_kN_per_m3`, VERIFY there).
    concrete_unit_weight_kN_per_m3: Positive | None = None
    # Reduce floor imposed load on columns, walls and foundations by the number of floors
    # carried (`DesignCode.imposed_reduction`, spec 15 step 3); the engineer may turn it off.
    imposed_load_reduction: bool = True
    beam_detailing: BeamDetailing = BeamDetailing()
    slab_detailing: SlabDetailing = SlabDetailing()
    column_detailing: ColumnDetailing = ColumnDetailing()
    foundation_detailing: FoundationDetailing = FoundationDetailing()
    # Wastage on the bar bending schedule's mass totals only, never on cut lengths (spec 25
    # step 3, founder; practice range, VERIFY). Not part of the design basis.
    bbs_wastage_percent: Annotated[float, Field(ge=0.0, le=BBS_WASTAGE_MAX_PERCENT)] = 0.0

    def code_settings(self) -> CodeSettings:
        """The `CodeSettings` for the chosen design code (pass to `get_code`)."""
        if self.code == "EC2":
            return CodeSettings(
                edition=self.ec2.national_annex.value,
                combination_rule=self.ec2.combination_rule.value,
            )
        return CodeSettings(edition=self.bs8110.edition.value)

    def bar_prefix(self) -> str:
        """Bar label letter: "R" for BS 8110 mild steel, else the bar mark (as the designers)."""
        mild = self.code == "BS8110" and self.bs8110.fy_MPa <= MILD_STEEL_MAX_FY_MPa
        return "R" if mild else self.bar_mark

    def link_prefix(self) -> str:
        """Link label letter: "R" for BS 8110 mild steel links (fyv 250), else the bar mark."""
        mild = self.code == "BS8110" and self.bs8110.fyv_MPa <= MILD_STEEL_MAX_FY_MPa
        return "R" if mild else self.bar_mark

    def code_label(self) -> str:
        """Short code name as on every calc sheet page ("BS 8110 Amd 3", "EC2 UK NA")."""
        if self.code == "EC2":
            return EC2_SHORT_LABEL[self.ec2.national_annex]
        return SHORT_LABEL[self.bs8110.edition]

    def code_edition_text(self) -> str:
        """The code and its edition in full ("BS 8110-1:1997 + Amd 3 (2007)",
        "BS EN 1992-1-1:2004 + UK NA, EN 1990 Expr. (6.10)")."""
        if self.code == "EC2":
            rule = self.ec2.combination_rule.value
            return f"{EN_1992_LABEL[self.ec2.national_annex]}, EN 1990 Expr. ({rule})"
        return PART_1_LABEL[self.bs8110.edition]

    def design_basis(self) -> tuple[object, ...]:
        """The settings a design depends on: the chosen code with its edition and materials,
        covers, bar mark (labels), the concrete unit weight (self-weight), imposed load
        reduction, beam and slab detailing. Name, client, engineer, display units, base level, grid
        label style, length unit and the other code's values are not part of it."""
        return (
            *self.shared_basis(),
            self.slab_detailing,
            self.column_detailing.design_part(),
            self.foundation_detailing,
        )

    def shared_basis(self) -> tuple[object, ...]:
        """The design basis every element's inputs include: all of it but slab, column and
        foundation detailing, design-only inputs (founder): they mark those elements alone."""
        active = self.ec2 if self.code == "EC2" else self.bs8110
        return (
            self.code,
            active,
            self.covers,
            self.bar_mark,
            self.concrete_unit_weight_kN_per_m3,
            self.imposed_load_reduction,
            self.beam_detailing,
        )


def affects_design(old: ProjectSettings, new: ProjectSettings) -> bool:
    """True when changing `old` to `new` makes existing results out of date."""
    return old.design_basis() != new.design_basis()


def design_only_kinds(old: ProjectSettings, new: ProjectSettings) -> frozenset[str] | None:
    """The element kinds a settings change marks out of date when only design-only detailing
    changed (slabs, columns, foundations); None when the shared basis changed (everything)."""
    if old.shared_basis() != new.shared_basis():
        return None
    kinds = set()
    if old.slab_detailing != new.slab_detailing:
        kinds.add("slab")
    if old.column_detailing.design_part() != new.column_detailing.design_part():
        kinds.add("column")
    if old.foundation_detailing != new.foundation_detailing:
        kinds.add("foundation")
    return frozenset(kinds)
