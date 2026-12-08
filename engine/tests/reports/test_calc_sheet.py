"""PDF calc sheet layout (spec 06 step 1, unit 2.8). Tests that need every step use
detail "full"; the "standard" level (step 2a) is tested at the end.

Text is read back with pypdf. Comparisons drop whitespace, because a long line wraps in the
PDF and the extractor puts a line break where the wrap fell.
"""

import re
import subprocess
import sys
from dataclasses import replace
from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfReader
from pypdf.generic import DictionaryObject
from reportlab.graphics.shapes import String
from reportlab.pdfbase.pdfmetrics import stringWidth

import engine.reports.styles as styles
from engine.analysis import diagram
from engine.analysis.beam_model import SupportType
from engine.calc_trace import CalcStep, Check, DesignResult
from engine.calc_trace.schemas import DesignResultModel
from engine.codes.base import CodeSettings
from engine.codes.bs8110.beam import Flange
from engine.codes.bs8110.code import BS8110
from engine.design.quick_beam import QuickBeamInput, QuickPointLoad, design_quick_beam
from engine.design.quick_beam_codes import BS8110BeamInputs
from engine.detailing.bars import BarArrangement
from engine.reports.beam_sheet import beam_section_rows
from engine.reports.calc_sheet import DISCLAIMER, SheetHeader, build_calc_sheet, status_label
from engine.reports.diagrams import HEIGHT, beam_diagrams, envelope_drawing, split_label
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
from engine.reports.sheet_content import StepBlock, raw_location, select_content

P, FR = SupportType.PINNED, SupportType.FREE

HEADER = SheetHeader(
    job_number="J-0001",
    project="Reference beam",
    element_id="B1",
    code_label="BS 8110-1:1997 + Amd 3 (2007)",
    code_short="BS 8110 Amd 3",
    date_text="2026-11-13",
    revision="A",
)


