"""Undo / redo history (spec 10 step 1a): snapshot undo of the model, view and results kept,
capped at 100 entries, cleared with the session, every model edit recorded."""

from pathlib import Path

import pytest

from engine.io.history import (
    HISTORY_MAX_ENTRIES,
    MODEL_FIELDS,
    History,
    HistoryError,
    HistoryState,
    model_changed,
    model_state,
)
from engine.io.project_store import open_project
from engine.io.session import ProjectSession
from engine.model.elements import Column
from engine.model.geometry import Grid, GridLine
from engine.model.project import ElementResult, Project, ViewSettings
from model.sample import full_project

from .test_session import Clock, project_file, renamed


def with_column(project: Project, column_id: str = "C9") -> Project:
    column = Column(id=column_id, node="N3", storey_from="GF", storey_to="GF", b_mm=230, h_mm=230)
    return project.model_copy(update={"elements": (*project.elements, column)})


def with_result(project: Project, element_id: str) -> Project:
    result = ElementResult(element_id=element_id, status="pass", input_hash="h")
    return project.model_copy(update={"results": (*project.results, result)})


def with_view(project: Project, view: ViewSettings) -> Project:
    return project.model_copy(update={"view": view})


# --- History (pure) ----------------------------------------------------------------------


def test_model_fields_leave_out_only_meta_results_and_view() -> None:
    assert set(Project.model_fields) - set(MODEL_FIELDS) == {"meta", "results", "view"}


def test_undo_then_redo_restores_the_exact_projects() -> None:
    before = full_project()
    after = with_column(before)
    history = History()
    history.record("Add column C9", before, after)
    assert history.state() == HistoryState(True, False, "Add column C9", None, model_revision=1)

    undone, label = history.undo(after)
    assert label == "Add column C9"
    assert undone == before
    assert history.state() == HistoryState(False, True, None, "Add column C9", model_revision=2)

    redone, label = history.redo(undone)
    assert label == "Add column C9"
    assert redone == after
    assert history.state() == HistoryState(True, False, "Add column C9", None, model_revision=3)


def test_several_edits_undo_in_reverse_order() -> None:
    p0 = full_project()
    p1 = renamed(p0, "One")
    p2 = with_column(p1)
    history = History()
    history.record("Change settings", p0, p1)
    history.record("Add column C9", p1, p2)
    assert history.undo(p2) == (p1, "Add column C9")
    assert history.undo(p1) == (p0, "Change settings")
    with pytest.raises(HistoryError, match="nothing to undo"):
        history.undo(p0)
    assert history.redo(p0) == (p1, "Change settings")
    assert history.redo(p1) == (p2, "Add column C9")
    with pytest.raises(HistoryError, match="nothing to redo"):
        history.redo(p2)


def test_a_new_edit_clears_redo() -> None:
    p0 = full_project()
    p1 = renamed(p0, "One")
    history = History()
    history.record("Change settings", p0, p1)
    history.undo(p1)
    history.record("Add column C9", p0, with_column(p0))
    assert not history.state().can_redo


def test_history_keeps_the_newest_100_entries() -> None:
    assert HISTORY_MAX_ENTRIES == 100
    history = History()
    projects = [renamed(full_project(), f"P{i}") for i in range(102)]
    for i in range(101):
        history.record(f"edit {i}", projects[i], projects[i + 1])
    current = projects[101]
    for _ in range(100):
        current, _ = history.undo(current)
    assert current == projects[1]  # the first edit dropped off
    with pytest.raises(HistoryError, match="nothing to undo"):
        history.undo(current)


def test_undo_keeps_the_view_and_meta() -> None:
    before = full_project()
    after = with_column(before)
    history = History()
    history.record("Add column C9", before, after)
    view = ViewSettings(hidden_grid_ids=(), tree_expanded=("root",))
    current = with_view(after, view)
    current = current.model_copy(
        update={"meta": current.meta.model_copy(update={"app_version": "9"})}
    )
    undone, _ = history.undo(current)
    assert undone.view == view
    assert undone.meta.app_version == "9"
    assert model_state(undone) == model_state(before)


