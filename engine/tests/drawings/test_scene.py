"""Scene geometry checks used to place labels (spec 26): a line crossing a box, dimension
figure boxes, and the clash check every drawing test relies on."""

import pytest

from engine.drawings.placement import Board
from engine.drawings.scene import Dimension, Leader, Polyline, Text, View, clashes, segment_hits_box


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
