"""View scales (spec 26 step 3, unit 6.5a) on the designed, gridded 4-storey fixture: every view
of every drawing laid out at every scale it offers, with the labels placed again (leaders within
the cap, no layout error) and every dimension's line 1/scale of the length it figures."""

import math
import re

import pytest

from drawings.fixtures import gridded_building
from engine.drawings.catalog import DrawingCatalog
from engine.drawings.placement import (
    LEADER_CAP_mm,
    long_leaders,
    member_outlines,
    outside_mm,
)
from engine.drawings.scales import allowed_scales
from engine.drawings.scene import Dimension, Drawing, Leader, Polyline, View, clashes
from engine.model.project import Project

FIGURE = re.compile(r"^\d+$")  # a length in mm, as the builders figure it


@pytest.fixture(scope="module")
def catalog() -> DrawingCatalog:
    project: Project = gridded_building()
    return DrawingCatalog(project)


def _check(drawing: Drawing, view_id: str, scale: int) -> int:
    """The view is at `scale`, its leaders within the cap (or warned), and each figured
    dimension's line is its value / scale (figures are whole mm). Returns the dims checked."""
    view = drawing.view(view_id)
    assert view.scale == scale
    checked = 0
    long_ok = any("with a leader longer than 25 mm" in w for w in drawing.warnings)
    member = drawing.kind in ("beam", "column")  # founder: only the run outside the member
    outlines = member_outlines(view.items) if member else []
    for item in view.items:
        if isinstance(item, Leader):  # past the cap only with the fallback's warning
            length = outside_mm(item.points[0], item.points[-1], outlines)
            assert length <= LEADER_CAP_mm + 1e-6 or long_ok, (item.id, round(length, 2))
        if isinstance(item, Dimension) and FIGURE.match(item.text):
            (ax, ay), (bx, by) = item.start, item.end
            paper = math.hypot(bx - ax, by - ay)
            assert paper * scale == pytest.approx(float(item.text), abs=0.5 + 1e-6), item.id
            checked += 1
    return checked


def test_every_view_at_every_offered_scale(catalog: DrawingCatalog) -> None:
    dims = 0
    for head in catalog.heads:
        if head.reason:
            continue
        for view in catalog.drawing(head.id).views:
            for scale in allowed_scales(head.kind, view.id):
                drawing = catalog.drawing(head.id, {view.id: scale})
                dims += _check(drawing, view.id, scale)
                others = {v.id: v.scale for v in catalog.drawing(head.id).views}
                for other in drawing.views:  # the other views keep their default
                    if other.id != view.id:
                        assert other.scale == others[other.id]
    assert dims > 100


def test_no_text_is_struck_at_1_to_100(catalog: DrawingCatalog) -> None:
    """Beam support names stand beside a stub too narrow for them (300 mm is 3 mm on paper),
    and no zone figure of a slab plan sits on a line."""
    for head in catalog.heads:
        if head.kind in ("beam", "slab"):
            view_id = "elevation" if head.kind == "beam" else "plan"
            assert clashes(catalog.drawing(head.id, {view_id: 100}).view(view_id)) == [], head.id


def test_a_scale_change_lays_the_labels_out_again(catalog: DrawingCatalog) -> None:
    at_50 = catalog.drawing("beam:B1+B2")
    at_100 = catalog.drawing("beam:B1+B2", {"elevation": 100})
    label = "label:span1:bottom:1"

    def where(d: Drawing) -> tuple[float, float]:
        item = next(i for i in d.view("elevation").items if i.id == label)
        assert hasattr(item, "at")
        at: tuple[float, float] = item.at
        return at

    assert where(at_50) != where(at_100)  # placed again, not scaled
    bounds_50, bounds_100 = at_50.view("elevation").bounds(), at_100.view("elevation").bounds()
    assert bounds_100[2] - bounds_100[0] < bounds_50[2] - bounds_50[0]
    assert at_50.view("section:span1") == at_100.view("section:span1")  # untouched


def test_no_leader_is_past_the_cap_at_the_default_scales(catalog: DrawingCatalog) -> None:
    for head in catalog.heads:
        if not head.reason:
            drawing = catalog.drawing(head.id)
            assert not [
                w for w in drawing.warnings if "leaders longer" in w or "leader longer" in w
            ]


def test_each_set_of_scales_is_laid_out_once(catalog: DrawingCatalog) -> None:
    one = catalog.drawing("column:C2", {"elevation": 100})
    assert catalog.drawing("column:C2", {"elevation": 100}) is one
    assert catalog.drawing("column:C2") is not one
    assert catalog.default_scales("column:C2")["elevation"] == 50


def test_the_1_to_20_elevation_that_warned_now_passes(catalog: DrawingCatalog) -> None:
    """6.5a warned "Elevation at 1:20: 6 leaders longer than 25 mm"; the leaders' run inside the
    beam is free (founder), so nothing is past the cap outside it."""
    for drawing_id in ("beam:B1+B2", "column:C2"):
        drawing = catalog.drawing(drawing_id, {"elevation": 20})
        assert not [w for w in drawing.warnings if "outside the member" in w], drawing_id
        view = drawing.view("elevation")
        outlines = member_outlines(view.items)
        leaders = [i for i in view.items if isinstance(i, Leader)]
        full = max(math.dist(i.points[0], i.points[-1]) for i in leaders)
        assert full > LEADER_CAP_mm  # long, but mostly inside the member
        assert max(outside_mm(i.points[0], i.points[-1], outlines) for i in leaders) <= 25.0


def test_a_long_leader_outside_the_member_still_warns() -> None:
    beam = Polyline(
        "outline:B1",
        "concrete",
        ((0.0, 0.0), (100.0, 0.0), (100.0, -20.0), (0.0, -20.0)),
        closed=True,
    )
    inside_mostly = Leader("leader:a", ((50.0, 10.0), (50.0, -18.0)))  # 10 outside, 18 inside
    far_out = Leader("leader:b", ((50.0, 40.0), (50.0, -10.0)))  # 40 outside
    assert outside_mm((50.0, 10.0), (50.0, -18.0), [beam.points]) == pytest.approx(10.0)
    assert outside_mm((50.0, 40.0), (50.0, -10.0), [beam.points]) == pytest.approx(40.0)
    assert outside_mm((-30.0, -10.0), (130.0, -10.0), [beam.points]) == pytest.approx(60.0)
    quiet = View("elevation", "Elevation", 20, (beam, inside_mostly))
    assert long_leaders([quiet]) == []
    loud = View("elevation", "Elevation", 20, (beam, inside_mostly, far_out))
    assert long_leaders([loud]) == [
        "Elevation at 1:20: 1 leader runs more than 25 mm outside the member; "
        "a smaller scale shortens them"
    ]
