"""Bar labels never refuse a drawing (founder, 6.4a-2 manual test): the full label within the
25 mm leader cap; else its mark only within the cap, with a bar key row; else the mark only
with a longer leader and a warning; else the mark only at the bar even where it clashes,
flagged as a clash and listed in the warnings. Beams, slabs, columns and footings alike.

`label_crowded_building.json.gz` is the founder's project `building.mtsd` (4 storeys FFL, SFL,
DFL, fth; 159 elements; designed), saved as model JSON with no underlay, no calc traces and
the client and engineer names blanked. Its slab plans refused with "no room for the label
16Y10-S05-250 B1 on the slab plan" before the fallback chain.
"""

import gzip
import itertools
import math
import random
import re
from pathlib import Path

import pytest

from drawings.fixtures import gridded_building
from engine.analysis.dependencies import input_hashes
from engine.analysis.run_results import output_of, with_designs
from engine.analysis.takedown import takedown
from engine.codes import get_code
from engine.design.slab_designer import design_slabs
from engine.detailing.bbs import bar_marks, building_schedule
from engine.detailing.slab_runs import storey_slab_runs
from engine.drawings import beam, column, foundation, slab
from engine.drawings.catalog import DrawingCatalog
from engine.drawings.placement import LEADER_CAP_mm, mark_only, place_label
from engine.drawings.scene import Dimension, Drawing, Leader, Refused, Text, clashes
from engine.loads import commands as load_cmd
from engine.model import commands as cmd
from engine.model.commands import PlanPoint
from engine.model.geometry import Storey
from engine.model.project import Project, new_project, revalidated
from engine.model.settings import ProjectSettings, SlabDetailing
from engine.units import kn_per_m2_to_n_per_mm2
from model.sample import CREATED

FOUNDER = Path(__file__).parents[1] / "fixtures" / "label_crowded_building.json.gz"
RANDOM_PLANS = 40
STEP_WARNING = re.compile(
    r"(?P<full>[^:]+): (?:no clear place; )?shown as (?P<shown>.+?) "
    r"(?:with a leader longer than 25 mm|where it clashes \(highlighted\))"
)


@pytest.fixture(scope="module")
def crowded() -> Project:
    return Project.model_validate_json(gzip.decompress(FOUNDER.read_bytes()))


def test_the_founders_slab_plans_open_every_label_shown_or_keyed(crowded: Project) -> None:
    catalog = DrawingCatalog(crowded)
    assert not [h.reason for h in catalog.heads if h.reason]
    for head in catalog.heads:  # every drawing of the building opens
        catalog.drawing(head.id)
    for plan in ("slab:S1", "slab:S2"):
        d = catalog.drawing(plan)
        key = dict(d.bar_key)
        texts = [i for i in d.views[0].items if isinstance(i, Text) and _is_label(i)]
        assert texts and len(key) > 0
        for w in d.warnings:  # steps 3 and 4 name a keyed label
            if m := STEP_WARNING.fullmatch(w):
                assert key[m["shown"]] == m["full"]
        assert all(t.text in key for t in texts if t.clash)


def test_fallback_panels_keep_their_top_bars_over_continuous_beams(crowded: Project) -> None:
    """The founder's panels are on the simply supported fallback (EC2: "a restrained-panel
    condition is not met"); their nominal top bars over continuous beams were dropped from
    the schedule and the drawings (36 runs). S1's edges B7 and B9 are continuous."""
    code = get_code(crowded.settings.code, crowded.settings.code_settings())
    runs = {(x.slab_id, r.location) for x in storey_slab_runs(crowded, code, "S1") for r in x.runs}
    assert {("S1", "edge_B7"), ("S1", "edge_B9")} <= runs


# --- the chain, step by step ---------------------------------------------------------------


