"""Where the Structural Notes print plans (spec 24 step 24c-1): the structural layout (every
storey at one scale, then the foundation layout at its own), the plans opening each element
module (only storeys with that module's elements in the book), and each element's key plan."""

from collections.abc import Collection, Sequence

from reportlab.lib.units import mm
from reportlab.platypus import Flowable, KeepTogether, PageBreak, Spacer

from engine.model.elements import Beam, Column, Element, Foundation, Slab, Wall
from engine.model.project import Project
from engine.reports.fonts import SANS, SANS_BOLD
from engine.reports.notes.plans import (
    extent,
    fitting_scale,
    foundation_shapes,
    plan,
    storey_shapes,
)
from engine.reports.notes.toc import heading
from engine.reports.styles import CONTENT_WIDTH, MUTED, para

PLAN_BOX_mm = (CONTENT_WIDTH / mm, 200.0)  # a full plan on its page
KEY_BOX_mm = (110.0, 70.0)  # a key plan in part a
KIND_OF = {"slabs": "slab", "beams": "beam", "columns": "column", "foundations": "foundation"}


def storey_of(element: Element) -> str:
    """The storey an element is drawn on: its own, or the lowest it spans."""
    if isinstance(element, Column | Wall):
        return element.storey_from
    if isinstance(element, Slab | Beam):
        return element.storey_id
    return ""


def _storey_scale(project: Project) -> int:
    extents = [extent(project, storey_shapes(project, s.id)) for s in project.storeys]
    return fitting_scale(extents, *PLAN_BOX_mm)


def _foundation_plan(project: Project, strong: Collection[str] = ()) -> list[Flowable]:
    shapes = foundation_shapes(project)
    world = extent(project, shapes)
    scale = fitting_scale([world], *PLAN_BOX_mm)
    return [
        para(f"Foundation layout – 1:{scale}", SANS_BOLD, 10),
        Spacer(0, 2 * mm),
        plan(project, shapes, scale, world, strong=strong),
    ]


def _storey_plan(
    project: Project, storey_id: str, scale: int, strong: Collection[str]
) -> list[Flowable]:
    shapes = storey_shapes(project, storey_id)
    name = next(s.name for s in project.storeys if s.id == storey_id)
    return [
        para(f"{name} – plan, 1:{scale}", SANS_BOLD, 10),
        Spacer(0, 2 * mm),
        plan(project, shapes, scale, extent(project, shapes), strong=strong),
    ]


def layout_module(project: Project) -> list[Flowable]:
    """Every storey plan (lowest first) at one scale, then the foundation layout."""
    scale = _storey_scale(project)
    story: list[Flowable] = [
        heading("Structural layout", 0, "module-structural_layout"),
        para(
            "Every name used in this book is on these plans. Storey plans share one scale; "
            "the foundation layout has its own.",
            SANS,
            9,
            MUTED,
        ),
    ]
    for i, s in enumerate(project.storeys):
        story += [PageBreak()] if i else []
        story += [
            heading(f"{s.name} plan", 1, f"layout-{s.id}"),
            *_storey_plan(project, s.id, scale, ()),
        ]
    if any(isinstance(e, Foundation) for e in project.elements):
        story += [
            PageBreak(),
            heading("Foundation layout", 1, "layout-foundations"),
            *_foundation_plan(project),
        ]
    return story


def module_plans(project: Project, module: str, in_book: Sequence[Element]) -> list[Flowable]:
    """The plans opening a module: the storeys holding its elements in the book, that kind
    drawn heavier (the foundation layout for Module 7)."""
    kind = KIND_OF[module]
    if kind == "foundation":
        return [*_foundation_plan(project, (kind,)), PageBreak()]
    level = {s.id: i for i, s in enumerate(project.storeys)}
    storeys = sorted(
        {storey_of(e) for e in in_book},
        key=lambda s: level[s],
    )
    scale = _storey_scale(project)
    story: list[Flowable] = []
    for s in storeys:
        story += [*_storey_plan(project, s, scale, (kind,)), PageBreak()]
    return story


def key_plan(project: Project, element: Element, group: Sequence[str]) -> list[Flowable]:
    """A small plan of the element's storey with it and the rest of its group on that storey
    hatched and named; everything else faint."""
    if isinstance(element, Foundation):
        shapes = foundation_shapes(project)
        where = "foundations"
    else:
        storey = storey_of(element)
        shapes = storey_shapes(project, storey)
        where = next(s.name for s in project.storeys if s.id == storey)
    ids = {element.id, *group}
    marked = [s.element_id for s in shapes if s.element_id in ids]
    world = extent(project, shapes)
    scale = fitting_scale([world], *KEY_BOX_mm)
    drawing = plan(project, shapes, scale, world, highlight=marked, named=marked, faint=True)
    return [KeepTogether([para(f"Key plan – {where}, 1:{scale}", SANS, 8.5, MUTED), drawing])]
