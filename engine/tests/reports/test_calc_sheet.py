"""PDF calc sheet layout (spec 06 step 1, unit 2.8).

Text is read back with pypdf. Comparisons drop whitespace, because a long line wraps in the
PDF and the extractor puts a line break where the wrap fell.
"""

import re
from dataclasses import replace
from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfReader
from pypdf.generic import DictionaryObject

import engine.reports.calc_sheet as cs
from engine.analysis.beam_model import SupportType
from engine.calc_trace import CalcStep, Check, DesignResult
from engine.calc_trace.schemas import DesignResultModel
from engine.codes.base import CodeSettings
from engine.codes.bs8110.beam import Flange
from engine.codes.bs8110.code import BS8110
from engine.design.quick_beam import QuickBeamInput, QuickPointLoad, design_quick_beam
from engine.reports.calc_sheet import DISCLAIMER, SheetHeader, build_calc_sheet, status_label
from engine.reports.errors import ReportError
from engine.reports.fonts import (
    FALLBACK,
    MONO,
    SANS,
    SANS_BOLD,
    has_glyph,
    markup,
    register_fonts,
)

P, FR = SupportType.PINNED, SupportType.FREE

HEADER = SheetHeader(
    job_number="J-0001",
    project="Reference beam",
    element_id="B1",
    code_label="BS 8110-1:1997 + Amd 3 (2007)",
    date_text="2026-11-13",
    revision="A",
)


