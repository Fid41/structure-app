"""Spec 19 step 3c: slabs of both codes, engine against an independent hand calculation
(`slab_hand_calc.py`), within 2 % (code-standards §3): a corner and an edge two-way panel, a
one-way chain with unequal loads, a 1.5 m cantilever with a parapet and its back slab
(uplift). The table in docs/verification/slabs.md is printed by
`python -m verification.test_slabs` (run from engine/tests)."""

import math
from dataclasses import dataclass

import pytest

from engine.design.slab_designer import SlabDesign
from engine.model.elements import Beam
from engine.model.project import Project
from verification import slab_hand_calc as hc
from verification import slabs_cases as cases
from verification.slabs_cases import Code, value

TOLERANCE = 0.02  # code-standards §3
FLAG = 0.01  # marked for the founder in the document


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


def bars(label: str) -> tuple[float, float]:
    """ "Y10 @ 250" → (φ 10, As,prov 314.2 mm²/m)."""
    size, spacing = label.split("@")
    phi = float(size.strip().lstrip("YHT"))
    return phi, math.pi * phi**2 / 4 * 1000 / float(spacing)


def _section_bars(d: SlabDesign, location: str) -> str:
    found = next(s.bars for s in d.sections if s.location == location)
    assert found
    return found


def _edges(project: Project, d: SlabDesign) -> dict[str, str]:
    """Hogging edge sections by side: "long" (a beam along x, lx = 4.5 m across y) or "short"."""
    x = {n.id: (n.x_mm, n.y_mm) for n in project.nodes}
    beams = {e.id: e for e in project.elements if isinstance(e, Beam)}
    out: dict[str, str] = {}
    for s in d.sections:
        if s.face == "hogging" and s.location.startswith("edge_"):
            beam = beams[s.location.removeprefix("edge_")]
            along_x = x[beam.start_node][1] == x[beam.end_node][1]
            out["long" if along_x else "short"] = s.location
    return out


def panel_rows(code: Code, at: tuple[float, float], case: int, label: str) -> list[Row]:
    project = cases.grid(code)
    slab_id = cases.slab_at(project, *at)
    d = cases.designed(project)[slab_id]
    edges = _edges(project, d)
    gk = hc.gk_of(cases.H_mm, cases.FINISHES)
    panel = hc.Panel(case, 4.5, 6.0, cases.H_mm, gk, cases.QK, continuous_long_edges=1)
    n = (hc.n_bs if code == "BS8110" else hc.n_ec2)(gk, cases.QK)
    m = hc.panel_moments(panel, n)
    v = hc.panel_shears(panel, n)
    p = f"slab.{slab_id}."
    phi_x, as_x = bars(_section_bars(d, "x_span"))
    phi_y, _ = bars(_section_bars(d, "y_span"))
    dx = hc.outer_d(cases.H_mm, phi_x)
    dy = hc.inner_d(cases.H_mm, phi_x, phi_y)
    rows = [
        Row(label, code, "n", "kN/m²", value(d, p + "analysis.n"), n),
        Row(label, code, "Msx (mid-span)", "kN·m/m", value(d, p + "analysis.x_span.M"), m["Msx"]),
        Row(label, code, "Msy (mid-span)", "kN·m/m", value(d, p + "analysis.y_span.M"), m["Msy"]),
        Row(label, code, "dx", "mm", value(d, p + "geometry.x_span.d"), dx),
        Row(label, code, "dy", "mm", value(d, p + "geometry.y_span.d"), dy),
    ]
    k, z, as_req = hc.flexure(code, m["Msx"], dx)
    rows += [
        Row(label, code, "K (short span)", "-", value(d, p + "flexure.x_span.K"), k),
        Row(label, code, "z (short span)", "mm", value(d, p + "flexure.x_span.z"), z),
        Row(label, code, "As (short span)", "mm²/m", value(d, p + "flexure.x_span.As"), as_req),
    ]
    for side, key in (("long", "Msx,edge"), ("short", "Msy,edge")):
        loc = edges[side]
        phi, _ = bars(_section_bars(d, loc))
        de = hc.outer_d(cases.H_mm, phi) if side == "long" else hc.inner_d(cases.H_mm, phi_x, phi)
        _, _, as_edge = hc.flexure(code, m[key], de)
        rows += [
            Row(
                label,
                code,
                f"M ({side} edge, {loc})",
                "kN·m/m",
                value(d, f"{p}analysis.{loc}.M"),
                m[key],
            ),
            Row(label, code, f"d ({side} edge)", "mm", value(d, f"{p}geometry.{loc}.d"), de),
            Row(
                label, code, f"As ({side} edge)", "mm²/m", value(d, f"{p}flexure.{loc}.As"), as_edge
            ),
        ]
    long_edge = edges["long"]
    phi_e, as_e = bars(_section_bars(d, long_edge))
    de = hc.outer_d(cases.H_mm, phi_e)
    rows.append(
        Row(
            label,
            code,
            "V (long edge, continuous)",
            "kN/m",
            value(d, f"{p}shear.{long_edge}.{'V' if code == 'BS8110' else 'VEd'}"),
            v["Vx,cont"],
        )
    )
    if code == "BS8110":
        vc = hc.bs_slab_vc(de, as_e)
        rows.append(
            Row(label, code, "vc (long edge)", "N/mm²", value(d, f"{p}shear.{long_edge}.vc"), vc)
        )
        as_dfl = as_req  # As for the design moment, not As,min (Table 3.10 / cl. 7.4.2)
        allowable = hc.bs_allowable(m["Msx"], dx, as_dfl, as_x, continuous=True)
    else:
        vrdc = hc.ec2_vrdc_kN(de, as_e)
        rows.append(
            Row(
                label,
                code,
                "VRd,c (long edge)",
                "kN/m",
                value(d, f"{p}shear.{long_edge}.v_rd_c"),
                vrdc,
            )
        )
        as_dfl = as_req  # As for the design moment, not As,min (Table 3.10 / cl. 7.4.2)
        allowable = hc.ec2_allowable(as_dfl, dx, as_x, k_factor=1.3)  # one continuous long edge
    rows.append(
        Row(
            label,
            code,
            "allowable span/d",
            "-",
            value(d, p + "deflection.x_span.allowable"),
            allowable,
        )
    )
    return rows


