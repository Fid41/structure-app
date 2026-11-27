"""The model validation rule registry (spec 12 step 1).

Each entry checks the project and returns issues (support rules; slab and general rules
follow). Three spec rules are enforced earlier by the project model
itself and so never reach validation: elements missing a size or material (sizes are
required whole millimetres, materials are project settings with limits), foundations
without a soil profile (`soil_ref` is required and checked) and overlapping duplicate
elements (columns, beams, walls and slabs are refused). `validate` only reads the project.
"""

from collections.abc import Callable
from dataclasses import dataclass

from engine.model.project import Project
from engine.validation.issues import Context, Issue, ValidationReport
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
    Rule(("NO_FOUNDATION",), no_foundation),
)


def validate(project: Project) -> ValidationReport:
    ctx = Context(project)
    found = [issue for rule in RULES for issue in rule.check(ctx)]
    errors = [i for i in found if i.severity == "error"]
    warnings = [i for i in found if i.severity == "warning"]
    return ValidationReport(tuple(errors + warnings))
