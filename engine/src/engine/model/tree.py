"""The model explorer tree (unit 3.5d): what the sidebar tree shows, built by the engine so
the UI only renders it.

    <project name>
      Grids (n)      → each grid (eye) → X lines (n) / Y lines (n) → line labels
      Storeys (n)    → each storey, top-down → Columns / Beams / Slabs / Walls (n) → ids
      Foundations (n) → foundation ids

Every node has a unique `key` (its path); nodes that can be selected also carry their
`select_key` ("grid:G1", "gridline:G1:B", "storey:GF", "element:C1"), shared by every place
the same thing appears (a column spanning two storeys appears under both). Columns and walls
are listed under every storey from `storey_from` to `storey_to`, as `tree_counts` counts them.
"""

from dataclasses import dataclass, field
from typing import Literal

from engine.calc_trace.display import format_fixed, length_text, level_text_m
from engine.model.elements import Beam, Column, Element, Foundation, Slab, Wall
from engine.model.geometry import Grid, Storey
from engine.model.project import Project
from engine.units import mm_to_length, mm_to_m
from engine.validation.cantilevers import is_cantilever

# How a node behaves: folders expand on a label click (VS Code); the rest select.
NodeKind = Literal["folder", "grid", "grid_line", "storey", "element"]
# What a node is, for its icon only.
NodeIcon = Literal[
    "project",
    "grids",
    "grid",
    "grid_lines_x",
    "grid_lines_y",
    "grid_line",
    "storeys",
    "storey",
    "columns",
    "column",
    "beams",
    "beam",
    "slabs",
    "slab",
    "walls",
    "wall",
    "foundations",
    "foundation",
]

ROOT_KEY = "project"
GRIDS_KEY = "grids"
STOREYS_KEY = "storeys"
FOUNDATIONS_KEY = "foundations"
# Expanded when a project has no saved tree state (new projects and older files).
DEFAULT_EXPANDED: tuple[str, ...] = (ROOT_KEY, GRIDS_KEY, STOREYS_KEY)
ANGLE_DECIMALS_deg = 3
SECTION_DECIMALS_mm = 0

ElementFolder = Literal["columns", "beams", "slabs", "walls"]
_FOLDERS: tuple[tuple[ElementFolder, str, type[Element]], ...] = (
    ("columns", "Columns", Column),
    ("beams", "Beams", Beam),
    ("slabs", "Slabs", Slab),
    ("walls", "Walls", Wall),
)
_ELEMENT_ICON: dict[ElementFolder, NodeIcon] = {
    "columns": "column",
    "beams": "beam",
    "slabs": "slab",
    "walls": "wall",
}


@dataclass(frozen=True)
class TreeNode:
    key: str
    kind: NodeKind
    icon: NodeIcon
    label: str
    detail: str | None = None  # grey text after the label (offset, level, size, type)
    count: int | None = None  # folders: number of children
    select_key: str | None = None
    storey_id: str | None = None  # the storey an element row sits under
    visible: bool | None = None  # grids: eye toggle
    children: tuple["TreeNode", ...] = field(default=())


def grid_tree_text(grid: Grid) -> str:
    """ "G1 · orthogonal" / "G2 · skewed 30.000°"."""
    if grid.grid_type == "skewed":
        return f"{grid.id} · skewed {format_fixed(grid.angle_deg, ANGLE_DECIMALS_deg)}°"
    return f"{grid.id} · orthogonal"


def _folder(key: str, icon: NodeIcon, label: str, children: tuple[TreeNode, ...]) -> TreeNode:
    return TreeNode(key, "folder", icon, label, count=len(children), children=children)


def _mm(value_mm: float) -> str:
    return format_fixed(value_mm, SECTION_DECIMALS_mm)


def _element_detail(element: Element, project: Project) -> str:
    if isinstance(element, Beam):
        size = f"{_mm(element.b_mm)} × {_mm(element.h_mm)} mm"
        return size + (" · cantilever" if is_cantilever(project, element) else "")
    if isinstance(element, Column):
        return f"{_mm(element.b_mm)} × {_mm(element.h_mm)} mm"
    if isinstance(element, Slab):
        size = f"{_mm(element.thickness_mm)} mm"
        return size + (" · cantilever" if element.cantilever is not None else "")
    if isinstance(element, Wall):
        return f"{_mm(element.thickness_mm)} mm" + (" · core" if element.is_core else "")
    return element.foundation_type


