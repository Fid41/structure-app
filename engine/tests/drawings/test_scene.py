"""Scene geometry checks used to place labels (spec 26): a line crossing a box, dimension
figure boxes, and the clash check every drawing test relies on."""

import pytest

from engine.drawings.edits import edited
from engine.drawings.placement import Board
from engine.drawings.scene import (
    Dimension,
    Drawing,
    Leader,
    Polyline,
    Text,
    View,
    clashes,
    segment_hits_box,
)
from engine.model.drawing_edits import DimensionMove, DrawingEdit


def test_segment_hits_box() -> None:
    box = (0.0, 0.0, 10.0, 5.0)
    assert segment_hits_box(((-5.0, 2.0), (15.0, 2.0)), box)  # through
    assert segment_hits_box(((2.0, 2.0), (3.0, 3.0)), box)  # inside
    assert segment_hits_box(((-1.0, -1.0), (1.0, 1.0)), box)  # into a corner
    assert not segment_hits_box(((-5.0, 6.0), (15.0, 6.0)), box)  # above
    assert not segment_hits_box(((11.0, -5.0), (20.0, 10.0)), box)  # beside, sloping


def test_dimension_figure_sits_over_its_line() -> None:
    """Horizontal 0 → 20 mm, line 1.5 above: figure centred at x 10, 0.5 + 1.0 over the line;
    vertical: the box turns with it."""
    flat = Dimension("d", (0.0, 0.0), (20.0, 0.0), 1.5, "1350")
    assert flat.line() == ((0.0, 1.5), (20.0, 1.5))
    assert flat.text_centre() == pytest.approx((10.0, 3.0))
    x0, y0, x1, y1 = flat.text_box()
    assert (y1 - y0) == pytest.approx(2.0) and (x1 - x0) > 2.0
    up = Dimension("d", (0.0, 0.0), (0.0, 20.0), 0.0, "1350")
    u0, v0, u1, v1 = up.text_box()
    assert (u1 - u0) == pytest.approx(2.0) and (v1 - v0) == pytest.approx(x1 - x0)


def test_clashes_report_a_crossed_label_but_not_its_own_leader() -> None:
    label = Text("label:a", "2Y20-B01", (0.0, 0.0))
    x0, y0, x1, y1 = label.box()
    own = Leader("leader:a", ((x0, y0), (-10.0, -10.0)))
    across = Polyline("bar:b", "bar", ((x0 - 1, (y0 + y1) / 2), (x1 + 1, (y0 + y1) / 2)))
    assert clashes(View("v", "v", 50, (label, own))) == []
    assert clashes(View("v", "v", 50, (label, own, across))) == [("label:a", "bar:b")]
    other = Text("label:c", "1Y20-B03", (x0 + 1.0, y0 + 0.5))
    assert clashes(View("v", "v", 50, (label, other))) == [("label:a", "label:c")]


def test_board_refuses_a_spot_on_a_line_or_a_leader_across_a_text() -> None:
    board = Board()
    board.add(Polyline("bar:b", "bar", ((0.0, 5.0), (50.0, 5.0))))
    board.add(Text("label:a", "X", (20.0, 20.0)))
    assert not board.clear((10.0, 4.0, 15.0, 6.0))  # on the bar
    assert board.clear((10.0, 8.0, 15.0, 10.0))
    assert not board.clear((10.0, 8.0, 15.0, 10.0), ((20.8, 10.0), (20.8, 30.0)))  # across "X"


def test_view_bounds_take_in_lines_ticks_and_turned_texts() -> None:
    view = View(
        "v", "V", 50,
        (
            Polyline("p", "concrete", ((0.0, 0.0), (40.0, 0.0))),
            Text("t", "AB", (50.0, 0.0), height_mm=2.5, angle_deg=90.0),
            Dimension("d", (0.0, 0.0), (40.0, 0.0), -8.0, "2000"),
        ),
    )  # fmt: skip
    x0, y0, x1, y1 = view.bounds()
    width = Text("t", "AB", (0.0, 0.0), height_mm=2.5).width_mm
    assert x1 == pytest.approx(50.0)  # the turned text rises from its baseline point
    assert y1 == pytest.approx(width)
    assert x0 == pytest.approx(0.0)  # the polyline and the tick across the line's start
    assert y0 < -8.0  # the dimension line 8 mm below, its tick and figure further


def test_break_line_zig_zags_in_its_middle() -> None:
    from engine.drawings.scene import break_line

    points = break_line((0.0, 0.0), (12.0, 0.0))
    assert points[0] == (0.0, 0.0) and points[-1] == (12.0, 0.0)
    assert len(points) == 6
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    assert xs == sorted(xs)  # it runs along the line
    assert max(ys) == pytest.approx(1.2) and min(ys) == pytest.approx(-1.2)  # zig either side
    assert all(5.0 <= x <= 7.0 for x in xs[1:-1])  # in the middle
    short = break_line((0.0, 0.0), (0.0, 2.0))  # a narrow stub: the zig stays inside it
    assert max(abs(p[0]) for p in short) == pytest.approx(0.5)


def test_an_engineers_move_adds_to_a_figure_the_engine_moved() -> None:
    """A move is the total from the engine's own position, along the line as across it."""
    figure = Dimension("dim:a", (0.0, 0.0), (10.0, 0.0), 1.5, "1000", along_mm=7.0)
    view = View("plan", "Plan", 100, (figure,))
    drawing = Drawing("slab:L1", "slab", "S", ("S",), (), (view,), ())
    move = DimensionMove(item_id="dim:a", offset_mm=2.0, along_mm=-3.0)
    out = edited(drawing, DrawingEdit(drawing_id="slab:L1", dimensions=(move,)), None)
    moved = out.view("plan").items[0]
    assert isinstance(moved, Dimension) and moved.moved
    assert (moved.offset_mm, moved.along_mm) == (3.5, 4.0)