def _chain(succeeds: set[tuple[str, float | None]]) -> tuple[list[str], dict[str, str], list[str]]:
    tried: list[str] = []
    key: dict[str, str] = {}
    warnings: list[str] = []

    def attempt(text: str, cap: float | None) -> bool:
        tried.append(f"{text}@{cap}")
        return (text, cap) in succeeds

    place_label(
        "16Y10-S05-250 B1", "S05 B1", attempt, lambda t: tried.append(f"force {t}"), key, warnings
    )
    return tried, key, warnings


def test_step_1_full_label_within_the_cap() -> None:
    assert _chain({("16Y10-S05-250 B1", LEADER_CAP_mm)}) == (["16Y10-S05-250 B1@25.0"], {}, [])


def test_step_2_mark_only_within_the_cap_with_a_key_row() -> None:
    tried, key, warnings = _chain({("S05 B1", LEADER_CAP_mm)})
    assert tried == ["16Y10-S05-250 B1@25.0", "S05 B1@25.0"]
    assert key == {"S05 B1": "16Y10-S05-250 B1"} and warnings == []


def test_step_3_mark_only_with_a_longer_leader_and_a_warning() -> None:
    tried, key, warnings = _chain({("S05 B1", None)})
    assert tried[-1] == "S05 B1@None" and key == {"S05 B1": "16Y10-S05-250 B1"}
    assert warnings == ["16Y10-S05-250 B1: shown as S05 B1 with a leader longer than 25 mm"]


def test_step_4_mark_only_forced_at_the_bar_with_a_warning() -> None:
    tried, key, warnings = _chain(set())
    assert tried[-1] == "force S05 B1" and key == {"S05 B1": "16Y10-S05-250 B1"}
    assert warnings == [
        "16Y10-S05-250 B1: no clear place; shown as S05 B1 where it clashes (highlighted)"
    ]


def test_a_mark_naming_another_label_gets_a_number() -> None:
    key = {"S05 B1": "12Y10-S05-250 B1"}
    place_label(
        "16Y10-S05-250 B1", "S05 B1", lambda t, c: c is not None and t != "16Y10-S05-250 B1",
        lambda _: None, key, [],
    )  # fmt: skip
    assert key == {"S05 B1": "12Y10-S05-250 B1", "S05 B1 (2)": "16Y10-S05-250 B1"}


@pytest.mark.parametrize(
    ("label", "short"),
    [
        ("16Y10-S05-250 B1", "S05 B1"),
        ("3Y20-B03", "B03"),
        ("26Y8-C03-175", "C03"),
        ("5Y12-F01-250 B1", "F01 B1"),
        ("8Y10-S09-300 T1+B1", "S09 T1+B1"),
        ("S1 – 150 thk", "S1 – 150 thk"),
    ],
)
def test_mark_only(label: str, short: str) -> None:
    assert mark_only(label) == short


# --- step 4 in every drawing kind ----------------------------------------------------------


@pytest.fixture(scope="module")
def building() -> Project:
    return gridded_building()


def _forced(monkeypatch: pytest.MonkeyPatch) -> None:
    """No clear place anywhere: every label goes to step 4."""
    monkeypatch.setattr(slab._Floor, "_free", lambda *_a, **_k: False)
    monkeypatch.setattr(beam._Beam, "_spot", lambda *_a, **_k: None)
    monkeypatch.setattr(column, "_SHIFTS_mm", ())
    monkeypatch.setattr(column, "_FAR_SHIFTS_mm", ())
    monkeypatch.setattr(foundation, "_RADII_mm", ())
    monkeypatch.setattr(foundation, "_FAR_RADII_mm", ())


