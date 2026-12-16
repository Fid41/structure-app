"""BS 8110 concrete grade naming and the grades offered as suggested fixes (unit 2.9, 3c).

`CubeGrade` gives materials with an `fcu_MPa` field the grade interface the
code-agnostic suggestion engine uses (`engine.design.suggestions.GradedMaterials`).
"""

GRADE_FIELD = "fcu_MPa"
# Founder practice rules (2026-11-12), not code clauses: C25-C40, capped at C40.
SUGGESTED_GRADES_MPa = (25.0, 30.0, 35.0, 40.0)
MAX_SUGGESTED_FCU_MPa = 40.0
# Bars of this characteristic strength or less are mild steel, labelled "R"; fy 410 and 460
# are high yield (founder, 2026-12-17: the 410 bar keeps its "Y" label).
MILD_STEEL_MAX_FY_MPa = 250.0


class CubeGrade:
    """Mixin for frozen materials dataclasses that have `fcu_MPa`."""

    fcu_MPa: float

    @property
    def grade_field(self) -> str:
        return GRADE_FIELD

    @property
    def grade_MPa(self) -> float:
        return self.fcu_MPa

    @property
    def suggested_grades_MPa(self) -> tuple[float, ...]:
        return tuple(g for g in SUGGESTED_GRADES_MPa if g <= MAX_SUGGESTED_FCU_MPa)

    def grade_label(self, grade_MPa: float) -> str:
        return f"C{grade_MPa:g}"
