"""Project settings (spec 08 §2, architecture-context.md §3).

Both codes' material values are kept, so switching the design code and back restores them.
The values a new project starts with are PRACTICE DEFAULTS (founder, unit 3.1), not code
values: the engineer edits them on the project setup screen.
"""

from typing import Literal

from engine.codes.base import CodeSettings
from engine.codes.bs8110.edition import DEFAULT_EDITION, BS8110Edition
from engine.codes.ec2.settings import (
    DEFAULT_COMBINATION_RULE,
    DEFAULT_NATIONAL_ANNEX,
    CombinationRule,
    EC2NationalAnnex,
)
from engine.detailing.bars import DEFAULT_BAR_MARK, BarMark
from engine.model.base import Frozen, Positive, Text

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


class BS8110Settings(Frozen):
    """BS 8110 edition and materials. Practice defaults: C30, fy 460, fyv 460, mild."""

    edition: BS8110Edition = DEFAULT_EDITION
    fcu_MPa: Positive = 30.0
    fy_MPa: Positive = 460.0
    fyv_MPa: Positive = 460.0
    exposure: BS8110Exposure = "mild"


class EC2Settings(Frozen):
    """EC2 National Annex, combination rule and materials.

    Practice defaults: C30/37, fyk 500, fywk 500, Δcdev 10 mm, XC1.
    """

    national_annex: EC2NationalAnnex = DEFAULT_NATIONAL_ANNEX
    combination_rule: CombinationRule = DEFAULT_COMBINATION_RULE
    fck_MPa: Positive = 30.0
    fyk_MPa: Positive = 500.0
    fywk_MPa: Positive = 500.0
    delta_c_dev_mm: Positive = 10.0
    exposure_class: EC2ExposureClass = "XC1"


class Covers(Frozen):
    """Nominal cover by element type. Practice defaults, checked by each designer."""

    slab_mm: Positive = 25.0
    beam_mm: Positive = 30.0
    column_mm: Positive = 40.0
    wall_mm: Positive = 30.0
    foundation_mm: Positive = 50.0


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

    def code_settings(self) -> CodeSettings:
        """The `CodeSettings` for the chosen design code (pass to `get_code`)."""
        if self.code == "EC2":
            return CodeSettings(
                edition=self.ec2.national_annex.value,
                combination_rule=self.ec2.combination_rule.value,
            )
        return CodeSettings(edition=self.bs8110.edition.value)
