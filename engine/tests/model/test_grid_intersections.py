"""Grid intersections for snapping (spec 09 step 4). Expected points are hand calculations."""

import pytest

from engine.model.geometry import Grid, GridLine
from engine.model.grid_intersections import Intersection, LineRef, grid_intersections

ABS_mm = 1e-6


def grid(grid_id: str, *lines: tuple[str, str, float], angle: float = 0.0, **origin: float) -> Grid:
    return Grid(
        id=grid_id,
        grid_type="orthogonal" if angle == 0 else "skewed",
        angle_deg=angle,
        lines=tuple(GridLine(label=lb, axis=ax, offset_mm=off) for lb, ax, off in lines),  # type: ignore[arg-type]
        **origin,
    )


def summary(found: tuple[Intersection, ...]) -> list[tuple[str, tuple[float, float], list[str]]]:
    return [
        (
            i.label,
            (round(i.point.x_mm, 3), round(i.point.y_mm, 3)),
            [f"{s.grid_id}:{s.line_label}" for s in i.sources],
        )
        for i in found
    ]


# G1: x lines A 0, B 6000 (drawn y -1500..6000); y lines 1 0, 2 4500 (drawn x -1500..7500).
G1 = grid("G1", ("A", "x", 0), ("B", "x", 6000), ("1", "y", 0), ("2", "y", 4500))


def test_every_x_line_crosses_every_y_line_within_a_grid() -> None:
    assert summary(grid_intersections([G1])) == [
        ("A/1", (0, 0), ["G1:A", "G1:1"]),
        ("A/2", (0, 4500), ["G1:A", "G1:2"]),
        ("B/1", (6000, 0), ["G1:B", "G1:1"]),
        ("B/2", (6000, 4500), ["G1:B", "G1:2"]),
    ]


def test_skewed_grid_hand_calc() -> None:
    # θ 30°, origin (1000, 2000); B at u 6000, 2 at v 4000:
    # x = 1000 + 6000 cos30 - 4000 sin30 = 4196.152; y = 2000 + 6000 sin30 + 4000 cos30 = 8464.102
    skewed = grid(
        "G2",
        ("A", "x", 0),
        ("B", "x", 6000),
        ("1", "y", 0),
        ("2", "y", 4000),
        angle=30,
        origin_x_mm=1000,
        origin_y_mm=2000,
    )
    b2 = next(i for i in grid_intersections([skewed]) if i.label == "B/2")
    assert b2.point.x_mm == pytest.approx(4196.152422, abs=ABS_mm)
    assert b2.point.y_mm == pytest.approx(8464.101615, abs=ABS_mm)


def test_lines_on_one_axis_only_do_not_intersect() -> None:
    assert grid_intersections([grid("G1", ("A", "x", 0), ("B", "x", 6000))]) == ()
    assert grid_intersections([]) == ()


def test_between_grids_only_where_both_drawn_lines_meet() -> None:
    # G2 at (3000, 2000), one x line P: x = 3000, drawn y 2000 - 1500 .. 2000 + 11500
    # (no y lines: 10 m default + overhang). It crosses G1 line 2 (y 4500, drawn x -1500..7500)
    # at (3000, 4500); G1 line 1 (y 0) lies below P's drawn start (y 500): no crossing.
    # G1's x lines are parallel to P: no crossing.
    g2 = grid("G2", ("P", "x", 0), origin_x_mm=3000, origin_y_mm=2000)
    found = summary(grid_intersections([G1, g2]))
    assert found[:4] == summary(grid_intersections([G1]))
    assert found[4:] == [("G1 2 × G2 P", (3000, 4500), ["G1:2", "G2:P"])]


def test_skewed_crossing_between_grids() -> None:
    # G2 skewed 45° at the origin, one x line P (u 0) drawn along v from -1500 to 11500,
    # i.e. the line y = -x for v in that range: points (-v sin45, v cos45).
    # G1 line 2 (y 4500): v = 4500 / cos45 = 6363.961, x = -4500 (outside G1 2's drawn
    # x -1500..7500) -> no crossing. G1 line 1 (y 0) at v = 0: (0, 0), inside both.
    g2 = grid("G2", ("P", "x", 0), angle=45)
    cross = [i for i in grid_intersections([G1, g2]) if "G2" in i.label or len(i.sources) > 2]
    assert summary(tuple(cross)) == [("A/1", (0, 0), ["G1:A", "G1:1", "G2:P"])]


def test_coincident_points_merge_with_every_source() -> None:
    # G2 at (6000, 0): P is x = 6000 (on top of G1 B, parallel: no crossing) and crosses G1
    # lines 1 and 2 at B/1 and B/2, which merge.
    g2 = grid("G2", ("P", "x", 0), origin_x_mm=6000)
    assert summary(grid_intersections([G1, g2])) == [
        ("A/1", (0, 0), ["G1:A", "G1:1"]),
        ("A/2", (0, 4500), ["G1:A", "G1:2"]),
        ("B/1", (6000, 0), ["G1:B", "G1:1", "G2:P"]),
        ("B/2", (6000, 4500), ["G1:B", "G1:2", "G2:P"]),
    ]


def test_points_just_over_the_merge_tolerance_stay_apart() -> None:
    g2 = grid("G2", ("P", "x", 0), origin_x_mm=6001.5)  # 1.5 mm from G1 B
    labels = [i.label for i in grid_intersections([G1, g2])]
    assert labels == ["A/1", "A/2", "B/1", "B/2", "G1 1 × G2 P", "G1 2 × G2 P"]


def test_sources_are_line_refs() -> None:
    first = grid_intersections([G1])[0]
    assert first.sources == (LineRef("G1", "A"), LineRef("G1", "1"))
