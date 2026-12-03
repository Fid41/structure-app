"""Designed building beams (spec 18 step 2a): the engineer's bars and link legs, the warning
where two beams' choices meet, suggestion actions, the stored design through the API, the
Beams table and CSV, and the calc sheet with its OUT OF DATE banner."""

import re
import time
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from analysis.test_run_results import HEADERS, TOKEN, opened, saved
from api.test_reports import squash
from design.test_beam_designer import code_of, columns, designed, line_frame
from engine.analysis.dependencies import input_hashes, refresh_status
from engine.analysis.run_results import output_of, with_designs
from engine.analysis.takedown import takedown
from engine.api import create_app
from engine.api.v1.beam_results import beams_csv
from engine.api.v1.grids_storeys import model_view
from engine.design.beam_designer import design_beams
from engine.detailing.bars import BarArrangement
from engine.io.session import ProjectSession
from engine.jobs.runner import design_warnings
from engine.model import commands as cmd
from engine.model.commands import PlanPoint
from engine.model.elements import Beam
from engine.model.project import Project
from engine.model.settings import ProjectSettings
from fixtures.building_4storey import build
from loads.test_self_weight import empty, ok

FOUR_Y20 = {"count": 4, "diameter_mm": 20}
THREE_Y16 = {"count": 3, "diameter_mm": 16}


def with_bars(project: Project, beam_id: str, **bars: Any) -> Project:
    return ok(cmd.set_property(project, [beam_id], "bars", bars))


def beam_of(project: Project, beam_id: str) -> Beam:
    found = next(e for e in project.elements if e.id == beam_id)
    assert isinstance(found, Beam)
    return found


def stored(project: Project) -> Project:
    code = code_of(project)
    result = takedown(project, code)
    output = with_designs(
        output_of(project, result, input_hashes(project)), design_beams(project, code, result)
    )
    return project.model_copy(update={"results": output.results})


# --- the engineer's choices ---------------------------------------------------------------------


def test_bars_and_link_legs_chosen_on_a_beam_are_designed_and_checked() -> None:
    project = with_bars(line_frame("BS8110"), "B1", bottom=FOUR_Y20)
    project = ok(cmd.set_property(project, ["B2"], "link_legs", 3))
    b = designed(project)
    bars = next(s for s in b["B1"].result.steps if s.id == "beam.B1.detailing.span1.bars")
    assert bars.value == "4Y20" and "engineer" in bars.formula
    links = {x.location: x.reinforcement for x in b["B2"].sections if x.kind == "shear"}
    assert all(" 3 legs " in text for text in links.values())
    # kept when the size changes: checked again, never replaced
    deeper = ok(cmd.set_property(project, ["B1"], "h_mm", 700))
    beam = beam_of(deeper, "B1")
    assert beam.bars is not None and beam.bars.bottom is not None
    assert (
        next(x for x in designed(deeper)["B1"].sections if x.location == "span1").reinforcement
        == "4Y20"
    )


def test_choices_that_meet_at_a_support_warn_and_the_designing_beam_wins() -> None:
    project = with_bars(line_frame("BS8110"), "B1", top_end=FOUR_Y20)
    project = with_bars(project, "B2", top_start=THREE_Y16)
    b = designed(project)
    text = "Top bars at C2: B1's 4Y20 used; B2's 3Y16 not used"
    assert b["B1"].warnings == (text,) and b["B2"].warnings == (text,)
    hog = next(x for x in b["B2"].sections if x.location == "supportB")
    assert hog.reinforcement == "4Y20"
    for beam_id in ("B1", "B2"):  # the warning is in both calcs (and the PDF)
        step = next(s for s in b[beam_id].result.steps if s.id.endswith("top_bars_not_used"))
        assert step.formula == text
    results = stored(project).results
    assert design_warnings(results) == 1  # counted once in the job summary


def test_same_choices_on_both_beams_do_not_warn() -> None:
    project = with_bars(line_frame("BS8110"), "B1", top_end=FOUR_Y20)
    project = with_bars(project, "B2", top_start=FOUR_Y20)
    assert designed(project)["B1"].warnings == ()