def test_every_kind_opens_with_forced_labels_flagged_as_clashes(
    building: Project, monkeypatch: pytest.MonkeyPatch
) -> None:
    _forced(monkeypatch)
    catalog = DrawingCatalog(building)
    kinds = set()
    reported: set[str] = set()  # forced labels the clash check finds (most land on lines)
    for head in catalog.heads:
        d = catalog.drawing(head.id)
        labels = [i for v in d.views for i in v.items if isinstance(i, Text) and _is_label(i)]
        forced = [t for t in labels if t.clash]
        if not forced:
            continue
        kinds.add(d.kind)
        for t in forced:
            full = dict(d.bar_key).get(t.text, t.text)
            assert f"{full}: no clear place; shown as {t.text} where it clashes (highlighted)" in (
                d.warnings
            )
        reported |= {t.id for v in d.views for pair in clashes(v) for t in forced if t.id in pair}
    assert reported
    assert kinds == {"beam", "slab", "column", "foundation"}
    assert DrawingCatalog(building).drawing("beam:B1+B2").to_json()["views"]  # still JSON


# --- random slab plans ---------------------------------------------------------------------


def _random_plan(rng: random.Random) -> Project:
    """One storey of nx × ny bays of random spans on columns and beams, slabs of a random
    thickness and load, random slab bar sizes: random panel sizes and bar spacings."""

    def spans() -> list[int]:
        bays = (rng.randrange(1500, 9001, 250) for _ in range(rng.randint(1, 3)))
        return [0, *itertools.accumulate(bays)]

    xs, ys = spans(), spans()
    small, large = sorted(rng.sample([10.0, 12.0, 16.0, 20.0], 2))
    detailing = SlabDetailing(assumed_bar_mm=small, min_bar_mm=small, max_bar_mm=large)
    return _plan(xs, ys, rng.randrange(125, 301, 25), rng.uniform(1.5, 10.0), detailing)


def _plan(
    xs: list[int], ys: list[int], thickness: int, qk_kN_per_m2: float, detailing: SlabDetailing
) -> Project:
    """Bays between grid lines `xs` × `ys` on columns and beams, a slab in each, designed."""
    settings = ProjectSettings(name="plan", slab_detailing=detailing)
    storey = Storey(id="S", name="S", level_mm=0, height_mm=3000)
    p = new_project(settings, CREATED).model_copy(update={"storeys": (storey,)})
    for x, y in itertools.product(xs, ys):
        p = revalidated(cmd.add_column(p, PlanPoint(x, y), "S", "S", 300, 300).project)
    for y in ys:
        for x0, x1 in itertools.pairwise(xs):
            p = revalidated(cmd.add_beam(p, "S", PlanPoint(x0, y), PlanPoint(x1, y)).project)
    for x in xs:
        for y0, y1 in itertools.pairwise(ys):
            p = revalidated(cmd.add_beam(p, "S", PlanPoint(x, y0), PlanPoint(x, y1)).project)
    for (x0, x1), (y0, y1) in itertools.product(itertools.pairwise(xs), itertools.pairwise(ys)):
        at = PlanPoint((x0 + x1) / 2, (y0 + y1) / 2)
        p = revalidated(cmd.add_slab(p, "S", thickness_mm=thickness, at=at).project)
    p = revalidated(load_cmd.set_load_types(p, ["dead", "imposed"]).project)
    slabs = [e.id for e in p.elements if e.kind == "slab"]
    load = kn_per_m2_to_n_per_mm2(qk_kN_per_m2)
    p = revalidated(load_cmd.add_area_loads(p, slabs, "imposed", load).project)
    code = get_code(p.settings.code, p.settings.code_settings())
    out = with_designs(output_of(p, takedown(p, code), input_hashes(p)), design_slabs(p, code))
    return p.model_copy(update={"results": out.results})


def test_a_one_way_bay_meeting_a_two_way_bay_at_its_short_edge_designs() -> None:
    """Found by the random plans: a one-way slab has trace locations at its two supports only,
    so a two-way neighbour across its short edge raised KeyError in the shared top steel step
    (the Design job would have failed). That edge has no top steel in the one-way slab."""
    p = _plan([0, 3000], [0, 9000, 12000], 175, 2.5, SlabDetailing())
    methods = [str(d["method"]) for r in p.results if isinstance(d := r.data.get("design"), dict)]
    assert sorted(methods) == ["one-way strip", "two-way panel"]
    code = get_code(p.settings.code, p.settings.code_settings())
    for builder in slab.slab_builders(p, code, bar_marks(p, code)):
        builder.drawing()


