"""BS 8110 anchorage and lap lengths and the minimum mandrel (spec 25 step 1a).

Source: docs/verification/bs8110-detailing.md (the founder's BS 8110-1:1997 copy). The lengths
come from equations 48 / 49, l = fs φ / (4 fbu), fbu = β √fcu, with fs = fy / γms of the
project's edition (the founder's note 1: Table 3.27 is built on the original edition's steel factor
and is used only as a check). Mandrel: the minimum former diameter of BS 8666 Table 2."""

from engine.calc_trace import CalcStep, trace
from engine.codes.base import BondInput, BondLengths, GammaMPurpose
from engine.codes.bs8110 import factors as f
from engine.codes.bs8110.code import BS8110
from engine.codes.bs8110.grades import MILD_STEEL_MAX_FY_MPa
from engine.detailing.bs8666 import TABLE_2_REF, bend_data

GROUP = "detailing"


def bond_lengths(bond: BondInput, code: BS8110) -> BondLengths:
    d = bond.bar_mm
    key = f"{bond.element_kind}.{bond.element_id}.detailing.{bond.location}.bond{d:g}"
    surface = bond.surface or (
        "plain" if bond.steel_strength_MPa <= MILD_STEEL_MAX_FY_MPa else "deformed"
    )
    beam_plain = bond.beam_without_links and bond.element_kind == "beam"
    beta_t, beta_c = f.BOND_BETA["plain" if beam_plain else surface]
    fcu = bond.concrete_strength_MPa
    fs = bond.steel_strength_MPa / code.gamma_m(GammaMPurpose.STEEL)
    fbu_t, fbu_c = beta_t * fcu**0.5, beta_c * fcu**0.5
    l_t, l_c = fs * d / (4 * fbu_t), fs * d / (4 * fbu_c)
    cases = _lap_cases(bond)
    factor = (1.0, f.LAP_FACTOR_ONE_CASE, f.LAP_FACTOR_BOTH_CASES)[cases]
    minimum = max(f.LAP_MIN_BAR_RATIO * d, f.LAP_MIN_MM)
    lap_t = max(factor * l_t, minimum)
    # Table 3.27 prints the compression lap as the tension anchorage length (just above 1.25 lc)
    lap_c = max(f.COMPRESSION_LAP_FACTOR * l_c, l_t, minimum)
    mandrel = bend_data(d).former_mm
    bond_clause = code.clause(f.BOND_CLAUSE)
    kind = f"{surface} bars" + (", beam without the minimum links: plain β" if beam_plain else "")
    steps: list[CalcStep] = [
        trace.step(
            id=f"{key}.fbu",
            group=GROUP,
            title=f"Ultimate anchorage bond stress, φ{d:g} ({kind})",
            clause=bond_clause,
            formula="fbu = β √fcu (tension; compression with its own β)",
            template="fbu = {b} × √{fcu}",
            values={"b": beta_t, "fcu": fcu},
            value=fbu_t,
            unit="MPa",
        ),
        _length(f"{key}.lb_t", f"Tension anchorage length, φ{d:g}", bond_clause, fs, d, fbu_t, l_t),
        _length(
            f"{key}.lb_c", f"Compression anchorage length, φ{d:g}", bond_clause, fs, d, fbu_c, l_c
        ),
        trace.step(
            id=f"{key}.lap_t",
            group=GROUP,
            title=f"Tension lap length, φ{d:g}"
            + ("" if cases == 0 else f" (× {factor:g}, cl. 3.12.8.13)"),
            clause=code.clause(f.LAP_CLAUSE),
            formula="lap = max(factor × anchorage, 15φ, 300 mm)",
            template="lap = max({k} × {l}, {m})",
            values={"k": factor, "l": l_t, "m": minimum},
            value=lap_t,
            unit="mm",
        ),
        trace.step(
            id=f"{key}.lap_c",
            group=GROUP,
            title=f"Compression lap length, φ{d:g}",
            clause=code.clause(f.LAP_CLAUSE),
            formula="lap = max(1.25 lc, lt (Table 3.27), 15φ, 300 mm)",
            template="lap = max(1.25 × {l}, {lt}, {m})",
            values={"l": l_c, "lt": l_t, "m": minimum},
            value=lap_c,
            unit="mm",
        ),
        trace.step(
            id=f"{key}.mandrel",
            group=GROUP,
            title=f"Minimum mandrel (former) diameter, φ{d:g}",
            clause=f"{code.clause(f.MANDREL_CLAUSE)}; {TABLE_2_REF}",
            formula="M from BS 8666 Table 2",
            template="",
            values={},
            value=mandrel,
            unit="mm",
        ),
    ]
    return BondLengths(l_t, l_c, lap_t, lap_c, mandrel, tuple(steps))


def _length(
    step_id: str, title: str, clause: str, fs: float, d_mm: float, fbu: float, value: float
) -> CalcStep:
    return trace.step(
        id=step_id,
        group=GROUP,
        title=title,
        clause=clause,
        formula="l = fs φ / (4 fbu), fs = fy / γms",
        template="l = {fs} × {d} / (4 × {fbu})",
        values={"fs": fs, "d": d_mm, "fbu": fbu},
        value=value,
        unit="mm",
    )


def _lap_cases(bond: BondInput) -> int:
    """How many cl. 3.12.8.13 conditions raise the tension lap: a) at the top as cast with
    cover < 2φ; b) at a corner with cover < 2φ, or a clear distance between adjacent laps
    < max(75 mm, 6φ). Without the actual cover the caller's flags are taken as they are."""
    if bond.cover_mm is None:
        return int(bond.poor_bond) + int(bond.close_laps)
    d = bond.bar_mm
    thin = bond.cover_mm < f.LAP_COVER_BAR_RATIO * d
    close = bond.lap_clear_mm is not None and bond.lap_clear_mm < max(
        f.LAP_CLEAR_MIN_MM, f.LAP_CLEAR_BAR_RATIO * d
    )
    return int(bond.poor_bond and thin) + int((bond.close_laps and thin) or close)