def test_top_bars_at_a_free_tip_are_reported_not_used() -> None:
    project = columns(empty(), (0, 0), (6000, 0))
    project = ok(cmd.add_beam(project, "S1", PlanPoint(0, 0), PlanPoint(6000, 0), 230, 450))
    tip = cmd.FreeEnd(PlanPoint(9000, 0), 1500)
    project = ok(cmd.add_beam(project, "S1", PlanPoint(6000, 0), tip, 230, 450))
    b = designed(with_bars(project, "B2", top_end=FOUR_Y20))
    ids = {s.id for s in b["B2"].result.steps}
    assert "beam.B2.detailing.supportC.top_bars_not_used" in ids


def test_overrides_are_part_of_the_beam_inputs() -> None:
    project = stored(line_frame("BS8110"))
    changed, marked = refresh_status(with_bars(project, "B1", bottom=FOUR_Y20))
    assert {"B1", "B2"} <= set(marked)  # its whole line
    assert beam_of(changed, "B1").bars is not None
    with pytest.raises(cmd.CommandError, match="bar size must be one of"):
        with_bars(project, "B1", bottom={"count": 3, "diameter_mm": 18})
    with pytest.raises(cmd.CommandError, match="greater than or equal to 2"):
        ok(cmd.set_property(project, ["B1"], "link_legs", 1))


# --- suggestions --------------------------------------------------------------------------------


def failing() -> Project:
    """The parity frame with a 230 × 250 B1: B1 fails."""
    project = ok(cmd.set_property(line_frame("BS8110"), ["B1"], "h_mm", 250))
    return ok(cmd.set_property(project, ["B1"], "b_mm", 230))


def test_every_suggestion_has_an_action_and_applying_it_marks_the_beam() -> None:
    project = stored(failing())
    result = next(r for r in project.results if r.element_id == "B1")
    assert result.status == "fail"
    design = result.data["design"]
    assert isinstance(design, dict) and isinstance(design["suggestions"], list)
    suggestions: list[Any] = design["suggestions"]
    assert suggestions
    for s in suggestions:
        action = s["action"]
        assert action is not None, s
        if s["field"] in ("fcu_MPa", "fck_MPa"):
            assert action == {
                "kind": "settings",
                "field": "bs8110.fcu_MPa",
                "value": s["proposed_value"],
            }
            continue
        # size edits raise every beam that makes the section and is below the proposed size
        # (at support B the smaller of B1 230 × 250 and B2 300 × 600 is used)
        assert action["kind"] == "set_property" and action["element_ids"][0] == "B1"
        applied = ok(
            cmd.set_property(project, action["element_ids"], action["field"], action["value"])
        )
        _, marked = refresh_status(applied)
        assert "B1" in marked
    assert {"h_mm", "b_mm"} <= {s["field"] for s in suggestions}


def test_a_bar_suggestion_sets_that_place_and_keeps_the_other_choices() -> None:
    small = {"count": 2, "diameter_mm": 12}
    project = stored(with_bars(line_frame("BS8110"), "B1", bottom=small, top_end=FOUR_Y20))
    design: Any = next(r for r in project.results if r.element_id == "B1").data["design"]
    bars: Any = next(s for s in design["suggestions"] if s["field"] == "tension_bars")
    value = bars["action"]["value"]
    kept = value["top_end"]  # kept (with the step 4 fields at their defaults)
    assert (kept["count"], kept["diameter_mm"], kept["layer2"]) == (4, 20.0, None)
    assert value["bottom"]["diameter_mm"] >= 12 and value["bottom"] != {
        "count": 2,
        "diameter_mm": 12,
    }
    assert bars["action"]["field"] == "bars" and bars["location"] == "span1"


# --- through the API ---------------------------------------------------------------------------


@pytest.fixture
def client(tmp_path: Path) -> Any:
    project = with_bars(line_frame("BS8110"), "B1", top_end=FOUR_Y20)
    project = with_bars(project, "B2", top_start=THREE_Y16)
    path = saved(tmp_path, project)
    c = TestClient(create_app(TOKEN))
    assert (
        c.post("/api/v1/project/open", json={"path": str(path)}, headers=HEADERS).status_code == 200
    )
    session: ProjectSession = c.app.state.project_session  # type: ignore[attr-defined]
    code = code_of(project)
    result = takedown(session.current().project, code)
    session.apply_run(
        with_designs(
            output_of(session.current().project, result, input_hashes(session.current().project)),
            design_beams(session.current().project, code, result),
        )
    )
    yield c
    c.post("/api/v1/project/close", headers=HEADERS)


