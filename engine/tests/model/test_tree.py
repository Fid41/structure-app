"""Model explorer tree (unit 3.5d): structure, labels, details, counts, keys."""

from typing import Any

import pytest

from engine.model.elements import Column
from engine.model.project import Project, ViewSettings
from engine.model.settings import ProjectSettings
from engine.model.tree import DEFAULT_EXPANDED, TreeNode, expanded_keys, model_tree, tree_keys

from .sample import full_project


def outline(node: TreeNode) -> Any:
    """(label, detail, count, children...) with leaves as (label, detail)."""
    head = (node.label, node.detail, node.count)
    if not node.children:
        return (node.label, node.detail) if node.count is None else head
    return (*head, [outline(child) for child in node.children])


def find(node: TreeNode, key: str) -> TreeNode:
    if node.key == key:
        return node
    for child in node.children:
        try:
            return find(child, key)
        except KeyError:
            pass
    raise KeyError(key)


def all_nodes(node: TreeNode) -> list[TreeNode]:
    return [node, *(n for child in node.children for n in all_nodes(child))]


def test_sample_project_tree() -> None:
    # Sample (tests/model/sample.py): G1 A 0, B 6000 / 1 0, 2 4500.25; G2 skewed 17.5° X1 0.1;
    # GF: C1 (GF→L1 300×300), C2 (300×450), W1 (GF→L1 200, core); L1: C1, B1 300×600,
    # B2 250×500, W1, S1 175, S2 150; foundations F1 pad, F2 pad, F3 strip.
    tree = model_tree(full_project())
    assert outline(tree) == (
        "Four-storey office, Lekki — Block A",
        None,
        None,
        [
            (
                "Grids",
                None,
                2,
                [
                    (
                        "G1 · orthogonal",
                        None,
                        None,
                        [
                            ("X lines", None, 2, [("A", "0"), ("B", "6000")]),
                            ("Y lines", None, 2, [("1", "0"), ("2", "4500")]),
                        ],
                    ),
                    (
                        "G2 · skewed 17.500°",
                        None,
                        None,
                        [("X lines", None, 1, [("X1", "0")]), ("Y lines", None, 0)],
                    ),
                ],
            ),
            (
                "Storeys",
                None,
                2,
                [
                    (
                        "Level 1",
                        "+3.500",
                        None,
                        [
                            ("Columns", None, 1, [("C1", "300 × 300 mm")]),
                            ("Beams", None, 2, [("B1", "300 × 600 mm"), ("B2", "250 × 500 mm")]),
                            ("Slabs", None, 2, [("S1", "175 mm"), ("S2", "150 mm")]),
                            ("Walls", None, 1, [("W1", "200 mm · core")]),
                        ],
                    ),
                    (
                        "Ground floor",
                        "±0.000",
                        None,
                        [
                            (
                                "Columns",
                                None,
                                2,
                                [("C1", "300 × 300 mm"), ("C2", "300 × 450 mm")],
                            ),
                            ("Beams", None, 0),
                            ("Slabs", None, 0),
                            ("Walls", None, 1, [("W1", "200 mm · core")]),
                        ],
                    ),
                ],
            ),
            (
                "Foundations",
                None,
                3,
                [
                    (
                        "Soil profiles",
                        None,
                        2,
                        [("SOIL1", "Stiff clay · 150.0 kPa"), ("SOIL2", "Dense sand · 200.0 kPa")],
                    ),
                    ("Pads", None, 2, [("F1", "C1 · SOIL1"), ("F2", "C2 · SOIL1")]),
                    ("Strips", None, 1, [("F3", "W1 · SOIL2")]),
                    ("Combined", None, 0),
                    ("Straps", None, 0),
                ],
            ),
        ],
    )


