"""Same beam, both codes: two valid calc sheets (spec 07 step 4a, unit 2.9).

Spec 07 step 4: same UI, same calc panel, same PDF generator; the EC2 sheet cites EC2 clauses
and has no BS terms (search for "fcu"). Beams: the founder three-moment reference (6/4/6 m,
gk 25, qk 10 kN/m) and the structuralguide textbook beam (SS 8 m, M 250 kN·m).
"""

from typing import Any

import pytest

from engine.api.auth import TOKEN_HEADER
from engine.codes.ec2 import factors as ec2_factors
from engine.design.quick_beam import (
    DETAILING_ASSUMPTION_CLAUSE,
    GEOMETRY_CLAUSE,
    SELF_WEIGHT_CLAUSE,
)

from .test_quick_beam import body as bs_body
from .test_quick_beam_ec2 import ec2
from .test_reports import HEADER, TOKEN, client, post, squash, text

# Clause texts that are not design code clauses: shared by both codes, plus the EC2 practice
# limit reference (x/d ≤ 0.45, z ≤ 0.95d; founder 2026-11-14).
SHARED_CLAUSES = {GEOMETRY_CLAUSE, SELF_WEIGHT_CLAUSE, DETAILING_ASSUMPTION_CLAUSE, "n/a"}
EC2_PRACTICE_CLAUSES = {ec2_factors.PRACTICE_LIMIT_REF}
# BS 8110 tables cited by the BS designers (EC2's own Table 3.1 is allowed).
BS_TABLES = (
    "Table 3.3 ",
    "Table 3.7",
    "Table 3.8",
    "Table 3.9",
    "Table 3.10",
    "Table 3.11",
    "Table 3.25",
    "Table 3.28",
)
BS_TERMS = (
    "fcu",
    "BS 8110",
    "BS8110",
    "γms",
    "fyv",
    "Asv",
    "0.87 fy",
    "0.87fy",
    "0.95fy",
    "0.95 fy",
    *BS_TABLES,
)
TEXTBOOK = {
    "spans_m": [8],
    "supports": ["pinned", "pinned"],
    "b_mm": 225,
    "h_mm": 597.5,
    "cover_mm": 25,
    "main_bar_diameter_mm": 25,
    "dead_udl_kN_per_m": [12.5],
    "imposed_udl_kN_per_m": [8.59375],
}
PAIRS: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {
    "reference": (bs_body(), ec2()),
    "textbook": (bs_body(**TEXTBOOK, fcu_MPa=25), ec2(**TEXTBOOK, fck_MPa=25)),
}


def pdf_text(beam: dict[str, Any], detail: str = "full") -> str:
    response = post({"beam": beam, "header": HEADER, "detail": detail})
    assert response.status_code == 200, response.text
    assert response.content.startswith(b"%PDF-")
    return text(bytes(response.content))


def panel(beam: dict[str, Any]) -> dict[str, Any]:
    response = client().post("/api/v1/quick/beam", json=beam, headers={TOKEN_HEADER: TOKEN})
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


@pytest.mark.parametrize("name", list(PAIRS))
@pytest.mark.parametrize("detail", ["standard", "full"])
def test_same_beam_gives_two_valid_sheets(name: str, detail: str) -> None:
    bs, ec = PAIRS[name]
    bs_text, ec_text = pdf_text(bs, detail), pdf_text(ec, detail)
    assert "BS 8110" in bs_text and "fcu" in bs_text
    assert "EN 1992-1-1" not in bs_text
    assert "BS EN 1992-1-1:2004 + UK NA" in ec_text
    for term in BS_TERMS:
        assert term not in ec_text, term


@pytest.mark.parametrize("name", list(PAIRS))
def test_ec2_sheet_uses_fck_and_fyd(name: str) -> None:
    ec_text = pdf_text(PAIRS[name][1])
    for term in ("fck", "fyd", "fyk", "EC2 UK NA"):
        assert term in ec_text, term


@pytest.mark.parametrize("name", list(PAIRS))
def test_ec2_clauses_are_ec2_clauses(name: str) -> None:
    for step in panel(PAIRS[name][1])["design"]["steps"]:
        clause = step["clause"]
        assert "BS 8110" not in clause, step["id"]
        allowed = SHARED_CLAUSES | EC2_PRACTICE_CLAUSES
        assert clause in allowed or "EN 199" in clause, (step["id"], clause)


@pytest.mark.parametrize("name", list(PAIRS))
def test_bs8110_clauses_are_bs8110_clauses(name: str) -> None:
    for step in panel(PAIRS[name][0])["design"]["steps"]:
        clause = step["clause"]
        assert "EN 199" not in clause, step["id"]


@pytest.mark.parametrize("name", list(PAIRS))
def test_ec2_pdf_prints_the_calc_panel_text(name: str) -> None:
    """Same PDF generator: every string the EC2 calc panel shows is in the full PDF."""
    beam = PAIRS[name][1]
    response = panel(beam)
    flat = squash(pdf_text(beam))
    for step in response["design"]["steps"]:
        check = step["check"]
        relation = check["relation_text"] if check and check["status"] != "info" else ""
        for part in (step["clause"], step["title"], step["formula"], step["substituted"]):
            assert squash(part) in flat, (step["id"], part)
        assert squash(f"={step['value_text']}{step['unit_text']}") in flat, step["id"]
        assert squash(relation) in flat, (step["id"], relation)
    for section in response["sections"]:
        assert squash(section["reinforcement"]) in flat, section


def test_ec2_design_basis_rows() -> None:
    ec_text = squash(pdf_text(ec2(delta_c_dev_mm=5), "standard"))
    for row in (
        "fck=30N/mm²(C30/37)",
        "fyk=500N/mm²,fywk=500N/mm²",
        "dg20mm,Δcdev5mm",
        "Supportspartitionsliabletodamage",
        "EN1990Expr.(6.10)",
    ):
        assert row in ec_text, row


def test_ec2_section_table_shows_required_links() -> None:
    standard = pdf_text(ec2(), "standard")
    links = panel(ec2())
    required = next(
        s for s in links["design"]["steps"] if s["id"] == "beam.B1.shear.span1-left.asw_s"
    )
    assert squash(f"{required['value_text']}{required['unit_text']}") in squash(standard)
