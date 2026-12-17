"""The design code's column rules with the project's settings (spec 20 step 2a, unit 5.3).

`ColumnRules` is the one code-agnostic entry point for columns in the building (founder,
2026-12-10): each code wraps its `design_column_section` with the project's materials, cover
and column detailing; `column_rules(project, code)` picks it, as `slab_rules` does for slabs.
"""

from dataclasses import dataclass, replace
from typing import Protocol

from engine.calc_trace import CalcStep
from engine.calc_trace.types import ResultStatus
from engine.codes.base import DesignCode
from engine.codes.bs8110.beam_detailing import DetailingInputs
from engine.codes.bs8110.code import BS8110
from engine.codes.bs8110.column import ColumnMaterials
from engine.codes.bs8110.column_detailing import design_column_section as bs_design
from engine.codes.bs8110.grades import MAX_SUGGESTED_FCU_MPa, SUGGESTED_GRADES_MPa
from engine.codes.ec2.beam import EC2BeamMaterials
from engine.codes.ec2.beam_detailing import EC2DetailingInputs
from engine.codes.ec2.code import EC2
from engine.codes.ec2.column_detailing import design_column_section as ec2_design
from engine.design.column_actions import ColumnActions
from engine.design.errors import DesignInputError
from engine.model.project import Project


@dataclass(frozen=True)
class GoverningCase:
    name: str
    N_N: float
    Mx_Nmm: float
    My_Nmm: float
    utilisation: float | None


@dataclass(frozen=True)
class ColumnSectionResult:
    """One column at one storey: every design and detailing step and what the table shows."""

    steps: tuple[CalcStep, ...]
    status: ResultStatus
    utilisation: float | None
    bars_label: str
    links_label: str
    is_slender: bool
    governing: GoverningCase
    engineer_bars: bool
    min_steel_mm2: float  # the code's minimum longitudinal steel (its steel_min step)


class ColumnRules(Protocol):
    """A code's column design with the project's settings, and its concrete grades for the
    grade suggestion (spec 20 step 2b)."""

    @property
    def grade_setting(self) -> str:
        """The project setting a grade suggestion changes."""
        ...

    @property
    def grade_MPa(self) -> float: ...

    @property
    def suggested_grades_MPa(self) -> tuple[float, ...]: ...

    def grade_label(self, grade_MPa: float) -> str: ...

    def with_grade(self, grade_MPa: float) -> "ColumnRules": ...

    def design(
        self,
        b_mm: float,
        h_mm: float,
        actions: ColumnActions,
        bars: tuple[int, float] | None,
        link_mm: float | None,
    ) -> ColumnSectionResult: ...


def _governing(cases: tuple[GoverningCase, ...]) -> GoverningCase:
    """The case that fails the squash check (no utilisation), else the largest utilisation."""
    return max(cases, key=lambda c: float("inf") if c.utilisation is None else c.utilisation)


@dataclass(frozen=True)
class BS8110ColumnRules:
    code: BS8110
    materials: ColumnMaterials
    inputs: DetailingInputs
    grade_setting: str = "bs8110.fcu_MPa"

    @property
    def grade_MPa(self) -> float:
        return self.materials.fcu_MPa

    @property
    def suggested_grades_MPa(self) -> tuple[float, ...]:
        return tuple(g for g in SUGGESTED_GRADES_MPa if g <= MAX_SUGGESTED_FCU_MPa)

    def grade_label(self, grade_MPa: float) -> str:
        return f"C{grade_MPa:g}"

    def with_grade(self, grade_MPa: float) -> "BS8110ColumnRules":
        return replace(self, materials=replace(self.materials, fcu_MPa=grade_MPa))

    def design(
        self,
        b_mm: float,
        h_mm: float,
        actions: ColumnActions,
        bars: tuple[int, float] | None,
        link_mm: float | None,
    ) -> ColumnSectionResult:
        inputs = self.inputs
        if link_mm is not None:
            inputs = replace(inputs, link_diameter_mm=link_mm)
        r = bs_design(b_mm, h_mm, self.materials, actions, inputs, self.code, bars)
        cases = tuple(
            GoverningCase(c.name, c.N_N, c.Mx_Nmm, c.My_Nmm, c.utilisation) for c in r.design.cases
        )
        return ColumnSectionResult(
            r.steps,
            r.status,
            r.utilisation,
            r.bars_label,
            r.links.label,
            r.design.is_slender,
            _governing(cases),
            r.engineer_bars,
            _min_steel(r.steps, b_mm * h_mm),
        )