def test_design_route_returns_the_stored_design(client: TestClient) -> None:
    body = client.get("/api/v1/results/B1/design", headers=HEADERS).json()
    expected = designed(line_frame_with_choices())["B1"]
    assert [s["id"] for s in body["design"]["steps"]] == [s.id for s in expected.result.steps]
    assert [s["value"] for s in body["design"]["steps"]] == [s.value for s in expected.result.steps]
    assert (body["out_of_date"], body["line"], body["code_label"]) == (
        False,
        "B1+B2",
        "BS 8110 Amd 3",
    )
    assert body["warnings"] == ["Top bars at C2: B1's 4Y20 used; B2's 3Y16 not used"]
    assert [x["reinforcement"] for x in body["sections"]] == [
        x.reinforcement for x in expected.sections
    ]
    spans = body["analysis"]["spans"]
    assert len(spans) == 1 and spans[0]["moment_plot"][0]["x_m"] == 0.0
    assert {p["location"] for p in body["analysis"]["peaks"]} <= {"span1", "supportA", "supportB"}
    assert body["sections"][0]["unit"] == "kN·m"
    assert client.get("/api/v1/results/C1/design", headers=HEADERS).status_code == 404


def line_frame_with_choices() -> Project:
    project = with_bars(line_frame("BS8110"), "B1", top_end=FOUR_Y20)
    return with_bars(project, "B2", top_start=THREE_Y16)


def test_beams_table_and_csv(client: TestClient) -> None:
    rows = client.get("/api/v1/results/beams", headers=HEADERS).json()["rows"]
    expected = designed(line_frame_with_choices())
    assert [r["element_id"] for r in rows] == ["B1", "B2"]
    b1 = rows[0]
    assert (b1["span_text"], b1["size_text"], b1["top_end"], b1["status"]) == (
        "6.00",
        "300×600",
        "4Y20",
        "pass",
    )
    bottom = next(x.reinforcement for x in expected["B1"].sections if x.location == "span1")
    assert b1["bottom"] == bottom and b1["top_start"] == "" and not b1["out_of_date"]
    assert b1["links"].startswith("φ10 2 legs @ ")
    csv = client.get("/api/v1/results/beams.csv", headers=HEADERS)
    assert csv.headers["content-type"] == "text/csv; charset=utf-8"
    assert csv.content.startswith(b"\xef\xbb\xbf")
    text = csv.content.decode("utf-8-sig")
    assert text.startswith("Beams\r\nProject,")
    assert "\r\nB1,B1+B2,Ground,no,6.00,300×600," in text


def test_calc_sheet_prints_the_panel_strings_and_the_banner_when_stale(client: TestClient) -> None:
    fresh = client.post("/api/v1/results/B1/calc-sheet", json={"detail": "full"}, headers=HEADERS)
    assert fresh.status_code == 200 and fresh.content.startswith(b"%PDF")
    text = "".join(p.extract_text() for p in PdfReader(BytesIO(fresh.content)).pages)
    flat = squash(text)
    design = client.get("/api/v1/results/B1/design", headers=HEADERS).json()["design"]
    for step in design["steps"]:  # as the quick beam's panel parity test
        for part in (step["clause"], step["title"], step["formula"], step["substituted"]):
            assert squash(part) in flat, (step["id"], part)
        assert squash(f"={step['value_text']}{step['unit_text']}") in flat, step["id"]
    assert "OUT OF DATE" not in text
    session: ProjectSession = client.app.state.project_session  # type: ignore[attr-defined]
    session.apply("Edit", ok(cmd.set_property(session.current().project, ["B1"], "h_mm", 650)))
    assert client.get("/api/v1/results/B1/design", headers=HEADERS).json()["out_of_date"] is True
    stale = client.post("/api/v1/results/B1/calc-sheet", json={}, headers=HEADERS)
    pages = PdfReader(BytesIO(stale.content)).pages
    assert all("OUT OF DATE: inputs changed since this design" in p.extract_text() for p in pages)
    assert client.get("/api/v1/results/beams", headers=HEADERS).json()["rows"][0]["out_of_date"]


