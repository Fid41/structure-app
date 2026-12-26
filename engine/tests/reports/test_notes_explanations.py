"""Plain-language explanations of the Structural Notes (spec 24 step 24d: beams, slabs,
foundations): the templates hold no number of their own, every number printed is the engine's
stored text, every kind of step of both codes is explained, covered by a result's paragraph or
named as self-explaining, and docs/verification/explanations.md lists them all for the founder."""

import ast
import os
import re
from collections.abc import Sequence
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from pydantic import JsonValue

import engine
from design import test_two_column_footings as two_column
from design.test_strip import long_wall, strips
from detailing.test_column_runs import founded
from engine.analysis.takedown import takedown
from engine.calc_trace import trace
from engine.calc_trace.display import format_fixed
from engine.calc_trace.schemas import CalcStepModel, DesignResultModel
from engine.calc_trace.types import Comparator
from engine.codes import get_code
from engine.design.beam_designer import design_beams
from engine.model import commands as cmd
from engine.model.elements import Foundation, Slab
from engine.model.project import Project
from engine.reports.notes import Entry, NotesHeader, build_notes
from engine.reports.notes.explain import MODULE_TEXT, explain_steps
from engine.reports.notes.explain.fill import LIBRARIES, filled, kind, template_for
from engine.reports.notes.explain.template import CHECKED, VERIFY, Template
from fixtures.building_4storey import build
from reports.test_notes_elements import designed_run, flat, texts
from verification import slabs_cases

CODES = ("BS8110", "EC2")
SNAPSHOTS = Path(__file__).parent / "snapshots"
SOURCE = Path(engine.__file__).parent
DOC = SOURCE.parents[2] / "docs" / "verification" / "explanations.md"
UPDATE = os.environ.get("UPDATE_SNAPSHOTS") == "1"
NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
# Steps whose own title and text already say all there is to say.
SELF_EXPLAINED = {
    "geometry.smaller_section": "which of two beam sizes the support is designed for",
    "detailing.top_bars_not_used": "the engineer's top bars have no hogging to resist",
    "detailing.x_not_used": "whose bar choice was used where two beams meet",
    "detailing.corners": "corners of a simply supported panel are assumed free to lift",
    "sizing.governing": "which wall's load governs a strip under several walls",
    "sizing.refused": "why a footing could not be designed (its title is the reason)",
}


# --- the kinds of beam step, read from the source


GROUP_OF = {
    "beam.py": "flexure",
    "beam_shear.py": "shear",
    "beam_deflection.py": "deflection",
    "beam_detailing.py": "detailing",
}
# Keys passed on as a variable: the callers' own strings.
PASSED_ON = {
    "detailing": ("spacing_min", "spacing2_min", "spacing_min_layer2", "as_max", "as2_max"),
    "deflection": ("allowable", "allowable_uncapped"),
}


# What a placeholder that names the kind stands for (every other one is an id or a number).
CHOICES = {"tag": ["", "2"], "shear.end": ["left", "right"]}