def _strip_value(designs: dict[str, SlabDesign], suffix: str) -> float:
    found = {
        s.id: s.value for d in designs.values() for s in d.result.steps if s.id.endswith(suffix)
    }
    assert len(found) == 1, (suffix, found)
    v = next(iter(found.values()))
    assert isinstance(v, int | float)
    return float(v)


def chain_rows(code: Code) -> list[Row]:
    project = cases.chain(code)
    designs = cases.designed(project)
    gk_end = hc.gk_of(cases.H_mm, cases.FINISHES)
    gk_mid = hc.gk_of(cases.H_mm, cases.CHAIN_MIDDLE_FINISHES)
    env = hc.chain_envelope((4.0, 4.0, 4.0), (gk_end, gk_mid, gk_end), (cases.QK,) * 3, code)
    label = "One-way chain"
    rows = [
        Row(
            label,
            code,
            "M support B (hogging)",
            "kN·m/m",
            -_strip_value(designs, "analysis.supportB.M_hog"),
            env["M_B"],
        ),
        Row(
            label,
            code,
            "M support C (hogging)",
            "kN·m/m",
            -_strip_value(designs, "analysis.supportC.M_hog"),
            env["M_C"],
        ),
        Row(
            label,
            code,
            "M span 1 (sagging)",
            "kN·m/m",
            _strip_value(designs, "analysis.span1.M_sag"),
            env["span1.M_sag"],
        ),
        Row(
            label,
            code,
            "M span 2 (sagging)",
            "kN·m/m",
            _strip_value(designs, "analysis.span2.M_sag"),
            env["span2.M_sag"],
        ),
        Row(
            label,
            code,
            "V span 1, left",
            "kN/m",
            _strip_value(designs, "analysis.span1.V_left"),
            env["span1.V_left"],
        ),
        Row(
            label,
            code,
            "V span 1, right",
            "kN/m",
            _strip_value(designs, "analysis.span1.V_right"),
            env["span1.V_right"],
        ),
        Row(
            label,
            code,
            "V span 2, left",
            "kN/m",
            _strip_value(designs, "analysis.span2.V_left"),
            env["span2.V_left"],
        ),
    ]
    for loc, key in (("span1", "span1.M_sag"), ("span2", "span2.M_sag"), ("supportB", "M_B")):
        owner = next(d for d in designs.values() if any(s.location == loc for s in d.sections))
        phi, _ = bars(_section_bars(owner, loc))
        d = hc.outer_d(cases.H_mm, phi)
        _, _, as_req = hc.flexure(code, env[key], d)
        rows.append(
            Row(
                label,
                code,
                f"As {loc}",
                "mm²/m",
                _strip_value(designs, f"flexure.{loc}.As"),
                as_req,
            )
        )
    return rows