def beam(**changes: object) -> QuickBeamInput:
    """Founder three-moment reference: spans 6/4/6 m, pinned, gk 25, qk 10 kN/m.
    BS 8110 material keys (fcu_MPa, fy_MPa, fyv_MPa, exposure) go to `code_inputs`."""
    materials: dict[str, object] = {
        "fcu_MPa": 30.0,
        "fy_MPa": 460.0,
        "fyv_MPa": 460.0,
        "exposure": "mild",
    }
    for key in list(materials):
        if key in changes:
            materials[key] = changes.pop(key)
    base = QuickBeamInput(
        element_id="B1",
        spans_mm=(6000.0, 4000.0, 6000.0),
        supports=(P, P, P, P),
        b_mm=300.0,
        h_mm=600.0,
        flange=None,
        cover_mm=30.0,
        link_diameter_mm=10.0,
        link_legs=2,
        aggregate_mm=20.0,
        main_bar_diameter_mm=20.0,
        dead_udl_N_per_mm=(25.0, 25.0, 25.0),
        imposed_udl_N_per_mm=(10.0, 10.0, 10.0),
        point_loads=(),
        include_self_weight=False,
        concrete_unit_weight_kN_per_m3=24.0,
        code=BS8110(),
        code_inputs=BS8110BeamInputs(**materials),  # type: ignore[arg-type]
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def textbook() -> QuickBeamInput:
    """structuralguide.com "Beam Design to BS 8110" (SS 8 m, M 250 kN·m, d 550): K 0.147,
    z 437.0; founder hand calc As 1430 (Amd 3). 3Y25 pinned: the published d 550 is for φ25
    (the 1.2 bar rule alone picks 2Y32)."""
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
        tension_bars={"span1": BarArrangement(3, 25.0)},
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
    return build_calc_sheet(HEADER, design("reference"), detail="full")


def test_output_is_a_pdf_and_byte_identical_on_rebuild(reference_pdf: bytes) -> None:
    assert reference_pdf.startswith(b"%PDF-")
    assert build_calc_sheet(HEADER, design("reference"), detail="full") == reference_pdf
    standard = build_calc_sheet(HEADER, design("reference"))
    assert standard == build_calc_sheet(HEADER, design("reference"))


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
    flat = squash("".join(pages_text(build_calc_sheet(HEADER, result, detail="full"))))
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


def test_status_label_works_before_any_sheet_is_built() -> None:
    """A fresh interpreter (no font registered by an earlier test or sheet): the glyph
    lookup registers the fonts itself instead of raising KeyError."""
    code = (
        "from engine.reports.styles import status_label\n"
        "assert status_label('fail') == '\\u2717 FAILS', status_label('fail')\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_status_label_prints_the_word_alone_without_the_glyph(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(styles, "has_glyph", lambda font, char: False)
    assert status_label("pass") == "OK"
    assert status_label("fail") == "FAILS"


def test_failing_checks_print_fails_text_beside_each_failing_step() -> None:
    result = design("shallow_failing")
    assert result.status == "fail"
    failing = [s for s in result.steps if s.check is not None and s.check.status == "fail"]
    assert failing
    flat = squash("".join(pages_text(build_calc_sheet(HEADER, result, detail="full"))))
    assert flat.count("✗FAILS") == len(failing) + 1  # + the overall line
    assert f"Overall:✗FAILS({len(failing)}of" in flat


def test_passing_result_overall_line(reference_pdf: bytes) -> None:
    flat = squash(pages_text(reference_pdf)[-1])
    assert "Overall:✓OK(allcheckspass)" in flat
    # Founder checker review: the summary names the governing STRENGTH check.
    # 0.99 since support B is 3Y20 (1.2 bar rule; 0.98 with 4Y16).
    assert "Governingstrengthcheck:Shearutilisation(links),Span1,rightend,utilisation0.99" in flat


def test_summaries_print_when_given() -> None:
    pdf = build_calc_sheet(
        HEADER,
        design("textbook"),
        element_summary=[("Section", "b 225 mm × h 597.5 mm")],
        reinforcement_summary=[("Span 1 bottom", "3Y25")],
    )
    flat = squash("".join(pages_text(pdf)))
    assert "Designbasis" in flat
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
    diagrams = beam_diagrams(design_quick_beam(CASES[name]).analysis)
    labels = [p.label for p in (*diagrams.moment.labels, *diagrams.shear.labels)]
    sans_texts = [DISCLAIMER, *labels, *(s.title + s.clause for s in model.steps)]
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
    assert build_calc_sheet(HEADER, result, diagrams=diagrams).startswith(b"%PDF-")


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


# --- Detail level "standard" (spec 06 step 2a) -----------------------------------------------


def standard_pdf(name: str) -> bytes:
    beam_result = design_quick_beam(CASES[name])
    return build_calc_sheet(
        HEADER,
        beam_result.design,
        sections=beam_section_rows(beam_result),
        diagrams=beam_diagrams(beam_result.analysis),
    )


def blocks(name: str) -> dict[str, StepBlock]:
    model = DesignResultModel.from_domain(design(name))
    return {b.group: b for b in select_content(model.steps, "standard").blocks}


def locations(block: StepBlock) -> set[str | None]:
    return {raw_location(s) for s in block.steps}


def test_standard_is_the_default_and_fits_five_pages_for_the_reference_beam() -> None:
    """Founder (2026-11-14): 5 pages accepted once the BMD/SFD print (4 before step 2b)."""
    pdf = standard_pdf("reference")
    assert len(PdfReader(BytesIO(pdf)).pages) <= 5
    beam_result = design_quick_beam(beam())
    full = build_calc_sheet(
        HEADER, beam_result.design, detail="full", diagrams=beam_diagrams(beam_result.analysis)
    )
    assert len(PdfReader(BytesIO(pdf)).pages) < len(PdfReader(BytesIO(full)).pages)


def test_governing_section_per_group_for_the_reference_beam() -> None:
    by_group = blocks("reference")
    # Flexure (strength): As / As,prov, span 1 827.3 / 942.5 (3Y20) = 0.878 beats support B
    # 723.1 / 942.5 (3Y20, 1.2 bar rule) = 0.767.
    assert locations(by_group["flexure"]) == {"span1"}
    assert by_group["flexure"].heading == "Governing section: Span 1 (utilisation 0.88)"
    # Detailing has no strength check (minimum steel, spacing, cover are not utilisations):
    # largest design moment, span 1 (168.5 = span 3, first wins).
    assert locations(by_group["detailing"]) == {"span1"}
    assert by_group["detailing"].heading.endswith("(largest design action)")
    # Geometry follows the flexure section.
    assert locations(by_group["geometry"]) == {"span1"}
    for block in by_group.values():
        assert block.failures == ()


def test_shear_governs_by_utilisation_then_design_shear() -> None:
    model = DesignResultModel.from_domain(design("reference"))
    shear = [s for s in model.steps if s.group == "shear"]
    by_location: dict[str | None, float] = {}
    for step in shear:
        u = step.check.utilisation if step.check and step.check.strength else None
        if u is not None:
            key = raw_location(step)
            by_location[key] = max(by_location.get(key, 0.0), u)
    best = max(by_location.values())
    governing = locations(blocks("reference")["shear"])
    assert governing == {next(k for k, v in by_location.items() if v == best)}


def test_every_failing_step_is_printed_in_standard() -> None:
    result = design("shallow_failing")
    model = DesignResultModel.from_domain(result)
    content = select_content(model.steps, "standard")
    printed = {s.id for b in content.blocks for s in (*b.steps, *b.failures)}
    failing = [s for s in model.steps if s.check is not None and s.check.status == "fail"]
    assert failing
    assert {s.id for s in failing} <= printed
    outside = [s for b in content.blocks for s in b.failures]
    assert outside, "expected failures outside the governing sections"
    flat = squash("".join(pages_text(standard_pdf("shallow_failing"))))
    assert "Otherfailingchecks" in flat
    for step in failing:
        assert step.check is not None
        assert squash(step.title + step.formula) in flat or squash(step.title) in flat
        assert squash(step.check.relation_text) in flat


def test_standard_prints_a_subset_of_full_with_the_panel_strings() -> None:
    result = design("reference")
    model = DesignResultModel.from_domain(result)
    content = select_content(model.steps, "standard")
    flat = squash("".join(pages_text(standard_pdf("reference"))))
    shown = [*content.basis, *content.results, *(s for b in content.blocks for s in b.steps)]
    assert {s.id for s in shown} < {s.id for s in model.steps}
    for step in shown:
        value = f"{step.value_text} {step.unit_text}" if step.unit_text else step.value_text
        assert squash(f"= {value}") in flat, step.id
        if step.substituted:
            assert squash(step.substituted) in flat, step.id
        if step.check is not None and step.check.status != "info":
            assert squash(step.check.relation_text) in flat, step.id
    # Steps of sections that do not govern are not printed (e.g. span 3 deflection).
    assert "beam.B1.deflection.span3.actual" not in {s.id for s in shown}


def test_design_loads_print_as_an_arrangement_by_span_matrix() -> None:
    flat = squash("".join(pages_text(standard_pdf("reference"))))
    for name in ("allspansloaded", "alternatespans1,3loaded", "alternatespan2loaded"):
        assert name in flat
    # Founder three-moment reference: 1.4 × 25 + 1.6 × 10 = 51.0 kN/m.
    assert "w=1.4×25+1.6×10=51.0kN/m" in flat
    assert "w=1×25+0×10=25.0kN/m" in flat


def test_section_rows_are_the_step_strings() -> None:
    rows = {(r.location, r.kind): r for r in beam_section_rows(design_quick_beam(beam()))}
    span1 = rows[("Span 1", "sagging")]
    assert (span1.design_action, span1.required, span1.reinforcement) == (
        "168.5 kN·m",
        "827 mm²",
        "3Y20",
    )
    # Utilisation = strength checks only (founder checker review, 2026-11-14):
    # span 1 As 827.3 / As,prov 942.5 = 0.878; span 2 As 55.81 / 339.3 (3Y12) = 0.164,
    # not the minimum-steel ratio 234 / 236 = 0.99 shown before (a detailing check).
    assert span1.utilisation == "0.88"
    span2 = rows[("Span 2", "sagging")]
    assert (span2.reinforcement, span2.utilisation) == ("3Y12", "0.16")
    support = rows[("Support B", "hogging")]
    # Support B 3Y20 (1.2 bar rule): As 723.1 / 942.5 = 0.767.
    assert (support.design_action, support.reinforcement) == ("148.8 kN·m", "3Y20")
    assert support.utilisation == "0.77"
    # Shear: Asv/sv 0.3902 → sv 157.08 / 0.3902 = 402.5 → provided 400 (25 mm steps);
    # (Asv/sv)prov 157.08 / 400 = 0.3927; utilisation 0.3902 / 0.3927 = 0.994.
    shear = rows[("Span 1, right end", "shear")]
    assert shear.design_action == "177.8 kN"
    assert shear.required == "0.390 mm²/mm"
    assert (shear.reinforcement, shear.utilisation) == ("φ10 2 legs @ 400", "0.99")
    # Minimum links at 0.75d = 414 → 400: 0.300 / (157.08 / 400) = 0.764.
    left = rows[("Span 1, left end", "shear")]
    assert (left.reinforcement, left.utilisation) == ("φ10 2 legs @ 400", "0.76")
    assert all(r.status == "pass" for r in rows.values())


def test_section_table_prints_every_row() -> None:
    beam_result = design_quick_beam(beam())
    flat = squash("".join(pages_text(standard_pdf("reference"))))
    assert "Sections" in flat
    for row in beam_section_rows(beam_result):
        cells = (row.design_action, row.required, row.reinforcement, row.utilisation)
        assert squash(f"{row.location} ({row.kind})" + "".join(cells) + "✓OK") in flat


def test_failing_section_rows_print_fails() -> None:
    beam_result = design_quick_beam(CASES["shallow_failing"])
    rows = beam_section_rows(beam_result)
    assert any(r.status == "fail" for r in rows)
    flat = squash("".join(pages_text(standard_pdf("shallow_failing"))))
    for row in rows:
        label = "✗FAILS" if row.status == "fail" else "✓OK"
        assert squash(f"{row.location} ({row.kind})") + squash(row.design_action) in flat
        assert squash(row.utilisation) + label in flat


# --- BMD / SFD (spec 06 step 2b) --------------------------------------------------------------


def drawn_strings(drawing: object) -> dict[str, float]:
    """Text of each String in a drawing → its y (page y grows upwards)."""
    return {c.text: c.y for c in drawing.contents if isinstance(c, String)}  # type: ignore[attr-defined]


def test_diagram_labels_are_the_engine_peak_labels() -> None:
    """Same peaks as the calc panel (analysis.diagram), founder three-moment reference."""
    beam_result = design_quick_beam(beam())
    diagrams = beam_diagrams(beam_result.analysis)
    spans_mm = [6000.0, 4000.0, 6000.0]
    assert diagrams.moment.labels + diagrams.shear.labels == tuple(
        diagram.peaks(beam_result.analysis, spans_mm)
    )
    labels = [p.label for p in diagrams.moment.labels]
    assert "168.5 kN·m @ 2.57 m" in labels
    assert "-148.8 kN·m @ 6.00 m" in labels


@pytest.mark.parametrize("name", ["reference", "cantilever_point"])
def test_every_peak_label_prints_in_the_pdf(name: str) -> None:
    diagrams = beam_diagrams(design_quick_beam(CASES[name]).analysis)
    flat = squash("".join(pages_text(standard_pdf(name))))
    assert "Bendingmomentenvelope(kN·m)" in flat and "Shearforceenvelope(kN)" in flat
    for peak in (*diagrams.moment.labels, *diagrams.shear.labels):
        value, at = split_label(peak.label)
        assert squash(value) in flat and squash(at) in flat, peak.label


def test_sagging_drawn_below_the_line_and_hogging_above() -> None:
    diagrams = beam_diagrams(design_quick_beam(beam()).analysis)
    ys = drawn_strings(envelope_drawing(diagrams.moment, 400.0, positive_down=True))
    for peak in diagrams.moment.labels:
        value, _ = split_label(peak.label)
        assert (ys[value] < HEIGHT / 2) == (peak.value > 0), peak.label


def test_positive_shear_drawn_above_the_line() -> None:
    diagrams = beam_diagrams(design_quick_beam(beam()).analysis)
    ys = drawn_strings(envelope_drawing(diagrams.shear, 400.0, positive_down=False))
    signs = {p.value > 0 for p in diagrams.shear.labels}
    assert signs == {True, False}
    for peak in diagrams.shear.labels:
        value, _ = split_label(peak.label)
        assert (ys[value] > HEIGHT / 2) == (peak.value > 0), peak.label


def test_diagram_curves_break_at_supports_and_pass_through_peaks() -> None:
    diagrams = beam_diagrams(design_quick_beam(beam()).analysis)
    moment = diagrams.moment.segments
    assert [(s[0].x_m, s[-1].x_m) for s in moment] == [(0.0, 6.0), (6.0, 10.0), (10.0, 16.0)]
    assert len(diagrams.shear.segments) == 3
    sag = next(p for p in diagrams.moment.labels if p.location == "span1")
    assert any(p.x_m == sag.x_m and p.max == sag.value for p in moment[0])


def test_cantilever_diagram_hand_calc() -> None:
    """Cantilever root (support B), w = 1.4 × 25 + 1.6 × 10 = 51 kN/m, tip point
    1.4 × 20 + 1.6 × 10 = 44 kN: M = -51 × 2² / 2 - 44 × 2 = -190.0 kN·m. Shear label = the
    larger |V| either side of B: cantilever side 51 × 2 + 44 = 146 kN; span 1 side (span 1
    and cantilever loaded) R_A = (51 × 6 × 3 - 190) / 6 = 121.33, V = 306 - 121.33 =
    184.67 kN, which governs."""
    diagrams = beam_diagrams(design_quick_beam(CASES["cantilever_point"]).analysis)
    root_m = next(p for p in diagrams.moment.labels if p.location == "supportB")
    root_v = next(p for p in diagrams.shear.labels if p.location == "supportB")
    assert root_m.value == pytest.approx(-190.0, rel=1e-6)
    assert abs(root_v.value) == pytest.approx(184.6667, rel=1e-5)


@pytest.mark.parametrize("name", list(CASES))
def test_diagram_labels_do_not_overlap_and_stay_inside(name: str) -> None:
    register_fonts()
    diagrams = beam_diagrams(design_quick_beam(CASES[name]).analysis)
    for envelope, positive_down in ((diagrams.moment, True), (diagrams.shear, False)):
        drawing = envelope_drawing(envelope, styles.CONTENT_WIDTH, positive_down)
        boxes = []
        for c in drawing.contents:
            if isinstance(c, String):
                w = stringWidth(c.text, c.fontName, c.fontSize)
                x0 = {"start": c.x, "middle": c.x - w / 2, "end": c.x - w}[c.textAnchor]
                # descender ~0.25 em below the baseline, cap height ~0.75 em above
                boxes.append((c.text, x0, x0 + w, c.y - 0.25 * c.fontSize, c.y + 0.75 * c.fontSize))
        for text, x0, x1, y0, y1 in boxes:
            assert x0 >= 0 and x1 <= styles.CONTENT_WIDTH and y0 >= 0 and y1 <= HEIGHT, text
        for i, a in enumerate(boxes):
            for b in boxes[i + 1 :]:
                apart = a[2] <= b[1] or b[2] <= a[1] or a[4] <= b[3] or b[4] <= a[3]
                assert apart, (a[0], b[0])


def test_sheet_with_diagrams_is_byte_identical_on_rebuild() -> None:
    assert standard_pdf("reference") == standard_pdf("reference")


def test_split_label() -> None:
    assert split_label("168.5 kN·m @ 2.57 m") == ("168.5 kN·m", "@ 2.57 m")
    assert split_label("no at") == ("no at", "")
