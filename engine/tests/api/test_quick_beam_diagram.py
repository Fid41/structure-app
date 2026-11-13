"""BMD/SFD data in the quick beam response (spec 05 step 3): plot series and peak labels.

Reference: founder three-moment hand calc (tracker 2.2), spans 6/4/6 m pinned, gk 25,
qk 10 kN/m, BS 8110: span 1 sag 168.49 kN·m at x = 2.5705 m, M_B -148.75 kN·m,
span 2 sag 11.75 kN·m at mid-span. 1 % tolerance. Labels must equal the analysis steps.
"""

from typing import Any

import pytest

from engine.api.v1.quick_beam_schemas import PeakOut, QuickBeamResponse

from .test_quick_beam import body, post


def response(**changes: Any) -> QuickBeamResponse:
    reply = post(body(**changes))
    assert reply.status_code == 200, reply.text
    return QuickBeamResponse.model_validate(reply.json())


def peak(result: QuickBeamResponse, kind: str, location: str) -> PeakOut:
    return next(p for p in result.analysis.peaks if p.kind == kind and p.location == location)


def step_text(result: QuickBeamResponse, step_id: str) -> str:
    return next(s.value_text for s in result.design.steps if s.id == step_id)


def test_moment_peaks_match_the_reference_and_the_analysis_steps() -> None:
    result = response()
    sag1 = peak(result, "moment", "span1")
    assert sag1.value == pytest.approx(168.49, rel=0.01)
    assert sag1.x_m == pytest.approx(2.5705, rel=0.01)
    assert sag1.label == f"{step_text(result, 'beam.B1.analysis.span1.M_sag')} kN·m @ 2.57 m"
    hog_b = peak(result, "moment", "supportB")
    assert hog_b.value == pytest.approx(-148.75, rel=0.01)
    assert hog_b.x_m == pytest.approx(6.0)
    assert hog_b.label == f"{step_text(result, 'beam.B1.analysis.supportB.M_hog')} kN·m @ 6.00 m"
    # Solver gives -148.7499999998…; the printed value rounds half away from zero like +148.75.
    assert hog_b.label == "-148.8 kN·m @ 6.00 m"
    assert step_text(result, "beam.B1.flexure.supportB.M") == "148.8"
    sag2 = peak(result, "moment", "span2")
    assert sag2.value == pytest.approx(11.75, rel=0.01)
    assert sag2.x_m == pytest.approx(8.0)  # x from the beam's left end: 6 + 4/2
    assert sag2.label.endswith("kN·m @ 8.00 m")
    # Pinned end supports do not hog.
    assert {p.location for p in result.analysis.peaks if p.kind == "moment"} == {
        "span1",
        "span2",
        "span3",
        "supportB",
        "supportC",
    }


def test_shear_peak_is_the_largest_end_shear_at_each_support() -> None:
    result = response()
    shears = {p.location: p for p in result.analysis.peaks if p.kind == "shear"}
    assert list(shears) == ["supportA", "supportB", "supportC", "supportD"]
    steps = {s.id: s for s in result.design.steps}
    left = steps["beam.B1.analysis.span1.V_right"].value
    right = steps["beam.B1.analysis.span2.V_left"].value
    assert isinstance(left, float) and isinstance(right, float)
    b = shears["supportB"]
    assert abs(b.value) == pytest.approx(max(left, right))
    assert b.value < 0  # V = dM/dx: the right end of span 1 governs and is negative
    assert b.x_m == pytest.approx(6.0)
    assert b.label.endswith("kN @ 6.00 m")
    assert shears["supportA"].value > 0


def test_plot_series_use_x_from_the_left_end_and_include_critical_points() -> None:
    result = response()
    spans = result.analysis.spans
    assert [s.x_start_m for s in spans] == pytest.approx([0.0, 6.0, 10.0])
    for span in spans:
        xs = [p.x_m for p in span.moment_plot]
        assert xs == sorted(xs)
        assert xs[0] == pytest.approx(span.x_start_m)
        assert xs[-1] == pytest.approx(span.x_start_m + span.length_m)
        for c in span.critical_points:
            assert any(p.x_m == pytest.approx(span.x_start_m + c.x_m) for p in span.moment_plot)
        assert len(span.shear_plot) == len(span.x_m)
        assert span.shear_plot[0].x_m == pytest.approx(span.x_start_m)
    sag1 = peak(result, "moment", "span1")
    assert max(p.moment_max_kNm for p in spans[0].moment_plot) == pytest.approx(sag1.value)


def test_cantilever_has_root_hogging_and_root_shear_only() -> None:
    result = response(
        spans_m=[4],
        supports=["fixed", "free"],
        dead_udl_kN_per_m=[10],
        imposed_udl_kN_per_m=[5],
    )
    labels = [(p.kind, p.location) for p in result.analysis.peaks]
    assert labels == [("moment", "supportA"), ("shear", "supportA")]
    root = peak(result, "moment", "supportA")
    # 1.4 × 10 + 1.6 × 5 = 22 kN/m; M = 22 × 4² / 2 = 176 kN·m (hogging).
    assert root.value == pytest.approx(-176.0, rel=1e-6)
    assert root.label == "-176.0 kN·m @ 0.00 m"
    assert peak(result, "shear", "supportA").label == "88.0 kN @ 0.00 m"
