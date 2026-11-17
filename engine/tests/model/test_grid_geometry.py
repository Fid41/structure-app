"""Plan geometry of grids for the canvas (spec 09 step 3, unit 3.5a).

Expected points are hand calculations: world = origin + u·(cos θ, sin θ) + v·(-sin θ, cos θ),
lines spanning the other axis' lines plus the 1500 mm overhang (founder practice value).
"""

import math

import pytest

from engine.model.geometry import Grid, GridLine
from engine.model.grid_geometry import (
    GRID_LONE_AXIS_MIN_LENGTH_mm,
    GRID_OVERHANG_mm,
    GridGeometry,
    LineGeometry,
    Point,
    grid_geometry,
    plan_extent,
)

ABS_mm = 1e-6


def grid(*lines: tuple[str, str, float], angle_deg: float = 0.0, **origin: float) -> Grid:
    return Grid(
        id="G1",
        grid_type="orthogonal" if angle_deg == 0 else "skewed",
        angle_deg=angle_deg,
        lines=tuple(GridLine(label=lb, axis=ax, offset_mm=off) for lb, ax, off in lines),  # type: ignore[arg-type]
        **origin,
    )


def ends(line: LineGeometry) -> tuple[tuple[float, float], tuple[float, float]]:
    return (line.start.x_mm, line.start.y_mm), (line.end.x_mm, line.end.y_mm)


def close(point: Point, x_mm: float, y_mm: float) -> bool:
    return point.x_mm == pytest.approx(x_mm, abs=ABS_mm) and point.y_mm == pytest.approx(
        y_mm, abs=ABS_mm
    )


ORTHOGONAL = grid(
    ("A", "x", 0), ("B", "x", 6000), ("C", "x", 12000), ("1", "y", 0), ("2", "y", 4500)
)


def test_practice_values() -> None:
    assert GRID_OVERHANG_mm == 1500.0
    assert GRID_LONE_AXIS_MIN_LENGTH_mm == 10_000.0


def test_orthogonal_lines_span_the_other_axis_plus_the_overhang() -> None:
    lines = grid_geometry(ORTHOGONAL).lines
    assert [line.label for line in lines] == ["A", "B", "C", "1", "2"]
    assert ends(lines[0]) == ((0, -1500), (0, 6000))
    assert ends(lines[2]) == ((12000, -1500), (12000, 6000))
    assert ends(lines[3]) == ((-1500, 0), (13500, 0))
    assert ends(lines[4]) == ((-1500, 4500), (13500, 4500))
    assert (lines[0].direction.x, lines[0].direction.y) == (0, 1)
    assert (lines[3].direction.x, lines[3].direction.y) == (1, 0)


def test_orthogonal_dimension_rows() -> None:
    rows = grid_geometry(ORTHOGONAL).dimensions
    assert [(r.axis, r.kind, r.row) for r in rows] == [
        ("x", "bays", 0),
        ("x", "overall", 1),
        ("y", "bays", 0),  # one bay on y: no overall
    ]
    bays_x, overall_x, bays_y = rows
    assert [(p.x_mm, p.y_mm) for p in bays_x.points] == [(0, -1500), (6000, -1500), (12000, -1500)]
    assert bays_x.lengths_mm == (6000, 6000)
    assert (bays_x.direction.x, bays_x.direction.y) == (1, 0)
    assert (bays_x.outward.x, bays_x.outward.y) == (0, -1)
    assert bays_x.text_angle_deg == 0
    assert [(p.x_mm, p.y_mm) for p in overall_x.points] == [(0, -1500), (12000, -1500)]
    assert overall_x.lengths_mm == (12000,)
    assert [(p.x_mm, p.y_mm) for p in bays_y.points] == [(-1500, 0), (-1500, 4500)]
    assert bays_y.lengths_mm == (4500,)
    assert (bays_y.direction.x, bays_y.direction.y) == (0, 1)
    assert (bays_y.outward.x, bays_y.outward.y) == (-1, 0)
    assert bays_y.text_angle_deg == 90


