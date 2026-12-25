"""Where the Structural Notes print plans (spec 24 step 24c-1): the structural layout (every
storey at one scale, then the foundation layout at its own), the plans opening each element
module (only storeys with that module's elements in the book), and each element's key plan."""

from collections.abc import Collection, Sequence

from reportlab.lib.units import mm
from reportlab.platypus import Flowable, KeepTogether, NextPageTemplate, PageBreak, Spacer, Table

from engine.calc_trace.display import level_text_m
from engine.detailing.bbs import natural
from engine.model.elements import Beam, Column, Element, Foundation, Slab, Wall
from engine.model.foundation_geometry import foundation_plans
from engine.model.project import Project
from engine.reports.fonts import SANS, SANS_BOLD
from engine.reports.foundation_sheet import size_text
from engine.reports.notes.load_path import table
from engine.reports.notes.plans import (
    extent,
    fitting_scale,
    foundation_shapes,
    plan,
    storey_shapes,
)
from engine.reports.notes.toc import heading
from engine.reports.styles import CONTENT_WIDTH, MARGIN, MUTED, PAGE_HEIGHT, para
from engine.units import mm_to_m

PLAN_BOX_mm = (CONTENT_WIDTH / mm, 185.0)  # a full plan on a portrait page
LANDSCAPE_BOX_mm = (PAGE_HEIGHT / mm - 2 * MARGIN / mm, 115.0)  # on a landscape page
PORTRAIT, LANDSCAPE = "body", "landscape"  # the book's page templates
KEY_BOX_mm = (110.0, 70.0)  # a key plan in part a
KIND_OF = {"slabs": "slab", "beams": "beam", "columns": "column", "foundations": "foundation"}


def storey_of(element: Element) -> str:
    """The storey an element is drawn on: its own, or the lowest it spans."""
    if isinstance(element, Column | Wall):
        return element.storey_from
    if isinstance(element, Slab | Beam):
        return element.storey_id
    return ""


def orientation(extents: Sequence[tuple[float, float, float, float]]) -> tuple[str, int]:
    """Portrait or landscape plan pages, whichever allows the larger standard scale (a tie
    stays portrait), and that scale; shared by every extent given."""
    upright = fitting_scale(extents, *PLAN_BOX_mm)
    turned = fitting_scale(extents, *LANDSCAPE_BOX_mm)
    return (LANDSCAPE, turned) if turned < upright else (PORTRAIT, upright)


def _storey_pages(project: Project) -> tuple[str, int]:
    return orientation([extent(project, storey_shapes(project, s.id)) for s in project.storeys])


def _foundation_pages(project: Project) -> tuple[str, int]:
    return orientation([extent(project, foundation_shapes(project))])


def _foundation_plan(
    project: Project, strong: Collection[str] = (), key: str | None = None
) -> list[Flowable]:
    shapes = foundation_shapes(project)
    world = extent(project, shapes)
    _, scale = _foundation_pages(project)
    return [
        _title(f"Foundation layout – 1:{scale}", key),
        Spacer(0, 2 * mm),
        plan(project, shapes, scale, world, strong=strong, dimensions=True),
        Spacer(0, 3 * mm),
        para("Base schedule", SANS_BOLD, 9),
        base_schedule(project),
    ]


def _storey_plan(
    project: Project, storey_id: str, scale: int, strong: Collection[str], key: str | None = None
) -> list[Flowable]:
    shapes = storey_shapes(project, storey_id)
    name = next(s.name for s in project.storeys if s.id == storey_id)
    return [
        _title(f"{name} plan – 1:{scale}", key),
        Spacer(0, 2 * mm),
        plan(project, shapes, scale, extent(project, shapes), strong=strong, dimensions=True),
        Spacer(0, 2 * mm),
        para(size_legend(project, storey_id), SANS, 8.5),
    ]


def _title(text: str, key: str | None) -> Flowable:
    """A plan's one heading, scale included; listed on the contents page when `key` is given."""
    return heading(text, 1, key) if key else para(text, SANS_BOLD, 11)


def id_ranges(ids: Sequence[str]) -> str:
    """ "B1–B4, B7" from B1, B2, B3, B4, B7: consecutive numbers of one prefix as a range."""
    parsed = sorted((*natural(i), i) for i in ids)
    parts: list[list[str]] = []
    last: tuple[str, int] | None = None
    for prefix, number, _, element_id in parsed:
        if last is not None and last == (prefix, number - 1) and parts:
            parts[-1][1:] = [element_id]
        else:
            parts.append([element_id])
        last = (prefix, number)
    return ", ".join("–".join(p) for p in parts)