def test_csv_header_block() -> None:
    project = stored(line_frame("BS8110"))
    lines = beams_csv(project, date(2026, 12, 2)).decode("utf-8-sig").split("\r\n")
    assert lines[:5] == [
        "Beams",
        f"Project,{project.settings.name}",
        "Design code,BS 8110-1:1997 + Amd 3 (2007)",
        "Date,2026-12-02",
        "Units,span m; size mm",
    ]


@pytest.mark.timing
def test_autosave_with_15_storeys_designed_is_under_1_s(
    building_15storey: Project, tmp_path: Path
) -> None:
    # founder gate (spec 18 step 2): designs, diagrams and traces of every beam stored
    code = code_of(building_15storey)
    result = takedown(building_15storey, code)
    designs = design_beams(building_15storey, code, result)
    output = with_designs(
        output_of(building_15storey, result, input_hashes(building_15storey)), designs
    )
    session = opened(saved(tmp_path, building_15storey))
    session.apply_run(output)
    beams = sum(1 for r in session.current().project.results if "design" in r.data)
    times = []
    for _ in range(3):
        started = time.perf_counter()
        session.save()
        times.append(time.perf_counter() - started)
    print(f"{beams} beams designed; saves {[round(t, 3) for t in times]} s")
    assert beams == len(designs) > 1000
    assert min(times) < 1.0  # best of 3, as the other timing tests
    session.close()


def bar_sizes(text: str) -> list[float]:
    """Bar sizes in a bars text: "2Y25 / 2Y20 (2 layers)" → [25, 20]."""
    return [float(x) for x in re.findall(r"\d+Y(\d+)", text)]


def designs_of(project: Project) -> list[Any]:
    return [r.data["design"] for r in project.results if "design" in r.data]


def shallow_b1(max_bar_mm: float) -> Project:
    """The real-app case: B1 of the 4-storey building at 230 × 250 (it fails)."""
    project = ok(cmd.set_property(build(), ["B1"], "h_mm", 250))
    data = project.settings.model_dump()
    data["beam_detailing"]["max_main_bar_mm"] = max_bar_mm
    return stored(project.model_copy(update={"settings": ProjectSettings.model_validate(data)}))


def test_the_largest_main_bar_setting_limits_selection_and_suggestions() -> None:
    project = shallow_b1(25)
    designs = designs_of(project)
    for design in designs:
        for x in design["sections"]:
            if x["kind"] != "shear":
                assert all(d <= 25 for d in bar_sizes(x["reinforcement"])), x
        for s in design["suggestions"]:
            if s["field"] == "tension_bars":
                assert all(d <= 25 for d in bar_sizes(s["proposed_value"])), s
    b1 = next(r for r in project.results if r.element_id == "B1")
    assert b1.status == "fail"
    messages = [s["message"] for d in designs for s in d["suggestions"]]
    assert messages and not any("Y40" in m or "Y32" in m for m in messages)
    # With the limit at 40, support B of B3 (As,req 1479 mm² > 3Y25 in one layer) takes 2Y32
    # and passes. (B1 is no longer offered 2Y40 at 40: with d settled on Y40 bars, d 190 mm,
    # the arrangement does not pass; founder 2026-12-02.)
    data = build().settings.model_dump()
    data["beam_detailing"]["max_main_bar_mm"] = 40
    raised = build().model_copy(update={"settings": ProjectSettings.model_validate(data)})
    b3 = designed(raised)["B3"]
    assert b3.result.status == "pass"
    support = next(x for x in b3.sections if x.location == "supportB")
    assert support.reinforcement == "2Y32"


def test_beams_are_listed_in_natural_element_order() -> None:
    # the real-app check: a re-designed beam moved to the end; now B1, B2, …, B10, B11
    project = shallow_b1(25)
    moved = project.model_copy(update={"results": (*project.results[1:], project.results[0])})
    lines = beams_csv(moved, date(2026, 12, 2)).decode("utf-8-sig").split("\r\n")
    ids = [line.split(",")[0] for line in lines[7:] if line]
    assert ids == [f"B{i}" for i in range(1, 49)]