def test_skewed_grid_hand_calc() -> None:
    # θ = 30°, origin (1000, 2000); x lines u = 0, 6000; y lines v = 0, 4000.
    # cos 30° = 0.8660254, sin 30° = 0.5. Line B: u = 6000, v from -1500 to 5500.
    # start x = 1000 + 6000(0.8660254) - 1500(-0.5) = 6946.152; y = 2000 + 3000 - 1299.038
    # end   x = 1000 + 5196.152 + 5500(-0.5) = 3446.152;   y = 5000 + 4763.140
    # Line 2: v = 4000, u from -1500 to 7500: start x = 1000 - 1299.038 - 2000 = -2299.038,
    # y = 2000 - 750 + 3464.102 = 4714.102.
    skewed = grid(
        ("A", "x", 0),
        ("B", "x", 6000),
        ("1", "y", 0),
        ("2", "y", 4000),
        angle_deg=30,
        origin_x_mm=1000,
        origin_y_mm=2000,
    )
    geometry = grid_geometry(skewed)
    b, line_2 = geometry.lines[1], geometry.lines[3]
    assert close(b.start, 6946.152422, 3700.961894)
    assert close(b.end, 3446.152422, 9763.139720)
    assert close(line_2.start, -2299.038106, 4714.101615)
    assert math.dist(*ends(b)) == pytest.approx(7000)
    assert (b.direction.x, b.direction.y) == pytest.approx((-0.5, math.sqrt(3) / 2))
    rows = geometry.dimensions
    assert [(r.axis, r.kind) for r in rows] == [("x", "bays"), ("y", "bays")]
    assert rows[0].text_angle_deg == pytest.approx(30)
    assert (rows[0].outward.x, rows[0].outward.y) == pytest.approx((0.5, -math.sqrt(3) / 2))
    assert rows[1].text_angle_deg == pytest.approx(-60)  # 120° turned to read upright
    assert (rows[1].outward.x, rows[1].outward.y) == pytest.approx((-math.sqrt(3) / 2, -0.5))
    assert close(rows[0].points[1], b.start.x_mm, b.start.y_mm)


@pytest.mark.parametrize(
    ("angle_deg", "x_angle", "y_angle"),
    [(-30, -30, 60), (80, 80, -10), (-80, -80, 10), (45, 45, -45)],
)
def test_text_angles_stay_readable(angle_deg: float, x_angle: float, y_angle: float) -> None:
    rows = grid_geometry(
        grid(("A", "x", 0), ("B", "x", 5000), ("1", "y", 0), ("2", "y", 5000), angle_deg=angle_deg)
    ).dimensions
    assert rows[0].text_angle_deg == pytest.approx(x_angle)
    assert rows[1].text_angle_deg == pytest.approx(y_angle)


@pytest.mark.parametrize(
    ("x_offsets", "y_offsets", "x_line_span"),
    [
        ([0, 8000], [], (-1500, 11500)),  # own span 8 m < 10 m default
        ([0, 20000], [], (-1500, 21500)),  # own span 20 m
        ([5000], [], (-1500, 11500)),  # single line: own span 0
        ([0, 6000], [-3000], (-4500, 11500)),  # one y line below the origin widens it
        ([0, 6000], [2000], (-1500, 11500)),  # one y line inside the default span
        ([0, 6000], [14000], (-1500, 15500)),  # one y line above the default span
    ],
)
def test_lone_axis_default_length(
    x_offsets: list[float], y_offsets: list[float], x_line_span: tuple[float, float]
) -> None:
    lines = [(f"X{i}", "x", o) for i, o in enumerate(x_offsets)]
    lines += [(f"Y{i}", "y", o) for i, o in enumerate(y_offsets)]
    geometry = grid_geometry(grid(*lines))
    x_lines = [line for line in geometry.lines if line.axis == "x"]
    for line, offset in zip(x_lines, x_offsets, strict=True):
        assert ends(line) == ((offset, x_line_span[0]), (offset, x_line_span[1]))


def test_lone_y_line_spans_the_x_lines() -> None:
    lines = grid_geometry(grid(("A", "x", 0), ("B", "x", 6000), ("1", "y", 2000))).lines
    assert ends(lines[2]) == ((-1500, 2000), (7500, 2000))


def test_no_dimensions_with_fewer_than_two_lines() -> None:
    assert grid_geometry(grid(("A", "x", 0), ("1", "y", 0))).dimensions == ()
    assert grid_geometry(grid()).lines == ()


def test_plan_extent_covers_every_grid() -> None:
    other = grid(("P", "x", 0), ("Q", "x", 3000), origin_x_mm=20000, origin_y_mm=-5000)
    extent = plan_extent([grid_geometry(ORTHOGONAL), grid_geometry(other)])
    assert extent is not None
    # other: x lines at x 20000, 23000, from y -5000 - 1500 to -5000 + 11500
    assert (extent.min_x_mm, extent.min_y_mm, extent.max_x_mm, extent.max_y_mm) == (
        -1500,
        -6500,
        23000,
        6500,
    )


def test_plan_extent_is_none_without_lines() -> None:
    assert plan_extent([]) is None
    assert plan_extent([GridGeometry((), ())]) is None
    assert plan_extent([grid_geometry(grid())]) is None
