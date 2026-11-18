"""Slab issues for the model validation list (spec 12): a slab is kept when a later edit
breaks its panel or a cantilever slab's support rules (founder, unit 3.7); nothing is
re-bounded or moved automatically."""

from engine.model.cantilever_slabs import problems
from engine.model.elements import Slab
from engine.model.panels import Panel, detect_panels, slab_panel, type_problem
from engine.model.project import Project


def broken_message(slab_id: str) -> str:
    return f"{slab_id}: its beams and walls no longer close exactly one panel"


def slab_issues(project: Project) -> tuple[tuple[str, str], ...]:
    """(slab id, message) for every slab whose panel is broken or whose type no longer fits
    the panel's shape, and every cantilever slab that breaks its rules (one per problem)."""
    by_storey: dict[str, tuple[Panel, ...]] = {}
    issues: list[tuple[str, str]] = []
    for e in project.elements:
        if not isinstance(e, Slab):
            continue
        if e.storey_id not in by_storey:
            by_storey[e.storey_id] = detect_panels(project, e.storey_id)
        if e.cantilever is not None:
            issues.extend(
                (e.id, message) for message in problems(project, e, by_storey[e.storey_id])
            )
            continue
        panel = slab_panel(project, e, by_storey[e.storey_id])
        if panel is None:
            issues.append((e.id, broken_message(e.id)))
            continue
        problem = type_problem(e.id, e.slab_type, panel)
        if problem:
            issues.append((e.id, problem))
    return tuple(issues)
