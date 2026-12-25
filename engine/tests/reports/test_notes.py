"""Structural Notes, step 24a-1a (spec 24): cover, contents, page frame, overrides page and
Module 1 design basis, on the 4-storey building on pads (BS 8110 Amd 3)."""

import re
from datetime import UTC, datetime
from io import BytesIO

import pytest
from pypdf import PdfReader

from detailing.test_column_runs import founded
from engine.calc_trace.format import format_number
from engine.codes import get_code
from engine.codes.base import GammaMPurpose
from engine.loads.combinations import project_combinations
from engine.model import commands as cmd
from engine.model.commands import PlanPoint
from engine.model.elements import Wall
from engine.model.project import ElementResult, Override, Project
from engine.reports.notes import NotesHeader, build_notes
from engine.reports.notes.overrides import OVERRIDE_FAILS
from engine.reports.styles import FAIL_RED

BRACED = (
    "Columns designed as braced. The engineer must confirm lateral stability is provided "
    "(shear walls, cores or infill panels). Wind and sway are not checked (spec 16)."
)
HEADER = NotesHeader(
    project="Building 4 storey",
    client="Client Ltd",
    engineer="O. Engineer",
    checker="C. Checker",
    company="Metta Tech",
    report_number="SN-01",
    revision="A",
    date_text="2026-12-25",
    status="FOR APPROVAL",
)


@pytest.fixture(scope="module")
def building() -> Project:
    return founded()


def pages(pdf: bytes) -> list[str]:
    return [page.extract_text() for page in PdfReader(BytesIO(pdf)).pages]


def flat(text: str) -> str:
    return " ".join(text.split())


def with_overrides(p: Project) -> Project:
    """Two overrides; C1's result an override fail (overrides are entered from spec 23; the
    building has no design run, so C1 gets a stored result here)."""
    when = datetime(2026, 12, 25, 9, 0, tzinfo=UTC)
    overrides = tuple(
        Override(id=i, element_id=e, field=f, value=v, reason=r, user="OE", timestamp=when)
        for i, e, f, v, r in (
            ("O1", "C1", "bars", "4Y16", "As built"),
            ("O2", "B1", "h_mm", 450.0, "Architect"),
        )
    )
    failed = ElementResult(element_id="C1", status="override_fail")
    results = (*(r for r in p.results if r.element_id != "C1"), failed)
    return p.model_copy(update={"overrides": overrides, "results": results})


def test_cover_carries_the_header_fields_and_the_code(building: Project) -> None:
    cover = flat(pages(build_notes(building, HEADER))[0])
    for text in ("Structural Notes", "Client Ltd", "C. Checker", "Metta Tech", "SN-01"):
        assert text in cover
    assert building.settings.code_edition_text() in cover


def test_contents_page_numbers_are_where_each_heading_starts(building: Project) -> None:
    texts = pages(build_notes(with_overrides(building), HEADER))
    contents = texts[1]
    assert contents.startswith("Contents")
    for title in ("Engineer overrides", "Module 1 – Design basis"):
        number = _page_of(contents, title)
        starts = [i for i, t in enumerate(texts, start=1) if i > 2 and t.startswith(title)]
        assert starts == [number], title


def _page_of(contents: str, title: str) -> int:
    """The page number the contents page gives `title` (printed on the line before it)."""
    lines = [line.strip() for line in contents.splitlines()]
    return int(lines[lines.index(title) - 1])


def test_every_page_after_the_cover_has_the_header_and_page_x_of_y(building: Project) -> None:
    texts = pages(build_notes(with_overrides(building), HEADER))
    total = len(texts)
    assert f"of {total}" not in flat(texts[0])  # no header on the cover
    for number, text in enumerate(texts[1:], start=2):
        page = flat(text)
        for value in ("Metta Tech", "Building 4 storey", "SN-01", "FOR APPROVAL", "2026-12-25 · A"):
            assert value in page
        assert f"{number} of {total}" in page
    assert all("Results must be checked by a qualified engineer." in t for t in texts)


