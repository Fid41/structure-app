"""Spec 22 step 2e: strip, combined and strap footings of both codes against the independent
hand calculation (`foundation_hand_calc.py`), within 2 % (code-standards §3).

Cases: the founder's sheet geometries (`foundation_cases.py`), each designed to BS 8110
(Amd 3, C30, fy 460, 1.4Gk + 1.6Qk) and to EC2 (UK NA, C25/30, fyk 500, Expr. 6.10). The hand
calculation takes from the engine only the bar sizes chosen (they set d) and the steel
provided (it sets vc / VRd,c). The table in docs/verification/foundations.md is printed by
`python -m verification.test_foundations` (run from engine/tests)."""

import math
import re
from dataclasses import dataclass

import pytest

from verification import foundation_cases as fc
from verification import foundation_hand_calc as hc
from verification.foundation_cases import Code, Result

TOLERANCE = 0.02
CODES: tuple[Code, ...] = ("BS8110", "EC2")
FCU, FY, FCK, FYK = 30.0, 460.0, 25.0, 500.0


@dataclass(frozen=True)
class Row:
    case: str
    code: str
    quantity: str
    unit: str
    engine: float
    hand: float

    @property
    def difference(self) -> float:
        if self.hand == 0:
            return 0.0 if self.engine == 0 else math.inf
        return (self.engine - self.hand) / abs(self.hand)


def bar(text: str) -> float:
    """The first bar size in a label: "Y16 @ 200" or "5Y25" → 16 / 25."""
    found = re.search(r"[YHTR](\d+)", text)
    assert found, text
    return float(found.group(1))


def as_required(code: Code, m_nmm: float, b: float, d: float) -> float:
    if code == "BS8110":
        return hc.bs_as(m_nmm, b, d, FCU, FY, 1.15)
    return hc.ec2_as(m_nmm, b, d, FCK, FYK)


def shear_resistance(code: Code, r: Result, key: str, b: float, d: float) -> tuple[float, float]:
    """(engine, hand): vc in N/mm² (BS 8110) or VRd,c in kN (EC2), at the engine's As,prov."""
    as_prov = r.value(f"{key}.as_prov")
    if code == "BS8110":
        return r.value(f"{key}.shear.vc"), hc.bs_vc(as_prov, b, d, FCU)
    return r.value(f"{key}.shear.v_rd_c"), hc.ec2_vrdc(as_prov, b, d, FCK) / 1e3


def strip_rows(sheet: Code, code: Code) -> list[Row]:
    t, gk, qk, b, h, _, _, cover, _ = fc.STRIPS[sheet]
    r = fc.strip(sheet, code, original=False)
    g, q = fc.GAMMA[code]
    d = h - cover - bar(r.text("strip.y.bars")) / 2
    m, v = hc.strip_actions((g * gk + q * qk) * 1e3, b, t, d)
    v_key = "strip.y.shear.V" if code == "BS8110" else "strip.y.shear.v_ed"
    case = f"Strip ({sheet} sheet, B {b:.0f})"
    rows = [
        Row(case, code, "d", "mm", r.value("strip.y.d"), d),
        Row(case, code, "M at the wall face", "kN·m/m", r.value("strip.y.M"), m / 1e6),
        Row(case, code, "V at d from the face", "kN/m", r.value(v_key), v / 1e3),
        Row(case, code, "As", "mm²/m", r.value("flexure.y.As"), as_required(code, m, 1000, d)),
    ]
    engine, hand = shear_resistance(code, r, "strip.y", 1000, d)
    return [*rows, Row(case, code, "vc / VRd,c", "N/mm² / kN", engine, hand)]


