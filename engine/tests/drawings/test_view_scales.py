"""View scales (spec 26 step 3, unit 6.5a) on the designed, gridded 4-storey fixture: every view
of every drawing laid out at every scale it offers, with the labels placed again (leaders within
the cap, no layout error) and every dimension's line 1/scale of the length it figures."""

import math
import re

import pytest

from drawings.fixtures import gridded_building
from engine.drawings.catalog import DrawingCatalog
from engine.drawings.placement import LEADER_CAP_mm
from engine.drawings.scales import allowed_scales
from engine.drawings.scene import Dimension, Drawing, Leader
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
    long_ok = any(f"1:{scale}" in w and "longer than 25 mm" in w for w in drawing.warnings)
    for item in view.items:
        if isinstance(item, Leader):  # past the cap only with the fallback's warning
            (x0, y0), (x1, y1) = item.points[0], item.points[-1]
            assert math.hypot(x1 - x0, y1 - y0) <= LEADER_CAP_mm or long_ok, item.id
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