def _grid_node(grid: Grid, project: Project) -> TreeNode:
    unit = project.settings.length_unit
    key = f"grid:{grid.id}"
    axes: list[TreeNode] = []
    for axis, label in (("x", "X lines"), ("y", "Y lines")):
        axis_key = f"{key}/{axis}"
        lines = tuple(
            TreeNode(
                key=f"{axis_key}/{line.label}",
                kind="grid_line",
                icon="grid_line",
                label=line.label,
                detail=length_text(mm_to_length(line.offset_mm, unit), unit),
                select_key=f"gridline:{grid.id}:{line.label}",
            )
            for line in grid.lines
            if line.axis == axis
        )
        icon: NodeIcon = "grid_lines_x" if axis == "x" else "grid_lines_y"
        axes.append(_folder(axis_key, icon, label, lines))
    return TreeNode(
        key=key,
        kind="grid",
        icon="grid",
        label=grid_tree_text(grid),
        select_key=key,
        visible=grid.id not in project.view.hidden_grid_ids,
        children=tuple(axes),
    )


def _on_storey(element: Element, storey: Storey, order: dict[str, int]) -> bool:
    if isinstance(element, Beam | Slab):
        return element.storey_id == storey.id
    if isinstance(element, Column | Wall):
        low, high = sorted((order[element.storey_from], order[element.storey_to]))
        return low <= order[storey.id] <= high
    return False


def _storey_node(storey: Storey, project: Project, order: dict[str, int]) -> TreeNode:
    key = f"storey:{storey.id}"
    folders = []
    for folder, label, cls in _FOLDERS:
        folder_key = f"{key}/{folder}"
        rows = tuple(
            TreeNode(
                key=f"{folder_key}/{e.id}",
                kind="element",
                icon=_ELEMENT_ICON[folder],
                label=e.id,
                detail=_element_detail(e, project),
                select_key=f"element:{e.id}",
                storey_id=storey.id,
            )
            for e in project.elements
            if isinstance(e, cls) and _on_storey(e, storey, order)
        )
        folders.append(_folder(folder_key, folder, label, rows))
    return TreeNode(
        key=key,
        kind="storey",
        icon="storey",
        label=storey.name,
        detail=level_text_m(mm_to_m(storey.level_mm)),
        select_key=key,
        storey_id=storey.id,
        children=tuple(folders),
    )


def model_tree(project: Project) -> TreeNode:
    """The whole explorer tree; storeys top-down (stored lowest first)."""
    order = {s.id: i for i, s in enumerate(project.storeys)}
    grids = tuple(_grid_node(g, project) for g in project.grids)
    storeys = tuple(_storey_node(s, project, order) for s in reversed(project.storeys))
    foundations = tuple(
        TreeNode(
            key=f"{FOUNDATIONS_KEY}/{e.id}",
            kind="element",
            icon="foundation",
            label=e.id,
            detail=_element_detail(e, project),
            select_key=f"element:{e.id}",
        )
        for e in project.elements
        if isinstance(e, Foundation)
    )
    return TreeNode(
        key=ROOT_KEY,
        kind="folder",
        icon="project",
        label=project.settings.name,
        children=(
            _folder(GRIDS_KEY, "grids", "Grids", grids),
            _folder(STOREYS_KEY, "storeys", "Storeys", storeys),
            _folder(FOUNDATIONS_KEY, "foundations", "Foundations", foundations),
        ),
    )


def tree_keys(node: TreeNode) -> set[str]:
    """Every key in the tree."""
    keys = {node.key}
    for child in node.children:
        keys |= tree_keys(child)
    return keys


def expanded_keys(project: Project, tree: TreeNode) -> tuple[str, ...]:
    """The saved expanded keys that still exist (or the default when none are saved)."""
    saved = project.view.tree_expanded
    keys = DEFAULT_EXPANDED if saved is None else saved
    existing = tree_keys(tree)
    return tuple(k for k in keys if k in existing)