def _text(node: ast.expr) -> list[str]:
    """The string(s) an expression writes."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if not isinstance(node, ast.JoinedStr):
        return []
    out = [""]
    for part in node.values:
        if isinstance(part, ast.Constant):
            choices = [str(part.value)]
        else:
            assert isinstance(part, ast.FormattedValue)
            choices = CHOICES.get(ast.unparse(part.value), ["x"])
        out = [a + b for a in out for b in choices]
    return out


@cache
def source_kinds(code: str) -> frozenset[str]:
    """Every kind of step the source can write for a building beam."""
    folder = SOURCE / "codes" / code.lower()
    kinds = {f"{g}.{k}" for g, keys in PASSED_ON.items() for k in keys}
    if code == "BS8110":
        kinds.discard("deflection.allowable_uncapped")
    files = [*folder.glob("beam*.py"), folder / "flange_width.py"]
    files += [SOURCE / "design" / n for n in ("beam_designer.py", "beam_sections.py")]
    files += [SOURCE / "analysis" / "calc_steps.py"]
    if code == "EC2":
        files.append(SOURCE / "design" / "quick_beam_codes.py")
    for path in files:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            if node.func.attr != "step":
                continue
            given = next((k.value for k in node.keywords if k.arg == "id"), None)
            if given is None:
                keys = _text(node.args[0])
                kinds |= {f"{GROUP_OF[path.name]}.{k}" for k in keys}
            else:
                for step_id in _text(given):
                    if step_id.startswith("x.") and not step_id.startswith(
                        "x.x."
                    ):  # f"{prefix}.…": analysis or geometry
                        group = "analysis" if path.name == "calc_steps.py" else "geometry"
                        step_id = f"beam.x.{group}{step_id[1:]}"
                    if not step_id.endswith(".x"):  # the helpers' own f"{prefix}.{key}"
                        kinds.add(kind(re.sub(r"beff_x", "beff_1", step_id)))
    return frozenset(kinds - {"detailing.spacing2_max"})  # tension bars only (Table 3.28)


def explained_or_covered(code: str, element: str = "beam") -> set[str]:
    library = LIBRARIES[element][code]
    return set(library) | {k for t in library.values() for k in t.covers}


@cache
def beams(code: str, b1_h_mm: int = 450) -> dict[str, tuple[CalcStepModel, ...]]:
    """The stored steps of every beam of the designed 4-storey building."""
    p: Project = build()
    p = p.model_copy(update={"settings": p.settings.model_copy(update={"code": code})})
    if b1_h_mm != 450:
        p = cmd.set_property(p, ["B1"], "h_mm", b1_h_mm).project
    c = get_code(p.settings.code, p.settings.code_settings())
    return {
        d.element_id: tuple(DesignResultModel.from_domain(d.result).steps)
        for d in design_beams(p, c, takedown(p, c))
    }


# Slabs write their ids in more ways, so their source is read by the last part of the id: any
# text without a space given as a step's id or among its first arguments.
SLAB_SOURCES = {
    "BS8110": ("codes/bs8110/slab.py", "codes/bs8110/slab_two_way.py", "codes/bs8110/beam.py"),
    "EC2": ("codes/ec2/slab.py", "codes/ec2/slab_two_way.py", "codes/ec2/beam.py"),
}
SLAB_SHARED = ("slab_strip", "slab_panel", "slab_designer", "back_span")
_KEY = re.compile(r"^[\w.{}-]*[a-zA-Z]\w*$")
_GROUPS = {"loads", "analysis", "geometry", "flexure", "shear", "deflection", "detailing"}


@cache
def slab_source_keys(code: str) -> frozenset[str]:
    """The last part of every step id the slab sources write."""
    names = [*SLAB_SOURCES[code], *(f"design/{n}.py" for n in SLAB_SHARED)]
    names += [f"codes/{code.lower()}/beam_deflection.py", "analysis/calc_steps.py"]
    return last_keys(names)


FOUNDATION_SHARED = ("pad", "combined", "strap", "foundation_designer", "footing_starters")


@cache
def foundation_source_keys(code: str) -> frozenset[str]:
    """The last part of every step id the footing sources write (the strap beam's own design is
    the beam's, read there)."""
    folder = f"codes/{code.lower()}"
    names = [f"{folder}/pad.py", f"{folder}/combined.py", f"{folder}/beam.py"]
    return last_keys([*names, *(f"design/{n}.py" for n in FOUNDATION_SHARED)])


def last_keys(names: Sequence[str]) -> frozenset[str]:
    keys = set()
    for name in names:
        for node in ast.walk(ast.parse((SOURCE / name).read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            called = node.func.attr if isinstance(node.func, ast.Attribute) else ""
            called = called or getattr(node.func, "id", "")
            if called not in ("step", "_step", "info", "_info", "_note", "note"):
                continue
            given = next((k.value for k in node.keywords if k.arg == "id"), None)
            for arg in [given] if given is not None else node.args[:3]:
                texts_ = [t for t in _text(arg) if _KEY.match(t) and t not in _GROUPS]
                keys |= {t.rsplit(".", 1)[-1] for t in texts_}
    return frozenset(keys - {"x"})


@cache
def slabs(code: str, thickness_mm: int = 175) -> dict[str, tuple[CalcStepModel, ...]]:
    """The steps of designed slabs: two-way panels, a one-way chain, and a cantilever with a
    parapet and the slab behind it."""
    out = {}
    for make in (slabs_cases.grid, slabs_cases.chain, slabs_cases.cantilever):
        p = make(code)  # type: ignore[arg-type]
        ids = [e.id for e in p.elements if isinstance(e, Slab)]
        p = cmd.set_property(p, ids, "thickness_mm", thickness_mm).project
        for slab_id, d in slabs_cases.designed(p).items():
            steps = DesignResultModel.from_domain(d.result).steps
            out[f"{make.__name__} {slab_id}"] = tuple(steps)
    return out


@cache
def footings(code: str, failing: bool = False) -> dict[str, tuple[CalcStepModel, ...]]:
    """The steps of designed footings: the building's pads, a strip, a combined and a strap
    footing; failing: pads given too small a plan."""
    pads = founded()
    if failing:
        ids = [e.id for e in pads.elements if isinstance(e, Foundation)]
        size: dict[str, JsonValue] = {"length_mm": 900, "width_mm": 900, "thickness_mm": 300}
        pads = cmd.set_property(pads, ids, "size", size).project
    every: dict[str, Any] = {
        "pad": two_column.designs(pads, code),
        "strip": strips(long_wall(100.0), code),
        "combined": two_column.designs(two_column.two_column("combined"), code),
        "strap": two_column.designs(two_column.two_column("strap", "-y"), code),
    }
    out = {}
    for form, designs in every.items():
        for footing_id, d in designs.items():
            steps = DesignResultModel.from_domain(d.result).steps
            if form in ("combined", "strap") and not any(IS_TWO_COLUMN.search(s.id) for s in steps):
                continue  # the other columns' pads
            out[f"{form} {footing_id}"] = tuple(steps)
    return out


IS_TWO_COLUMN = re.compile(r"\.(combined|strap)\.")


def designed(element: str, code: str, failing: bool) -> dict[str, tuple[CalcStepModel, ...]]:
    if element == "foundation":
        return footings(code, failing)
    if element == "beam":
        return beams(code, 250 if failing else 450)
    return slabs(code, 100 if failing else 175)


# --- the library


@pytest.mark.parametrize("code", CODES)
def test_every_kind_of_slab_step_is_explained_covered_or_named(code: str) -> None:
    known = explained_or_covered(code, "slab") | set(SELF_EXPLAINED)
    seen = {kind(s.id) for h in (100, 175, 225) for v in slabs(code, h).values() for s in v}
    assert len(seen) > 50 and sorted(seen - known) == []
    last = {k.rsplit(".", 1)[-1] for k in known}
    # written as "end_<edge>" and "tip.<load>"; beam sections write flanged steps no slab has
    keys = {re.sub(r"^end_.*", "end", k) for k in slab_source_keys(code)}
    conditions = {"ratio", "corners", "xu_d"} | CONDITIONS
    assert len(keys) > 40 and sorted(keys - last - conditions - FLANGED) == []


@pytest.mark.parametrize("code", CODES)
def test_every_kind_of_footing_step_is_explained_covered_or_named(code: str) -> None:
    known = explained_or_covered(code, "foundation") | set(SELF_EXPLAINED)
    beam = explained_or_covered(code) | set(SELF_EXPLAINED) | {"shear.strap_V"}
    seen = [s.id for failing in (False, True) for v in footings(code, failing).values() for s in v]
    assert len({kind(i) for i in seen}) > 60
    unknown = {i for i in seen if kind(i) not in (beam if i.startswith("beam.") else known)}
    assert unknown == set()
    last = {k.rsplit(".", 1)[-1] for k in known}
    keys = {re.sub(r"^starters_.*", "starters", k) for k in foundation_source_keys(code)}
    assert len(keys) > 40 and sorted(keys - last - FLANGED) == []


# Coefficient conditions, of one kind ("analysis.coefficients"); flange steps of beam.py.
CONDITIONS = {"K", "spans", "ends", "equal", "area", "qk_gk", "qk"}
FLANGED = {"hf_limit", "Mu", "Kw", "As2", "d2_x", "d2_x_limit", "fsc"}


@pytest.mark.parametrize("code", CODES)
def test_every_kind_of_step_is_explained_covered_or_named(code: str) -> None:
    known = explained_or_covered(code) | set(SELF_EXPLAINED)
    designed = {kind(s.id) for h in (450, 250) for v in beams(code, h).values() for s in v}
    assert len(source_kinds(code)) > 50
    assert sorted((source_kinds(code) | designed) - known) == []


@pytest.mark.parametrize("code", CODES)
def test_covered_steps_are_real_and_not_explained_twice(code: str) -> None:
    library = LIBRARIES["beam"][code]
    covered = [k for t in library.values() for k in t.covers]
    assert len(covered) == len(set(covered)) and not set(covered) & set(library)
    real = source_kinds(code) | {kind(s.id) for v in beams(code).values() for s in v}
    assert sorted(explained_or_covered(code) - real) == ["loads.assumption.crossing"]


def every_text() -> list[str]:
    library = [t for codes in LIBRARIES.values() for lib in codes.values() for t in lib.values()]
    return [*MODULE_TEXT.values(), *(f"{t.why} {t.result}" for t in library)]


def test_no_text_states_a_number_of_its_own() -> None:
    assert [t for t in every_text() if re.search(r"\d", t)] == []


# --- the paragraphs


@pytest.mark.parametrize("failing", [False, True])
@pytest.mark.parametrize("code", CODES)
@pytest.mark.parametrize("element", list(LIBRARIES))
def test_every_number_printed_is_the_engines(element: str, code: str, failing: bool) -> None:
    for steps in designed(element, code, failing).values():
        by_id = {s.id: s for s in steps}
        stored = {n for s in steps for n in NUMBER.findall(f"{s.value_text} {s.unit_text}")}
        for step_id, text in explain_steps(steps, code, steps).items():
            check = by_id[step_id].check
            allowed = set(stored)
            if check is not None:
                allowed |= set(NUMBER.findall(check.limit_text))
                if check.utilisation is not None:
                    allowed.add(format_fixed(check.utilisation * 100, 0))
            assert "{" not in text and "arrangements is none" not in text
            assert set(NUMBER.findall(text)) <= allowed, (step_id, text)


@pytest.mark.parametrize("code", CODES)
@pytest.mark.parametrize(
    ("element", "name"), [("beam", "B1"), ("slab", "cantilever S1"), ("foundation", "pad F1")]
)
def test_each_kind_once_and_every_failing_check(element: str, name: str, code: str) -> None:
    steps = designed(element, code, True)[name]
    out = explain_steps(steps, code, steps)
    failing = [s.id for s in steps if s.check is not None and s.check.status == "fail"]
    assert failing and set(failing) <= set(out)
    passing = [(i.partition(".")[0], kind(i)) for i in out if i not in failing]
    assert len(passing) == len(set(passing))
    assert all("this check is not met" in out[i] for i in failing)


def a_check(value: float, comparator: Comparator, limit: float) -> CalcStepModel:
    step = trace.step(
        id="beam.B1.deflection.span1.actual",
        title="Actual span/effective depth",
        clause="test",
        formula="L / d",
        template="",
        values={},
        value=value,
        unit="-",
        group="deflection",
        limit=limit,
        comparator=comparator,
        decimals=1,
    )
    return CalcStepModel.from_domain(step)


def test_the_outcome_is_worded_from_the_check() -> None:
    why = Template("Why.")

    def text(value: float, comparator: Comparator, limit: float) -> str | None:
        return filled(why, a_check(value, comparator, limit), {})

    assert text(10.0, "<=", 23.0) == (
        "Why. Here 10.0 is within the 23.0 allowed. It uses 43 % of the allowed value."
    )
    assert text(30.4, "<=", 22.3) == (
        "Why. Here 30.4 is more than the 22.3 allowed, so this check is not met."
    )
    assert text(30.0, ">=", 25.0) == "Why. Here 30.0 meets the 25.0 needed."
    assert text(17.0, ">=", 25.0) == (
        "Why. Here 17.0 is less than the 25.0 needed, so this check is not met."
    )
    # a ratio checked against one says how much is used by itself
    assert text(0.8, "<=", 1.0) == "Why. Here 0.8 is within the 1.0 allowed."
    # a value named but not in this section: no paragraph rather than a hole in it
    assert filled(Template("Needs {M}."), a_check(1.0, "<=", 2.0), {}) is None


def test_slab_steel_is_told_apart_by_its_place() -> None:
    assert kind("slab.S1.detailing.x_span.as_prov") == "detailing.as_prov"
    assert kind("slab.S1.detailing.edge_B1_top.as_prov") == "detailing.top.as_prov"
    assert kind("slab.S1.detailing.supportA_top.extent") == "detailing.top.extent"
    assert kind("slab.S1.detailing.corner_B1_B12.torsion") == "detailing.corner.torsion"
    assert kind("slab.S1.detailing.distribution.bars") == "detailing.distribution.bars"
    assert kind("slab.S1.analysis.edge_B3_uplift.extent") == "analysis.extent"
    assert kind("slab.S1.analysis.two_way.B4.load") == "analysis.two_way"
    assert kind("slab.S1.analysis.end_B1+B2") == "analysis.end"


def test_foundation_steps_are_told_apart_by_their_place() -> None:
    assert kind("foundation.F1.pad.x.shear.v_vc") == "shear.v_vc"
    assert kind("foundation.F1.pad.punching.v_vc") == "punching.v_vc"
    assert kind("foundation.F1.combined.C1_punching.v_face") == "punching.v_face"
    assert kind("foundation.F1.combined.shear_inner.v") == "shear.v"
    assert kind("foundation.F1.combined.top_x.M") == "footing.top.M"
    assert kind("foundation.F1.combined.top_x.as_prov") == "footing.as_prov"
    assert kind("foundation.F4.interior.pad.x.as_prov") == "footing.as_prov"
    assert kind("foundation.F4.boundary.sizing.sls1.q_max") == "sizing.q_max"
    assert kind("foundation.F4.strap.sls1.R1") == "strap.R1"
    assert kind("beam.F4.strap.flexure.strap_bottom.As") == "flexure.As"
    assert kind("beam.F4.strap.shear.strap.V") == "shear.strap_V"  # not at a support's centre


@pytest.mark.parametrize("element", ["slab", "foundation"])
def test_reused_beam_wording_keeps_its_check_only_word_for_word(element: str) -> None:
    """Every slab or footing text marked as checked is a beam text the founder has read."""
    read = {(t.why, t.result) for t in LIBRARIES["beam"]["BS8110"].values() if CHECKED in t.source}
    marked = [t for t in LIBRARIES[element]["BS8110"].values() if CHECKED in t.source]
    assert marked and all((t.why, t.result) in read for t in marked)
    assert not [t for t in LIBRARIES[element]["EC2"].values() if CHECKED in t.source]


@pytest.mark.parametrize("code", CODES)
@pytest.mark.parametrize(
    ("element", "name"),
    [
        ("beam", "B1"),
        ("slab", "grid S1"),
        ("slab", "cantilever S1"),
        ("foundation", "pad F1"),
        ("foundation", "combined F1"),
        ("foundation", "strap F4"),
    ],
)
def test_snapshot_of_an_explained_element(element: str, name: str, code: str) -> None:
    steps = designed(element, code, False)[name]
    out = explain_steps(steps, code, steps)
    text = "".join(f"{s.id} | {s.title}\n  {out[s.id]}\n" for s in steps if s.id in out)
    which = "beam" if element == "beam" else f"{element}_{name.split()[0]}"
    path = SNAPSHOTS / f"explained_{which}_{code}.txt"
    if UPDATE:
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    assert text == path.read_text(encoding="utf-8")


# --- the book


def test_the_book_prints_the_paragraphs_only_when_asked() -> None:
    project, traces = designed_run()

    def book(on: bool) -> bytes:
        return build_notes(
            project,
            NotesHeader(project="Building 4 storey"),
            ["basis", "load_path", "beams", "summary"],
            [Entry("B1")],
            traces,
            "standard",
            explanations=on,
        )

    with_text, without = book(True), flat(" ".join(texts(book(False))))
    assert with_text == book(True)
    printed = flat(" ".join(texts(with_text)))
    for module in ("basis", "load_path", "beams", "summary"):
        assert MODULE_TEXT[module] in printed and MODULE_TEXT[module] not in without
    for wording in ("Here a moment of", "is within the", "slender for its span"):
        assert wording in printed
    assert "Here a moment of" not in without and "slender for its span" not in without


# --- the founder's list


def document() -> str:
    lines = [
        "# Explanations in the Structural Notes",
        "",
        "Written by `engine/tests/reports/test_notes_explanations.py` from the templates",
        "(`engine/src/engine/reports/notes/explain/`); regenerate with `UPDATE_SNAPSHOTS=1`.",
        "Do not edit by hand.",
        "",
        "Places in braces are filled with the engine's printed values; the outcome of a check",
        'is added from its status ("Here 10.0 is within the 23.0 allowed."). **Source**:',
        "`VERIFY` = the wording says what a code rule means and awaits the founder's check;",
        "`checked by reviewer` = the founder has read and accepted that wording;",
        "`engine` = it says what the engine does; otherwise the founder's transcription.",
        "",
        "## Modules",
        "",
        *(f"- **{m}**: {t}" for m, t in MODULE_TEXT.items()),
    ]
    for element, codes in LIBRARIES.items():
        for code, library in codes.items():
            open_items = sum(VERIFY in t.source for t in library.values())
            lines += ["", f"## {element.capitalize()}, {code}", ""]
            lines += [f"{len(library)} paragraphs, {open_items} with wording to VERIFY.", ""]
            lines += ["| Step | Text | Also speaks for | Source |", "|---|---|---|---|"]
            for name, t in sorted(library.items()):
                covers = ", ".join(c.partition(".")[2] for c in t.covers) or "–"
                text = f"{t.why} {t.result}".strip()
                lines.append(f"| {name} | {text} | {covers} | {t.source} |")
    lines += ["", "## Steps without a paragraph (their own text says it)", ""]
    lines += [f"- `{k}`: {why}" for k, why in SELF_EXPLAINED.items()]
    lines += [
        "",
        "## Not explained yet",
        "",
        "- Columns and the column take-down (24d-3).",
    ]
    return "\n".join(lines) + "\n"


def test_the_document_lists_every_template() -> None:
    if UPDATE:
        DOC.write_text(document(), encoding="utf-8", newline="\n")
    assert document() == DOC.read_text(encoding="utf-8")


def test_other_elements_have_no_paragraph_yet() -> None:
    assert template_for("column.C1.design.L1.K", "BS8110") is None