def combined_rows(sheet: Code, code: Code) -> list[Row]:
    c = fc.COMBINED[sheet]
    r = fc.combined(sheet, code, original=False)
    g, q = fc.GAMMA[code]
    (c1, gk1, qk1), (c2, gk2, qk2) = c.columns
    length, width, h = c.size_mm
    u1 = c.projection_mm
    n1, n2 = (g * gk1 + q * qk1) * 1e3, (g * gk2 + q * qk2) * 1e3
    beam = hc.Beam1D(length, ((u1, n1), (u1 + c.spacing_mm, n2)))
    bottom, top = bar(r.text("bottom_x.bars")), bar(r.text("top_x.bars"))
    d_bottom, d_top = h - c.cover_mm - bottom / 2, h - c.cover_mm - top / 2
    d_y = h - c.cover_mm - bottom - bar(r.text("C2_y.bars")) / 2
    a = hc.combined_actions(beam, (c1, c2), d_top, d_bottom)
    v_inner = "shear_inner.V" if code == "BS8110" else "shear_inner.v_ed"
    case = f"Combined ({sheet} sheet)"
    rows = [
        Row(case, code, "d, top", "mm", r.value("combined.top_x.d"), d_top),
        Row(case, code, "Hogging M", "kN·m", r.value("combined.top_x.M"), a["hog"] / 1e6),
        Row(
            case,
            code,
            "As, top",
            "mm²",
            r.value("flexure.top_x.As"),
            as_required(code, a["hog"], width, d_top),
        ),
        Row(
            case,
            code,
            "Sagging M at a face",
            "kN·m",
            r.value("combined.bottom_x.M"),
            a["sag"] / 1e6,
        ),
        Row(case, code, "V at d, inner faces", "kN", r.value(v_inner), a["v_inner"] / 1e3),
    ]
    if any(k.endswith(".shear_outer.V") for k in r.steps):
        rows.append(
            Row(
                case,
                code,
                "V at d, outer faces",
                "kN",
                r.value("shear_outer.V"),
                a["v_outer"] / 1e3,
            )
        )
    for k, (side, n) in enumerate(((c1, n1), (c2, n2))):
        m = hc.transverse_moment(n, width, side)
        rows.append(
            Row(
                case,
                code,
                f"Transverse M, C{k + 1}",
                "kN·m",
                r.value(f"combined.C{k + 1}_y.M"),
                m / 1e6,
            )
        )
    # band under C2: its width + 1.5d each side, cut at the footing end and halfway to C1
    u2 = u1 + c.spacing_mm
    reach = c2 / 2 + 1.5 * d_y
    width_band = min(reach, length - u2) + min(reach, c.spacing_mm / 2)
    m2 = hc.transverse_moment(n2, width, c2)
    rows.append(
        Row(
            case,
            code,
            "As, C2 band",
            "mm²",
            r.value("flexure.C2_y.As"),
            as_required(code, m2, width_band, d_y),
        )
    )
    return rows


def strap_rows(code: Code) -> list[Row]:
    r = fc.strap(code)
    g_factor = fc.GAMMA[code][0]
    (c1, gk1, qk1), (c2, _, _) = fc.STRAP_COLUMNS
    gq = fc.GAMMA[code]
    b, h = fc.STRAP_BEAM_MM
    l1, b1, _ = fc.STRAP_PAD_MM
    p1 = (gq[0] * gk1 + gq[1] * qk1) * 1e3
    g = b * h * fc.UNIT_WEIGHT[code] * 1e-6 * g_factor
    s = hc.Strap(p1, c1, c2, fc.STRAP_SPACING_MM, l1, g)
    d_beam = h - 40 - 10 - bar(r.text("detailing.strap.bars")) / 2
    v = max(s.shear_at_column_face(), s.shear_between_pads())
    pad_m = (s.r1 / l1 * 1000) / b1 * ((b1 - b) / 2) ** 2 / 2
    case = "Strap (EC2 sheet)"
    return [
        Row(case, code, "R1, SLS Gk + Qk", "kN", r.value("strap.sls1.R1"), 1038.462),
        Row(case, code, "Strap hogging M", "kN·m", r.value("F1.strap.M"), s.hogging() / 1e6),
        Row(case, code, "Strap shear", "kN", r.value("F1.strap.V"), v / 1e3),
        Row(
            case,
            code,
            "As, strap",
            "mm²",
            r.value("flexure.strap.As"),
            as_required(code, s.hogging(), b, d_beam),
        ),
        Row(case, code, "Pad transverse M", "kN·m/m", r.value("boundary.strip.y.M"), pad_m / 1e6),
    ]


def rows() -> list[Row]:
    out: list[Row] = []
    for code in CODES:
        for sheet in CODES:
            out += strip_rows(sheet, code)
            out += combined_rows(sheet, code)
        out += strap_rows(code)
    return out


ROWS = rows()


@pytest.mark.parametrize("row", ROWS, ids=lambda r: f"{r.case}, {r.code}: {r.quantity}")
def test_engine_matches_the_hand_calculation(row: Row) -> None:
    assert abs(row.difference) <= TOLERANCE, row


def test_every_type_is_checked_in_both_codes() -> None:
    kinds = {(r.case.split(" ")[0], r.code) for r in ROWS}
    assert kinds == {(k, c) for k in ("Strip", "Combined", "Strap") for c in CODES}


def table() -> str:
    lines = ["| Case | Code | Quantity | Engine | Hand | Diff. |", "|---|---|---|---|---|---|"]
    for r in ROWS:
        lines.append(
            f"| {r.case} | {r.code} | {r.quantity} ({r.unit}) | {r.engine:.5g} | "
            f"{r.hand:.5g} | {100 * r.difference:+.4f} % |"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    print(table())
