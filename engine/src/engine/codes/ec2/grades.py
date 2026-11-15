"""EC2 concrete grade naming and the grades offered as suggested fixes (unit 2.9, 3c).

`CylinderGrade` gives materials with an `fck_MPa` field the grade interface the
code-agnostic suggestion engine uses (`engine.design.suggestions.GradedMaterials`).
"""

from types import MappingProxyType

GRADE_FIELD = "fck_MPa"
# VERIFY: EN 1992-1-1 Table 3.1 strength classes fck/fck,cube (MPa).
CUBE_STRENGTH_MPa = MappingProxyType(
    {25.0: 30.0, 28.0: 35.0, 30.0: 37.0, 32.0: 40.0, 35.0: 45.0, 40.0: 50.0, 45.0: 55.0, 50.0: 60.0}
)
# Founder practice rule (2026-11-15), not a code clause: C25/30-C40/50, capped at C40/50.
# Nigerian practice; revisit for other markets.
SUGGESTED_GRADES_MPa = (25.0, 30.0, 35.0, 40.0)
MAX_SUGGESTED_FCK_MPa = 40.0


class CylinderGrade:
    """Mixin for frozen materials dataclasses that have `fck_MPa`."""

    fck_MPa: float

    @property
    def grade_field(self) -> str:
        return GRADE_FIELD

    @property
    def grade_MPa(self) -> float:
        return self.fck_MPa

    @property
    def suggested_grades_MPa(self) -> tuple[float, ...]:
        return tuple(g for g in SUGGESTED_GRADES_MPa if g <= MAX_SUGGESTED_FCK_MPa)

    def grade_label(self, grade_MPa: float) -> str:
        cube = CUBE_STRENGTH_MPa.get(grade_MPa)
        return f"C{grade_MPa:g}/{cube:g}" if cube is not None else f"fck {grade_MPa:g} MPa"
