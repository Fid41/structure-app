"""EC2 anchorage and lap lengths and the minimum mandrel (spec 25 step 1a).

EN 1992-1-1 cl. 8.3, 8.4 and 8.7 (UK NA): fbd = 2.25 η1 η2 fctd, fctd = αct 0.7 fctm / γc,
lb,rqd = (φ/4) σsd / fbd at σsd = fyd; lbd = lb,rqd (α1 … α5 = 1.0, conservative) ≥ lb,min;
l0 = α6 lb,rqd ≥ l0,min; mandrel φm,min from Table 8.1N. Every value VERIFY (`ec2/factors.py`)."""

from engine.calc_trace import CalcStep, trace
from engine.codes.base import BondInput, BondLengths, GammaMPurpose
from engine.codes.ec2 import factors as f
from engine.codes.ec2.code import EC2
from engine.codes.errors import DesignCodeError

GROUP = "detailing"


def bond_lengths(bond: BondInput, code: EC2) -> BondLengths:
    d = bond.bar_mm
    key = f"{bond.element_kind}.{bond.element_id}.detailing.{bond.location}.bond{d:g}"
    fck = bond.concrete_strength_MPa
    if fck > f.FCK_MAX_MPa:
        raise DesignCodeError(f"bond lengths need fck ≤ {f.FCK_MAX_MPa:g} N/mm², got {fck:g}")
    fctm: float = f.FCTM_COEFF * fck ** (2 / 3)
    fctd = f.ALPHA_CT * f.FCTK_005_RATIO * fctm / code.gamma_m(GammaMPurpose.CONCRETE_BOND)
    eta1 = f.ETA1_POOR_BOND if bond.poor_bond else 1.0
    eta2 = 1.0 if d <= f.ETA2_BAR_LIMIT_MM else (132.0 - d) / 100.0
    fbd = f.BOND_FBD_COEFF * eta1 * eta2 * fctd
    fyd = bond.steel_strength_MPa / code.gamma_m(GammaMPurpose.STEEL)
    lb = d / 4 * fyd / fbd
    floor_t = max(f.LB_MIN_TENSION_RATIO * lb, f.LB_MIN_BAR_RATIO * d, f.LB_MIN_MM)
    floor_c = max(f.LB_MIN_COMPRESSION_RATIO * lb, f.LB_MIN_BAR_RATIO * d, f.LB_MIN_MM)
    lbd_t, lbd_c = max(lb, floor_t), max(lb, floor_c)
    alpha6: float = (bond.lapped_percent / f.ALPHA6_REFERENCE_PERCENT) ** 0.5
    alpha6 = min(max(alpha6, f.ALPHA6_MIN), f.ALPHA6_MAX)
    lap_floor = max(f.LAP_MIN_RATIO * alpha6 * lb, f.LAP_MIN_BAR_RATIO * d, f.LAP_MIN_MM)
    lap = max(alpha6 * lb, lap_floor)
    ratio = f.MANDREL_SMALL_RATIO if d <= f.MANDREL_SMALL_BAR_MAX_MM else f.MANDREL_LARGE_RATIO
    mandrel = ratio * d
    bond_clause = code.clause_en1992(f.BOND_CLAUSE)
    lap_clause = code.clause_en1992(f.LAP_CLAUSE)
    condition = "poor bond, η1 0.7" if bond.poor_bond else "good bond"
    steps: list[CalcStep] = [
        trace.step(
            id=f"{key}.fbd",
            group=GROUP,
            title=f"Design ultimate bond stress, φ{d:g} ({condition})",
            clause=bond_clause,
            formula="fbd = 2.25 η1 η2 fctd, fctd = αct 0.7 fctm / γc",
            template="fbd = 2.25 × {e1} × {e2} × {fctd}",
            values={"e1": eta1, "e2": eta2, "fctd": fctd},
            value=fbd,
            unit="MPa",
        ),
        trace.step(
            id=f"{key}.lb_rqd",
            group=GROUP,
            title=f"Basic required anchorage length, φ{d:g}",
            clause=bond_clause,
            formula="lb,rqd = (φ / 4) (σsd / fbd), σsd = fyd",
            template="lb,rqd = ({d} / 4) × {fyd} / {fbd}",
            values={"d": d, "fyd": fyd, "fbd": fbd},
            value=lb,
            unit="mm",
        ),
        _floor(f"{key}.lb_t", f"Tension anchorage length, φ{d:g}", bond_clause, lb, floor_t, 0.3),
        _floor(
            f"{key}.lb_c", f"Compression anchorage length, φ{d:g}", bond_clause, lb, floor_c, 0.6
        ),
        trace.step(
            id=f"{key}.lap_t",
            group=GROUP,
            title=f"Lap length, φ{d:g} ({bond.lapped_percent:g} % lapped: α6 {alpha6:.3g})",
            clause=lap_clause,
            formula="l0 = α6 lb,rqd ≥ max(0.3 α6 lb,rqd, 15φ, 200 mm)",
            template="l0 = max({a6} × {lb}, {m})",
            values={"a6": alpha6, "lb": lb, "m": lap_floor},
            value=lap,
            unit="mm",
        ),
        trace.step(
            id=f"{key}.mandrel",
            group=GROUP,
            title=f"Minimum mandrel diameter, φ{d:g}",
            clause=code.clause_en1992(f.MANDREL_CLAUSE),
            formula="φm,min = 4φ (φ ≤ 16 mm), 7φ (φ > 16 mm)",
            template="φm,min = {k} × {d}",
            values={"k": ratio, "d": d},
            value=mandrel,
            unit="mm",
        ),
    ]
    return BondLengths(lbd_t, lbd_c, lap, lap, mandrel, tuple(steps))


def _floor(
    step_id: str, title: str, clause: str, lb: float, floor: float, ratio: float
) -> CalcStep:
    return trace.step(
        id=step_id,
        group=GROUP,
        title=title,
        clause=clause,
        formula=f"lbd = lb,rqd ≥ lb,min = max({ratio:g} lb,rqd, 10φ, 100 mm) (α1 … α5 = 1.0)",
        template="lbd = max({lb}, {m})",
        values={"lb": lb, "m": floor},
        value=max(lb, floor),
        unit="mm",
    )