def size_legend(project: Project, storey_id: str) -> str:
    """The storey's members grouped by size, from the model: beams and columns b × h, slabs
    and walls by thickness."""
    groups: dict[tuple[int, str], list[str]] = {}
    for e in project.elements:
        if storey_id not in _storeys_of(project, e):
            continue
        if isinstance(e, Beam):
            size = (0, f"{e.b_mm:g} × {e.h_mm:g}")
        elif isinstance(e, Column):
            size = (1, f"{e.b_mm:g} × {e.h_mm:g}")
        elif isinstance(e, Slab):
            size = (2, f"{e.thickness_mm:g} thk")
        elif isinstance(e, Wall):
            size = (3, f"{e.thickness_mm:g} thk")
        else:
            continue
        groups.setdefault(size, []).append(e.id)
    return " · ".join(
        f"{id_ranges(ids)}: {text}"
        for (_, text), ids in sorted(groups.items(), key=lambda g: (g[0][0], natural(g[1][0])))
    )


def _storeys_of(project: Project, element: Element) -> list[str]:
    ids = [s.id for s in project.storeys]
    if isinstance(element, Column | Wall):
        return ids[ids.index(element.storey_from) : ids.index(element.storey_to) + 1]
    return [storey_of(element)]


def base_schedule(project: Project) -> Table:
    """Every footing: mark, type, its stored designed size, founding level (underside, from
    the soil's founding depth below the base level) and the columns or walls it carries."""
    results = {r.element_id: r for r in project.results}
    plans = {f.foundation.id: f for f in foundation_plans(project)}
    rows = []
    for f in sorted(
        (e for e in project.elements if isinstance(e, Foundation)), key=lambda e: natural(e.id)
    ):
        r = results.get(f.id)
        design = r.data.get("design") if r is not None else None
        size = size_text(design) if isinstance(design, dict) else "not sized"
        if r is not None and r.status == "out_of_date" and isinstance(design, dict):
            size += " (out of date)"
        level = level_text_m(mm_to_m(plans[f.id].bottom_mm)) if f.id in plans else "–"
        rows.append([f.id, f.foundation_type, size, level, ", ".join(f.supports)])
    head = ("Mark", "Type", "L × B × h (mm)", "Founding level (m)", "Carries")
    widths = [16 * mm, 22 * mm, 72 * mm, 30 * mm, CONTENT_WIDTH - 140 * mm]
    return table(head, rows, widths)


def layout_module(project: Project) -> list[Flowable]:
    """Every storey plan (lowest first) at one scale, then the foundation layout."""
    template, scale = _storey_pages(project)
    story: list[Flowable] = [
        NextPageTemplate(template),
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
        story += _storey_plan(project, s.id, scale, (), key=f"layout-{s.id}")
    if any(isinstance(e, Foundation) for e in project.elements):
        footing_template, _ = _foundation_pages(project)
        story += [
            NextPageTemplate(footing_template),
            PageBreak(),
            *_foundation_plan(project, key="layout-foundations"),
        ]
    return [*story, NextPageTemplate(PORTRAIT)]  # what follows is portrait


def module_plans(project: Project, module: str, in_book: Sequence[Element]) -> list[Flowable]:
    """The plans opening a module: the storeys holding its elements in the book, that kind
    drawn heavier (the foundation layout for Module 7)."""
    kind = KIND_OF[module]
    if kind == "foundation":
        template, _ = _foundation_pages(project)
        plans = _foundation_plan(project, (kind,))
        return [NextPageTemplate(template), *plans, NextPageTemplate(PORTRAIT), PageBreak()]
    level = {s.id: i for i, s in enumerate(project.storeys)}
    storeys = sorted(
        {storey_of(e) for e in in_book},
        key=lambda s: level[s],
    )
    template, scale = _storey_pages(project)
    story: list[Flowable] = [NextPageTemplate(template)]
    for i, s in enumerate(storeys):
        last = i == len(storeys) - 1
        story += [*_storey_plan(project, s, scale, (kind,))]
        story += [NextPageTemplate(PORTRAIT), PageBreak()] if last else [PageBreak()]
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