# --- typed bar labels (spec 18 step 4b) ----------------------------------------------------


def test_a_typed_label_is_stored_designed_and_shown() -> None:
    project = ok(cmd.set_property(line_frame("BS8110"), ["B1"], "bars", {"bottom": "3Y25/2Y16"}))
    choice = beam_of(project, "B1").bars
    assert choice is not None and choice.bottom is not None
    assert choice.bottom.arrangement() == BarArrangement(3, 25.0, layer2=BarArrangement(2, 16.0))
    view = next(b for b in model_view(project).beams if b.id == "B1")
    assert view.bars_text.bottom == "3Y25 / 2Y16 (2 layers)"
    assert (view.bars_text.top_start, view.bars_text.top_end) == (None, None)
    design = designed(project)["B1"]
    span = next(x for x in design.sections if x.location == "span1")
    assert span.reinforcement == "3Y25 / 2Y16 (2 layers)"
    bars_step = next(s for s in design.result.steps if s.id.endswith("detailing.span1.bars"))
    assert "engineer's arrangement" in bars_step.formula
    # mixed sizes in one layer, spaces optional
    mixed = ok(cmd.set_property(project, ["B1"], "bars", {"bottom": "2Y25+1Y20"}))
    mixed_view = next(b for b in model_view(mixed).beams if b.id == "B1")
    assert mixed_view.bars_text.bottom == "2Y25 + 1Y20"


@pytest.mark.parametrize(
    ("label", "message"),
    [
        ("3Y14", "bar size 14"),
        ("3H20", "must use Y"),
        ("2Y25 / 3Y20", "no more bars than the first"),
        ("3Y25 +", "not a bars label"),
    ],
)
def test_a_bad_label_is_refused_with_its_reason(label: str, message: str) -> None:
    with pytest.raises(cmd.CommandError, match=message):
        cmd.set_property(line_frame("BS8110"), ["B1"], "bars", {"bottom": label})


def test_labels_use_the_project_bar_letter() -> None:
    data = line_frame("BS8110").settings.model_dump()
    data["bs8110"]["fy_MPa"] = 250.0
    mild = line_frame("BS8110").model_copy(
        update={"settings": ProjectSettings.model_validate(data)}
    )
    project = ok(cmd.set_property(mild, ["B1"], "bars", {"top_end": "3R20"}))
    view = next(b for b in model_view(project).beams if b.id == "B1")
    assert view.bars_text.top_end == "3R20"
    with pytest.raises(cmd.CommandError, match="must use R"):
        cmd.set_property(mild, ["B1"], "bars", {"top_end": "3Y20"})


def test_a_typed_two_layer_choice_shows_in_the_table_csv_panel_and_pdf(tmp_path: Path) -> None:
    typed = ok(cmd.set_property(line_frame("BS8110"), ["B1"], "bars", {"bottom": "3Y25/2Y16"}))
    c = TestClient(create_app(TOKEN))
    path = saved(tmp_path, typed)
    assert c.post("/api/v1/project/open", json={"path": str(path)}, headers=HEADERS).is_success
    session: ProjectSession = c.app.state.project_session  # type: ignore[attr-defined]
    project, code = session.current().project, code_of(typed)
    result = takedown(project, code)
    session.apply_run(
        with_designs(
            output_of(project, result, input_hashes(project)),
            design_beams(project, code, result),
        )
    )
    label = "3Y25 / 2Y16 (2 layers)"
    rows = c.get("/api/v1/results/beams", headers=HEADERS).json()["rows"]
    assert next(r for r in rows if r["element_id"] == "B1")["bottom"] == label
    csv_text = c.get("/api/v1/results/beams.csv", headers=HEADERS).content.decode("utf-8-sig")
    assert label in csv_text
    panel = c.get("/api/v1/results/B1/design", headers=HEADERS).json()
    span = next(x for x in panel["sections"] if x["location"] == "span1")
    assert span["reinforcement"] == label
    pdf = c.post("/api/v1/results/B1/calc-sheet", json={"detail": "full"}, headers=HEADERS)
    text = "".join(p.extract_text() for p in PdfReader(BytesIO(pdf.content)).pages)
    assert squash(label) in squash(text)
    c.post("/api/v1/project/close", headers=HEADERS)