def test_undo_keeps_results_of_elements_that_still_exist() -> None:
    before = full_project()  # results for B1 and C1
    after = with_column(before)
    history = History()
    history.record("Add column C9", before, after)
    designed = with_result(after, "C9")  # a design ran after the edit
    undone, _ = history.undo(designed)
    assert [r.element_id for r in undone.results] == ["B1", "C1"]
    redone, _ = history.redo(undone)
    assert [r.element_id for r in redone.results] == ["B1", "C1"]  # C9's result is gone
    assert any(e.id == "C9" for e in redone.elements)


def test_undo_forgets_a_hidden_grid_that_no_longer_exists() -> None:
    before = full_project()
    g3 = Grid(id="G3", lines=(GridLine(label="A", axis="x", offset_mm=0),))
    after = before.model_copy(update={"grids": (*before.grids, g3)})
    history = History()
    history.record("Add grid G3", before, after)
    current = with_view(after, ViewSettings(hidden_grid_ids=("G2", "G3")))
    undone, _ = history.undo(current)
    assert undone.view.hidden_grid_ids == ("G2",)


def test_a_model_edit_outside_the_history_clears_it() -> None:
    p0 = full_project()
    p1 = renamed(p0, "One")
    history = History()
    history.record("Change settings", p0, p1)
    bypassed = renamed(p1, "Edited elsewhere")
    with pytest.raises(HistoryError, match="no longer matches the model; it was cleared"):
        history.undo(bypassed)
    assert history.state() == HistoryState(model_revision=2)  # recorded, then cleared


def test_model_changed_ignores_view_meta_and_results() -> None:
    p = full_project()
    assert not model_changed(p, with_view(p, ViewSettings()))
    assert not model_changed(p, with_result(p.model_copy(update={"results": ()}), "B1"))
    assert model_changed(p, renamed(p, "Other"))


# --- Session -----------------------------------------------------------------------------


@pytest.fixture
def opened(tmp_path: Path) -> tuple[ProjectSession, Path]:
    session = ProjectSession(clock=Clock(), autosave_delay_s=3600, autosave_max_wait_s=3600)
    path = project_file(tmp_path)
    session.open(path)
    return session, path


def test_apply_records_and_undo_redo_restore(opened: tuple[ProjectSession, Path]) -> None:
    session, _ = opened
    before = session.current().project
    start = session.current().history.model_revision
    session.apply("Add column C9", with_column(before))
    assert session.current().history == HistoryState(
        True, False, "Add column C9", None, model_revision=start + 1
    )
    assert session.undo() == "Add column C9"
    assert session.current().project == before
    assert session.redo() == "Add column C9"
    assert any(e.id == "C9" for e in session.current().project.elements)


def test_view_only_changes_are_not_recorded(opened: tuple[ProjectSession, Path]) -> None:
    session, _ = opened
    project = session.current().project
    start = session.current().history
    session.apply("Hide grids", with_view(project, ViewSettings()))
    session.edit(with_view(project, ViewSettings(hidden_grid_ids=("G1",))))
    # nothing recorded and the model revision unchanged (spec 12 step 2)
    assert session.current().history == start
    assert start == HistoryState(model_revision=start.model_revision)


def test_settings_change_is_recorded(opened: tuple[ProjectSession, Path]) -> None:
    session, _ = opened
    project = session.current().project
    settings = project.settings.model_copy(update={"name": "Renamed"})
    session.update_settings(settings)
    assert session.current().history.undo_label == "Change settings"
    session.undo()
    assert session.current().project.settings == project.settings


def test_undo_is_autosaved(opened: tuple[ProjectSession, Path]) -> None:
    session, path = opened
    before = session.current().project
    session.apply("Add column C9", with_column(before))
    session.save()
    session.undo()
    assert session.status().state == "pending"
    session.save()
    assert not any(e.id == "C9" for e in open_project(path).elements)


def test_history_is_cleared_on_close_and_open(opened: tuple[ProjectSession, Path]) -> None:
    session, path = opened
    session.apply("Add column C9", with_column(session.current().project))
    before = session.current().history.model_revision
    session.close()
    session.open(path)
    history = session.current().history
    assert history == HistoryState(model_revision=history.model_revision)
    assert history.model_revision > before  # a new history: the UI validates again
    with pytest.raises(HistoryError, match="nothing to undo"):
        session.undo()
