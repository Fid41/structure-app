"""The model validation rule registry (spec 12 step 1).

Each entry checks the project and returns issues; together they cover spec 12 §2 and the
open items logged for spec 12. Three spec rules are enforced earlier by the project model
itself and so never reach validation: elements missing a size or material (sizes are
required whole millimetres, materials are project settings with limits), foundations
without a soil profile (`soil_ref` is required and checked) and overlapping duplicate
elements (columns, beams, walls and slabs are refused). `validate` only reads the project.
"""

from collections.abc import Callable
from dataclasses import dataclass

from engine.model.project import Project
from engine.validation.foundation_rules import boundary_column_on_pad, pads_too_close
from engine.validation.general_rules import (
    beam_along_wall,
    crossing_beams,
    large_spans,
    soil_depths,
    tall_without_walls,
)
from engine.validation.issues import Context, Issue, ValidationReport
from engine.validation.slab_rules import slab_loads_not_distributed, slab_rules
from engine.validation.support_rules import (
    beam_end_unsupported,
    cantilever_unsupported,
    no_foundation,
    standing_on,
)


@dataclass(frozen=True)
class Rule:
    """A check and the rule ids its issues can carry."""

    rule_ids: tuple[str, ...]
    check: Callable[[Context], list[Issue]]


RULES: tuple[Rule, ...] = (
    Rule(("BEAM_END_UNSUPPORTED",), beam_end_unsupported),
    Rule(("CANTILEVER_UNSUPPORTED",), cantilever_unsupported),
    Rule(("COLUMN_STACK_MISALIGNED", "COLUMN_NOTHING_BELOW", "COLUMN_ON_BEAM"), standing_on),
    Rule(
        (
            "SLAB_BOUNDARY_BROKEN",
            "SLAB_IRREGULAR",
            "SLAB_OPENING",
            "SLAB_TYPE_MISFIT",
            "CANTILEVER_SLAB_OVERLAPS_PANEL",
            "CANTILEVER_SLAB_OVERLAP",
            "CANTILEVER_SLAB_NO_BACK_SLAB",
        ),
        slab_rules,
    ),
    Rule(("SLAB_LOAD_NOT_DISTRIBUTED",), slab_loads_not_distributed),
    Rule(("NO_FOUNDATION",), no_foundation),
    Rule(("BEAM_ALONG_WALL",), beam_along_wall),
    Rule(("CROSSING_BEAMS_NO_SUPPORT",), crossing_beams),
    Rule(("LARGE_SPAN",), large_spans),
    Rule(("TALL_NO_WALLS",), tall_without_walls),
    Rule(("SOIL_NO_FOUNDING_DEPTH", "GROUNDWATER_ABOVE_FOUNDING"), soil_depths),
    Rule(("FOOTING_OVERLAP", "FOOTING_TOO_CLOSE"), pads_too_close),
    Rule(("BOUNDARY_COLUMN_ON_PAD",), boundary_column_on_pad),
)


def validate(project: Project) -> ValidationReport:
    ctx = Context(project)
    found = [issue for rule in RULES for issue in rule.check(ctx)]
    errors = [i for i in found if i.severity == "error"]
    warnings = [i for i in found if i.severity == "warning"]
    return ValidationReport(tuple(errors + warnings))