def test_top_bars_cross_the_beam_between_a_one_way_and_a_fallback_two_way_bay() -> None:
    """Founder: S2 (two-way 3000 x 3000, on the Table 3.13 fallback: S1's span across B2 is
    9000) has nominal top steel Y10 @ 300 at B2. It crosses the beam by the continuous-top
    rule, l = the longer span across the edge = 9000: half the bars to 0.3l = 2700 and half
    to max(0.15l, 45 phi) = 1350 from each face (beam 230: face 115 from the centre-line),
    scheduled once (with S2: S1, the one-way bay, has no top steel there). Clear width
    3000 - 2 x 115 = 2770 at 300: 10 bars."""
    p = _plan([0, 3000], [0, 9000, 12000], 175, 2.5, SlabDetailing())
    code = get_code(p.settings.code, p.settings.code_settings())
    over_b2 = [
        (x.slab_id, r.count, r.shape.bar_mm, round(r.x_start_mm), round(r.x_end_mm))
        for x in storey_slab_runs(p, code, "S")
        for r in x.runs
        if r.location == "edge_B2"
    ]
    assert sorted(over_b2) == [("S2", 5, 10.0, -2815, 2815), ("S2", 5, 10.0, -1465, 1465)]
    rows = [
        r for r in building_schedule(p, code, member_types=["slab"]).rows if "S2" in r.member_ids
    ]
    assert sum(r.in_each for r in rows if r.bar_mm == 10.0 and r.shape.code in ("00", "01")) >= 10


def test_random_slab_plans_never_raise_a_layout_error() -> None:
    rng = random.Random(26)
    drawn = 0
    for _ in range(RANDOM_PLANS):
        p = _random_plan(rng)
        code = get_code(p.settings.code, p.settings.code_settings())
        for builder in slab.slab_builders(p, code, bar_marks(p, code)):
            if isinstance(builder, Refused):  # a design or detailing reason, never the layout
                assert "label" not in builder.head().reason, builder.head().reason
                continue
            for scale in (100, 50):  # both slab plan scales (6.5a)
                d: Drawing = builder.drawing({"plan": scale})
                assert d.views[0].scale == scale
                labels = [i for i in d.views[0].items if isinstance(i, Text) and _is_label(i)]
                assert labels
            drawn += 1
    assert drawn >= RANDOM_PLANS // 2


def _is_label(item: Text) -> bool:
    return ":label:" in f":{item.id}:"


def _length(leader: Leader) -> float:
    (x0, y0), (x1, y1) = leader.points[0], leader.points[-1]
    return float(((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5)


def test_zone_figures_keep_off_the_lines_on_the_founders_plans(crowded: Project) -> None:
    """At 1:100 45 to 48 of the 60 zone figures of each plan sat on a bar, a beam or a text;
    they now move to the nearest clear place. The few with none stay (a fifth at most)."""
    catalog = DrawingCatalog(crowded)
    plans = [h.id for h in catalog.heads if h.kind == "slab" and not h.reason]
    assert len(plans) == 3
    for plan in plans:
        view = catalog.drawing(plan, {"plan": 100}).view("plan")
        figures = [i for i in view.items if isinstance(i, Dimension)]
        struck = {i for pair in clashes(view) for i in pair} & {f.id for f in figures}
        assert len(figures) == 60 and len(struck) <= 12, (plan, len(struck))
        for f in figures:  # the figured length is untouched, only where it stands
            assert math.dist(f.start, f.end) * 100 == pytest.approx(float(f.text), abs=0.51)