def beam(**changes: object) -> QuickBeamInput:
    """Founder three-moment reference: spans 6/4/6 m, pinned, gk 25, qk 10 kN/m."""
    base = QuickBeamInput(
        element_id="B1",
        spans_mm=(6000.0, 4000.0, 6000.0),
        supports=(P, P, P, P),
        b_mm=300.0,
        h_mm=600.0,
        flange=None,
        fcu_MPa=30.0,
        fy_MPa=460.0,
        fyv_MPa=460.0,
        cover_mm=30.0,
        link_diameter_mm=10.0,
        link_legs=2,
        aggregate_mm=20.0,
        exposure="mild",
        main_bar_diameter_mm=20.0,
        dead_udl_N_per_mm=(25.0, 25.0, 25.0),
        imposed_udl_N_per_mm=(10.0, 10.0, 10.0),
        point_loads=(),
        include_self_weight=False,
        concrete_unit_weight_kN_per_m3=24.0,
        code=BS8110(),
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def textbook() -> QuickBeamInput:
    """structuralguide.com "Beam Design to BS 8110" (SS 8 m, M 250 kN·m, d 550): K 0.147,
    z 437.0; founder hand calc As 1430 (Amd 3)."""
    return beam(
        spans_mm=(8000.0,),
        supports=(P, P),
        b_mm=225.0,
        h_mm=597.5,
        fcu_MPa=25.0,
        cover_mm=25.0,
        main_bar_diameter_mm=25.0,
        dead_udl_N_per_mm=(12.5,),
        imposed_udl_N_per_mm=(8.59375,),
    )


# Results covering every step kind the engine prints: singly, doubly (shallow), flanged,
# cantilever with a point load, original edition (Table 3.3), self-weight on, failing checks.
CASES: dict[str, QuickBeamInput] = {
    "reference": beam(),
    "textbook": textbook(),
    "shallow_failing": beam(h_mm=250.0),
    "doubly": beam(h_mm=350.0),
    "flanged": beam(flange=Flange(bf_mm=1200.0, hf_mm=150.0), include_self_weight=True),
    "cantilever_point": beam(
        spans_mm=(6000.0, 2000.0),
        supports=(P, P, FR),
        dead_udl_N_per_mm=(25.0, 25.0),
        imposed_udl_N_per_mm=(10.0, 10.0),
        point_loads=(QuickPointLoad(1, 2000.0, 20_000.0, 10_000.0),),
    ),
    "original_edition": beam(
        code=BS8110(CodeSettings(edition="1997 original")), fcu_MPa=25.0, exposure="moderate"
    ),
}


def design(name: str) -> DesignResult:
    return design_quick_beam(CASES[name]).design


def pages_text(pdf: bytes) -> list[str]:
    return [page.extract_text() for page in PdfReader(BytesIO(pdf)).pages]


def squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


@pytest.fixture(scope="module")
def reference_pdf() -> bytes:
    return build_calc_sheet(HEADER, design("reference"))


def test_output_is_a_pdf_and_byte_identical_on_rebuild(reference_pdf: bytes) -> None:
    assert reference_pdf.startswith(b"%PDF-")
    assert build_calc_sheet(HEADER, design("reference")) == reference_pdf


def test_page_x_of_y_on_a_multi_page_sheet(reference_pdf: bytes) -> None:
    pages = pages_text(reference_pdf)
    total = len(pages)
    assert total >= 3
    for number, text in enumerate(pages, start=1):
        assert f"{number} of {total}" in text
        assert len(re.findall(r"\d+ of \d+", text)) == 1


def test_header_and_disclaimer_on_every_page(reference_pdf: bytes) -> None:
    for text in pages_text(reference_pdf):
        flat = squash(text)
        for label in ("JobNo.", "Project", "Element", "Sheet", "Madeby", "Checkedby", "Date"):
            assert label in flat
        for value in ("J-0001", "Referencebeam", "B1", "2026-11-13", "Rev.", "Companylogo"):
            assert value in flat
        assert squash(DISCLAIMER) in flat


def test_names_print_when_given_and_company_replaces_the_placeholder() -> None:
    header = replace(HEADER, made_by="A. Engineer", checked_by="C. Checker", company="Metta")
    first = squash(pages_text(build_calc_sheet(header, design("textbook")))[0])
    assert "A.Engineer" in first
    assert "C.Checker" in first
    assert "Metta" in first
    assert "Companylogo" not in first


@pytest.mark.parametrize("name", ["reference", "shallow_failing"])
def test_every_number_is_the_calc_panel_text(name: str) -> None:
    result = design(name)
    flat = squash("".join(pages_text(build_calc_sheet(HEADER, result))))
    for step in DesignResultModel.from_domain(result).steps:
        value = f"{step.value_text} {step.unit_text}" if step.unit_text else step.value_text
        assert squash(f"= {value}") in flat, step.id
        assert squash(step.clause) in flat, step.id
        if step.formula:
            assert squash(step.formula) in flat, step.id
        if step.substituted:
            assert squash(step.substituted) in flat, step.id
        if step.check is not None and step.check.status != "info":
            assert squash(step.check.relation_text) in flat, step.id


def test_textbook_values_print_as_in_the_panel() -> None:
    # structuralguide.com K 0.147, z 437.0; founder hand calc As 1430 mm² (Amd 3).
    flat = squash("".join(pages_text(build_calc_sheet(HEADER, design("textbook")))))
    assert "=0.147" in flat
    assert "=437.0mm" in flat
    assert "=1430mm²" in flat


def test_step_order_follows_the_calc_panel_groups(reference_pdf: bytes) -> None:
    flat = squash("".join(pages_text(reference_pdf)))
    positions = [flat.index(g) for g in ("Geometry", "Analysis", "Flexure", "Shear")]
    assert positions == sorted(positions)
    assert "Span1" in flat
    assert "SupportB" in flat


def test_status_labels_pair_symbol_and_word() -> None:
    assert status_label("pass") == "✓ OK"
    assert status_label("fail") == "✗ FAILS"
    assert status_label("info") == ""


def test_status_label_prints_the_word_alone_without_the_glyph(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cs, "has_glyph", lambda font, char: False)
    assert status_label("pass") == "OK"
    assert status_label("fail") == "FAILS"


def test_failing_checks_print_fails_text_beside_each_failing_step() -> None:
    result = design("shallow_failing")
    assert result.status == "fail"
    failing = [s for s in result.steps if s.check is not None and s.check.status == "fail"]
    assert failing
    flat = squash("".join(pages_text(build_calc_sheet(HEADER, result))))
    assert flat.count("✗FAILS") == len(failing) + 1  # + the overall line
    assert f"Overall:✗FAILS({len(failing)}of" in flat


def test_passing_result_overall_line(reference_pdf: bytes) -> None:
    flat = squash(pages_text(reference_pdf)[-1])
    assert "Overall:✓OK(allcheckspass)" in flat
    assert "Maximumutilisation:" in flat


def test_summaries_print_when_given() -> None:
    pdf = build_calc_sheet(
        HEADER,
        design("textbook"),
        element_summary=[("Section", "b 225 mm × h 597.5 mm")],
        reinforcement_summary=[("Span 1 bottom", "3Y25")],
    )
    flat = squash("".join(pages_text(pdf)))
    assert "Elementsummary" in flat
    assert "b225mm×h597.5mm" in flat
    assert "Span1bottom3Y25" in flat


def test_fonts_are_embedded() -> None:
    pdf = build_calc_sheet(HEADER, design("textbook"))
    names: set[str] = set()
    for page in PdfReader(BytesIO(pdf)).pages:
        resources = page["/Resources"]
        assert isinstance(resources, DictionaryObject)
        fonts = resources["/Font"]
        assert isinstance(fonts, DictionaryObject)
        for ref in fonts.values():
            font = ref.get_object()
            assert isinstance(font, DictionaryObject)
            names.add(str(font["/BaseFont"]))
            descriptor = font["/FontDescriptor"].get_object()
            assert isinstance(descriptor, DictionaryObject)
            assert "/FontFile2" in descriptor, font["/BaseFont"]
    # Subset names: "AAAAAA+Inter-Regular" etc. No unembedded standard font (Helvetica).
    families = {name.split("+")[-1] for name in names}
    assert families == {"Inter-Regular", "Inter-Bold", "JetBrainsMono-Regular"}


@pytest.mark.parametrize("name", list(CASES))
def test_every_printed_character_has_a_glyph(name: str) -> None:
    """No empty boxes: every character the sheet prints exists in its font or, inside mono
    text, in the fallback font; and the sheet builds (markup raises on a missing glyph)."""
    register_fonts()
    result = design(name)
    model = DesignResultModel.from_domain(result)
    sans_texts = [DISCLAIMER, *(s.title + s.clause for s in model.steps)]
    mono_texts = [
        s.formula
        + s.substituted
        + s.value_text
        + s.unit_text
        + (s.check.relation_text if s.check else "")
        for s in model.steps
    ]
    for texts, font in ((sans_texts, SANS), (mono_texts, MONO)):
        for char in set("".join(texts)):
            assert char.isspace() or has_glyph(font, char) or has_glyph(FALLBACK[font], char), (
                f"{char!r} U+{ord(char):04X} in {font}"
            )
    for char in DISCLAIMER + "✓✗":
        assert has_glyph(SANS, char) and has_glyph(SANS_BOLD, char)
    assert build_calc_sheet(HEADER, result).startswith(b"%PDF-")


def test_mono_text_falls_back_for_characters_jetbrains_mono_lacks() -> None:
    register_fonts()
    assert not has_glyph(MONO, "⁻")  # × 10⁻⁶ in substituted numbers
    assert markup("10⁻⁶", MONO) == '10<font name="Inter">⁻</font>⁶'
    assert markup("a < b & c", SANS) == "a &lt; b &amp; c"


def test_unprintable_character_raises_instead_of_printing_a_box() -> None:
    register_fonts()
    with pytest.raises(ReportError, match="U\\+4E00"):
        markup("一", SANS)
    with pytest.raises(ReportError, match="cannot be printed"):
        build_calc_sheet(replace(HEADER, project="Tower 一"), design("textbook"))


def test_missing_font_file_raises(tmp_path: Path) -> None:
    with pytest.raises(ReportError, match="font file not found"):
        register_fonts(tmp_path)


def test_info_steps_print_no_status() -> None:
    step = CalcStep(
        id="b.B1.flexure.span1.note",
        group="flexure",
        title="Note",
        clause="cl. 1",
        formula="",
        substituted="",
        value="text",
        unit="-",
        check=Check(limit=0.0, comparator="<=", status="info"),
    )
    result = DesignResult.from_steps((step,))
    flat = squash("".join(pages_text(build_calc_sheet(HEADER, result))))
    assert "✓OK" not in flat.replace("Overall:✓OK", "")
    assert "FAILS" not in flat