def test_kinds_icons_and_selection_keys() -> None:
    tree = model_tree(full_project())
    rows = {n.key: n for n in all_nodes(tree)}
    assert (rows["project"].kind, rows["project"].icon) == ("folder", "project")
    assert (rows["grids"].kind, rows["grids"].icon) == ("folder", "grids")
    g1 = rows["grid:G1"]
    assert (g1.kind, g1.icon, g1.select_key, g1.visible) == ("grid", "grid", "grid:G1", True)
    assert rows["grid:G2"].visible is False  # hidden in the sample
    assert (rows["grid:G1/x"].icon, rows["grid:G1/y"].icon) == ("grid_lines_x", "grid_lines_y")
    line = rows["grid:G1/x/B"]
    assert (line.kind, line.icon, line.select_key) == ("grid_line", "grid_line", "gridline:G1:B")
    storey = rows["storey:GF"]
    assert (storey.kind, storey.select_key, storey.storey_id) == ("storey", "storey:GF", "GF")
    assert rows["storey:GF/columns"].icon == "columns"
    # The same column under both storeys: one selection key, its own storey each time.
    c1 = [n for n in all_nodes(tree) if n.select_key == "element:C1"]
    assert [(n.key, n.storey_id, n.icon) for n in c1] == [
        ("storey:L1/columns/C1", "L1", "column"),
        ("storey:GF/columns/C1", "GF", "column"),
    ]
    f1 = rows["foundations/pads/F1"]
    assert (f1.kind, f1.icon, f1.select_key, f1.storey_id) == ("element", "pad", "element:F1", None)
    assert rows["foundations/strips/F3"].icon == "strip"
    assert [rows[k].icon for k in ("foundations/soils", "foundations/pads")] == ["soils", "pads"]
    assert (rows["foundations/strips"].icon, rows["foundations/combined"].icon) == (
        "strips",
        "combined_footings",
    )
    soil = rows["foundations/soils/SOIL1"]
    assert (soil.kind, soil.icon, soil.select_key) == ("soil", "soil", "soil:SOIL1")


def test_keys_are_unique() -> None:
    nodes = all_nodes(model_tree(full_project()))
    keys = [n.key for n in nodes]
    assert len(keys) == len(set(keys))
    assert tree_keys(model_tree(full_project())) == set(keys)


def test_reversed_column_range_lists_on_both_storeys() -> None:
    project = full_project()
    column = Column(id="C9", node="N3", storey_from="L1", storey_to="GF", b_mm=400, h_mm=400)
    project = project.model_copy(update={"elements": (*project.elements, column)})
    tree = model_tree(project)
    assert [c.label for c in find(tree, "storey:GF/columns").children] == ["C1", "C2", "C9"]
    assert [c.label for c in find(tree, "storey:L1/columns").children] == ["C1", "C9"]


def test_empty_project() -> None:
    project = Project(meta=full_project().meta, settings=ProjectSettings(name="New job"))
    assert outline(model_tree(project)) == (
        "New job",
        None,
        None,
        [
            ("Grids", None, 0),
            ("Storeys", None, 0),
            (
                "Foundations",
                None,
                0,
                [
                    ("Soil profiles", None, 0),
                    ("Pads", None, 0),
                    ("Strips", None, 0),
                    ("Combined", None, 0),
                    ("Straps", None, 0),
                ],
            ),
        ],
    )


def test_expanded_keys_default_saved_and_pruned() -> None:
    project = full_project()  # sample saves no tree state
    tree = model_tree(project)
    assert expanded_keys(project, tree) == DEFAULT_EXPANDED == ("project", "grids", "storeys")
    saved = project.model_copy(
        update={
            "view": ViewSettings(
                hidden_grid_ids=("G2",), tree_expanded=("grid:G1", "grid:G9", "storey:GF")
            )
        }
    )
    assert expanded_keys(saved, tree) == ("grid:G1", "storey:GF")  # G9 no longer exists
    empty = project.model_copy(update={"view": ViewSettings(tree_expanded=())})
    assert expanded_keys(empty, tree) == ()


def test_repeated_expanded_keys_are_rejected() -> None:
    data = full_project().model_dump()
    data["view"] = {"tree_expanded": ["grids", "grids"]}
    with pytest.raises(ValueError, match="expanded tree node"):
        Project.model_validate(data)
