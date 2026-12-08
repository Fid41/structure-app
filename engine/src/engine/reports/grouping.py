"""Step grouping and section labels for reports: the same rules as the calc panel
(`ui/src/features/calc-panel/grouping.ts`), so the PDF and the panel read in the same order."""

import re
from collections.abc import Callable, Sequence

from engine.calc_trace.schemas import CalcStepModel

GROUP_ORDER = ("geometry", "analysis", "flexure", "shear", "deflection", "detailing")

_LOCATION_LABELS: tuple[tuple[re.Pattern[str], Callable[[re.Match[str]], str]], ...] = (
    (re.compile(r"^span(\d+)-(left|right)$"), lambda m: f"Span {m[1]}, {m[2]} end"),
    (re.compile(r"^span(\d+)$"), lambda m: f"Span {m[1]}"),
    (re.compile(r"^support([A-Z0-9]+)$"), lambda m: f"Support {m[1]}"),
    (re.compile(r"^arrangement(\d+)$"), lambda m: f"Arrangement {m[1]}"),
    (re.compile(r"^assumption$"), lambda m: "Assumptions"),
    # Slabs (spec 19): two-way spans, edges, a cantilever's top steel and back-span uplift.
    (re.compile(r"^x_span$"), lambda m: "Short span (lx)"),
    (re.compile(r"^y_span$"), lambda m: "Long span (ly)"),
    (re.compile(r"^edge_([\w+]+)_cantilever$"), lambda m: f"Edge {m[1]}, cantilever"),
    (re.compile(r"^edge_([\w+]+)_uplift$"), lambda m: f"Back span uplift ({m[1]})"),
    (re.compile(r"^edge_([\w+]+)$"), lambda m: f"Edge {m[1]}"),
)


def group_steps(steps: Sequence[CalcStepModel]) -> list[tuple[str, list[CalcStepModel]]]:
    """Known groups in GROUP_ORDER, then other groups in order of first appearance."""
    by_name: dict[str, list[CalcStepModel]] = {}
    for step in steps:
        by_name.setdefault(step.group, []).append(step)
    known = [name for name in GROUP_ORDER if name in by_name]
    others = [name for name in by_name if name not in known]
    return [(name, by_name[name]) for name in [*known, *others]]


def group_label(name: str) -> str:
    return name[:1].upper() + name[1:] if name else "Other"


def step_location(step: CalcStepModel) -> str | None:
    """Section label from the id `<element>.<id>.<group>.<location>.<key>`, e.g. "Span 1"."""
    parts = step.id.split(".")
    if len(parts) < 5 or parts[2] != step.group:
        return None
    return location_label(parts[3])


def location_label(location: str) -> str:
    for pattern, label in _LOCATION_LABELS:
        match = pattern.match(location)
        if match:
            return label(match)
    return location