@dataclass(frozen=True)
class EC2ColumnRules:
    code: EC2
    materials: EC2BeamMaterials
    inputs: EC2DetailingInputs
    creep_ratio: float
    grade_setting: str = "ec2.fck_MPa"

    @property
    def grade_MPa(self) -> float:
        return self.materials.fck_MPa

    @property
    def suggested_grades_MPa(self) -> tuple[float, ...]:
        return self.materials.suggested_grades_MPa

    def grade_label(self, grade_MPa: float) -> str:
        return self.materials.grade_label(grade_MPa)

    def with_grade(self, grade_MPa: float) -> "EC2ColumnRules":
        return replace(self, materials=self.materials.with_grade(grade_MPa))

    def design(
        self,
        b_mm: float,
        h_mm: float,
        actions: ColumnActions,
        bars: tuple[int, float] | None,
        link_mm: float | None,
    ) -> ColumnSectionResult:
        inputs = self.inputs
        if link_mm is not None:
            inputs = replace(inputs, link_diameter_mm=link_mm)
        r = ec2_design(
            b_mm, h_mm, self.materials, actions, inputs, self.code, self.creep_ratio, bars
        )
        cases = tuple(
            GoverningCase(c.name, c.N_N, c.Mx_Nmm, c.My_Nmm, c.utilisation) for c in r.design.cases
        )
        return ColumnSectionResult(
            r.steps,
            r.status,
            r.utilisation,
            r.bars_label,
            r.links.label,
            bool(r.design.slender_axes),
            _governing(cases),
            r.engineer_bars,
            _min_steel(r.steps, b_mm * h_mm),
        )


def _min_steel(steps: tuple[CalcStep, ...], gross_mm2: float) -> float:
    """The limit of the code's minimum-steel step, in mm² (a percentage of Ac when the step
    is in %)."""
    step = next(x for x in steps if x.id.endswith(".steel_min"))
    limit = step.check.limit if step.check is not None else 0.0
    return limit / 100 * gross_mm2 if step.unit == "%" else limit


def column_rules(project: Project, code: DesignCode) -> ColumnRules:
    """The design code's column rules with the project's materials, column cover and column
    detailing (spec 20 step 2a)."""
    s = project.settings
    d = s.column_detailing
    if isinstance(code, EC2):
        return EC2ColumnRules(
            code,
            EC2BeamMaterials(fck_MPa=s.ec2.fck_MPa, fyk_MPa=s.ec2.fyk_MPa),
            EC2DetailingInputs(
                cover_mm=s.covers.column_mm,
                link_diameter_mm=d.link_mm,
                aggregate_mm=d.aggregate_mm,
                min_main_bar_mm=d.min_bar_mm,
                max_main_bar_mm=d.max_bar_mm,
                delta_c_dev_mm=s.ec2.delta_c_dev_mm,
                bar_mark=s.bar_mark,
            ),
            d.creep_ratio,
        )
    if isinstance(code, BS8110):
        return BS8110ColumnRules(
            code,
            ColumnMaterials(s.bs8110.fcu_MPa, s.bs8110.fy_MPa),
            DetailingInputs(
                cover_mm=s.covers.column_mm,
                link_diameter_mm=d.link_mm,
                aggregate_mm=d.aggregate_mm,
                exposure=s.bs8110.exposure,
                min_main_bar_mm=d.min_bar_mm,
                max_main_bar_mm=d.max_bar_mm,
                bar_mark=s.bar_mark,
            ),
        )
    raise DesignInputError(f"no column rules for {code.name}")