def test_overrides_page_lists_every_override_and_fails_in_red_words(building: Project) -> None:
    pdf = build_notes(with_overrides(building), HEADER)
    reader = PdfReader(BytesIO(pdf))
    index = next(
        i for i, p in enumerate(reader.pages) if p.extract_text().startswith("Engineer overrides")
    )
    page = flat(reader.pages[index].extract_text())
    for text in (
        "C1",
        "bars",
        "4Y16",
        "As built",
        "B1",
        "h_mm",
        "450",
        "Architect",
        "OE, 2026-12-25",
    ):
        assert text in page
    assert page.count(OVERRIDE_FAILS) == 1  # C1 only: B1 is not an override fail
    red = [round(x, 4) for x in FAIL_RED.rgb()]
    stream = reader.pages[index].get_contents()
    assert stream is not None
    fills = re.findall(rb"([\d.]+) ([\d.]+) ([\d.]+) rg", stream.get_data())
    assert any([round(float(v), 4) for v in f] == red for f in fills)


def test_no_overrides_no_page(building: Project) -> None:
    assert not any("Engineer overrides" in t for t in pages(build_notes(building, HEADER)))


def test_design_basis_values_are_the_settings_and_the_code(building: Project) -> None:
    s = building.settings
    code = get_code(s.code, s.code_settings())
    text = flat("".join(pages(build_notes(building, HEADER, ["basis"]))[2:]))
    for value in (
        s.code_edition_text(),
        f"fcu {s.bs8110.fcu_MPa:g} N/mm²",
        f"fy {s.bs8110.fy_MPa:g} N/mm²",
        f"fyv {s.bs8110.fyv_MPa:g} N/mm²",
        f"beams {s.covers.beam_mm:g}, columns {s.covers.column_mm:g}",
        f"{s.concrete_unit_weight_kN_per_m3:g} kN/m³",  # the fixture's own value
        "SP1 Laterite",
        "founding depth 1800 mm",
        f"Imposed load reduction On ({code.imposed_reduction(2).clause})",
        "Larger of continuous and simply supported beam reactions "
        f"({code.analysis_clauses().column_loads})",
        f"with pattern loading ({code.beam_load_arrangements(3)[-1].clause})",
        BRACED,
        code.analysis_clauses().column_moments,
        "Fire resistance Not checked by the engine",
    ):
        assert value in text, value
    for purpose in GammaMPurpose:
        assert f"{code.gamma_m(purpose):g}" in text
    for row in project_combinations(code, building.loads.selected_types):
        assert flat(row.name) in text
        for _, factor in row.factors:
            expected = factor.describe()
            if factor.beneficial != factor.adverse:  # e.g. dead 1.4 / 1.0 (Table 2.1)
                expected += f" adverse, {format_number(factor.beneficial)} beneficial"
            assert expected in text


def test_dead_factor_prints_adverse_and_beneficial(building: Project) -> None:
    text = flat("".join(pages(build_notes(building, HEADER, ["basis"]))[2:]))
    assert "γf = 1.4 adverse, 1 beneficial" in text  # dead, ULS 1 (BS 8110 Table 2.1)


def test_headers_wrap_only_between_words(building: Project) -> None:
    lines = pages(build_notes(building, HEADER, ["basis"]))[2].splitlines()
    assert "Superimposed" in " ".join(lines).split()
    assert not any(line.strip().endswith("Superimpose") for line in lines)


def test_bracing_names_walls_and_cores_only_when_the_model_has_them(building: Project) -> None:
    plain = flat("".join(pages(build_notes(building, HEADER, ["basis"]))[2:]))
    assert "The model has" not in plain
    storey = building.storeys[0].id
    at = [PlanPoint(-2000.0, 0.0), PlanPoint(-2000.0, 4500.0)]
    walled = cmd.add_wall(building, storey, None, at).project
    cored = cmd.add_wall(
        walled, storey, None, [PlanPoint(-4000.0, 0.0), PlanPoint(-4000.0, 4500.0)], is_core=True
    ).project
    text = flat("".join(pages(build_notes(cored, HEADER, ["basis"]))[2:]))
    walls = [e.id for e in cored.elements if isinstance(e, Wall)]
    assert BRACED in text
    assert (
        f"The model has shear walls {walls[0]} and cores {walls[1]}; "
        "walls are not designed yet (spec 21)." in text
    )


def test_same_inputs_give_identical_bytes(building: Project) -> None:
    project = with_overrides(building)
    assert build_notes(project, HEADER) == build_notes(project, HEADER)