def cantilever_rows(code: Code) -> list[Row]:
    project = cases.cantilever(code)
    designs = cases.designed(project)
    c, b = designs[cases.cantilever_slab(project)], designs[cases.back_slab(project)]
    leff = hc.cantilever_leff(code, cases.PROJECTION_mm, cases.H_mm)
    gk = hc.gk_of(cases.H_mm, cases.FINISHES)
    m = hc.cantilever_root(code, leff / 1000, gk, cases.CANTILEVER_QK, cases.PARAPET_kN_per_m)
    r, extent = hc.back_span(m, hc.gk_of(cases.H_mm, cases.FINISHES), cases.BACK_SPAN_mm / 1000)
    pc, pb = f"slab.{c.slab_id}.", f"slab.{b.slab_id}."
    phi, _ = bars(_section_bars(c, "supportB"))
    d_root = hc.outer_d(cases.H_mm, phi)
    _, _, as_root = hc.flexure(code, m, d_root)
    hog = next(s.location for s in b.sections if s.location.endswith("_cantilever"))
    uplift = next(s.location for s in b.sections if s.kind == "uplift")
    phi_b, _ = bars(_section_bars(b, hog))
    _, _, as_back = hc.flexure(code, m, hc.outer_d(cases.H_mm, phi_b))
    label = "Cantilever 1.5 m"
    return [
        Row(label, code, "leff", "mm", value(c, pc + "geometry.span1.leff"), leff),
        Row(label, code, "M root", "kN·m/m", -value(c, pc + "analysis.supportB.M_hog"), m),
        Row(label, code, "As root", "mm²/m", value(c, pc + "flexure.supportB.As"), as_root),
        Row(
            label,
            code,
            "M root (back span check)",
            "kN·m/m",
            value(b, f"{pb}analysis.{uplift}.m_root"),
            m,
        ),
        Row(label, code, "R far support", "kN/m", value(b, f"{pb}analysis.{uplift}.r_far"), r),
        Row(
            label,
            code,
            "top steel length into back slab",
            "m",
            value(b, f"{pb}analysis.{uplift}.extent"),
            extent,
        ),
        Row(
            label,
            code,
            "As back slab over the beam",
            "mm²/m",
            value(b, f"{pb}flexure.{hog}.As"),
            as_back,
        ),
    ]


def all_rows(code: Code) -> list[Row]:
    return [
        *panel_rows(code, (3000, 2250), 4, "Corner panel (case 4)"),
        *panel_rows(code, (9000, 2250), 3, "Edge panel (case 3)"),
        *chain_rows(code),
        *cantilever_rows(code),
    ]


@pytest.mark.parametrize("code", ["BS8110", "EC2"])
def test_engine_matches_the_hand_calculation(code: Code) -> None:
    rows = all_rows(code)
    assert len(rows) > 40
    off = [r for r in rows if abs(r.difference) > TOLERANCE]
    assert not off, [(r.case, r.quantity, r.engine, r.hand) for r in off]


def table(code: Code) -> str:
    lines = ["| Case | Quantity | Unit | Engine | Hand | Difference |", "|---|---|---|---|---|---|"]
    for r in all_rows(code):
        flag = " ⚑" if abs(r.difference) > FLAG else ""
        lines.append(
            f"| {r.case} | {r.quantity} | {r.unit} | {r.engine:.4g} | {r.hand:.4g} | "
            f"{100 * r.difference:+.5f} %{flag} |"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    for c in ("BS8110", "EC2"):
        print(f"\n### {c}\n")
        print(table(c))
