"""BS 8110 partial safety factors for loads (γf) and materials (γm).

Every constant cites its clause. Items marked VERIFY must be confirmed by an engineer
against the code document before they are relied on (see progress-tracker.md).
"""

from types import MappingProxyType

from engine.codes.base import GammaMPurpose, LoadFactor
from engine.codes.bs8110.edition import BS8110Edition

# Part 1 clause text is prefixed with the edition label (see edition.py).
PART_2 = "BS 8110-2:1985"


def _gamma_f(adverse: float, beneficial: float) -> LoadFactor:
    """A BS 8110 load factor γf: one partial factor, no ψ."""
    return LoadFactor(adverse, beneficial, gamma=adverse, gamma_label="γf")


# --- ULS load factors γf: BS 8110-1:1997 Table 2.1 --------------------------------

ULS_TABLE = "Table 2.1"

# Dead + imposed: dead 1.4 adverse / 1.0 beneficial; imposed 1.6 adverse / 0 beneficial.
ULS_DI_DEAD = _gamma_f(1.4, 1.0)  # BS 8110-1:1997 Table 2.1
ULS_DI_IMPOSED = _gamma_f(1.6, 0.0)  # BS 8110-1:1997 Table 2.1

# Dead + wind: dead 1.4 adverse / 1.0 beneficial; wind 1.4.
ULS_DW_DEAD = _gamma_f(1.4, 1.0)  # BS 8110-1:1997 Table 2.1
# Table 2.1 gives one wind value (1.4); beneficial = adverse (founder, 2026-11-10).
ULS_DW_WIND = _gamma_f(1.4, 1.4)  # BS 8110-1:1997 Table 2.1

# Dead + wind + imposed: 1.2 on each load.
# Table 2.1 gives one value (1.2) per load; beneficial = adverse (founder, 2026-11-10).
ULS_DWI_DEAD = _gamma_f(1.2, 1.2)  # BS 8110-1:1997 Table 2.1
ULS_DWI_IMPOSED = _gamma_f(1.2, 1.2)  # BS 8110-1:1997 Table 2.1
ULS_DWI_WIND = _gamma_f(1.2, 1.2)  # BS 8110-1:1997 Table 2.1

# --- Pattern loading of continuous beams: BS 8110-1:1997 cl. 3.2.1.2.2 -------------

# VERIFY: wording of cl. 3.2.1.2.2. Two arrangements: (a) all spans at the maximum design
# load 1.4Gk + 1.6Qk; (b) alternate spans at 1.4Gk + 1.6Qk, all other spans at the
# minimum design load 1.0Gk (no Qk). No adjacent-spans arrangement. Factors are the
# Table 2.1 dead + imposed values above.
PATTERN_CLAUSE = "cl. 3.2.1.2.2"

# --- Analysis assumptions printed on beam calc sheets (spec 03 step 3) --------------

# VERIFY: clause for elastic analysis of continuous beams (cl. 3.2.1.2) and the basis of
# member stiffness (cl. 2.5.2).
ELASTIC_ANALYSIS_CLAUSE = "cl. 3.2.1.2 and cl. 2.5.2"
# VERIFY: clause for moment redistribution (cl. 3.2.2.1). v1 applies none.
REDISTRIBUTION_CLAUSE = "cl. 3.2.2.1"
# VERIFY: cl. 3.8.2.3 (column loads may be taken from beams treated as simply supported);
# founder rule: the larger of that and the continuous all-spans-loaded reaction.
COLUMN_LOADS_CLAUSE = "cl. 3.8.2.3"
# VERIFY (founder 2026-12-09): column moments from the simplified sub-frame, the longer span
# giving the main fixed-end moment, every beam at half stiffness, remote ends fixed, the
# arrangements of cl. 3.2.1.2.2, carry-over of half to the far column end.
COLUMN_MOMENTS_CLAUSE = "cl. 3.2.1.2.3 / 3.2.1.2.5 (simplified sub-frame)"
# End conditions 1-3 and the clear height lo (founder's copy, bs8110-tables.md).
COLUMN_END_RESTRAINT_CLAUSE = "cl. 3.8.1.6.1, 3.8.1.6.2"

# --- Imposed load reduction (spec 15 step 3, unit 4.3) ------------------------------
# VERIFY: BS 6399-1:1996 Table 2, reduction in total distributed imposed floor load with the
# number of floors carried (roof not counted). Rows (floors carried up to, reduction):
# 1: 0 %, 2: 10 %, 3: 20 %, 4: 30 %, 5 to 10: 40 %, over 10: 50 %.
IMPOSED_REDUCTION_CLAUSE = "BS 6399-1:1996 Table 2"
IMPOSED_REDUCTION_ROWS: tuple[tuple[int, float], ...] = (
    (1, 0.0),
    (2, 0.10),
    (3, 0.20),
    (4, 0.30),
    (10, 0.40),
)
IMPOSED_REDUCTION_OVER_10 = 0.50
# BS 8110 Table 2.1 combinations use partial factors only (no ψ factors), so the reduced
# imposed load applies in every combination (founder, spec 15 step 3).
IMPOSED_REDUCTION_NOTE = (
    "BS 8110 load combinations have no ψ factors: the reduced imposed load applies in every "
    "combination"
)

# --- Self-weight (unit 2.7) ----------------------------------------------------------

# VERIFY: source of the reinforced concrete unit weight for BS 8110 projects (BS 648).
# Founder default (2026-11-13).
CONCRETE_UNIT_WEIGHT_kN_per_m3 = 24.0

# --- Beam flexure: BS 8110-1:1997 cl. 3.4.4.4 and cl. 3.4.4.5 (spec 04 step 1) -----

# VERIFY: every value in this block against cl. 3.4.4.4 / 3.4.4.5 and Figures 2.1-2.2, 3.3.
FLEXURE_RECT_CLAUSE = "cl. 3.4.4.4"
FLEXURE_FLANGED_CLAUSE = "cl. 3.4.4.5"
MATERIAL_CLAUSE = "Table 2.2"

# K' with moment redistribution not exceeding 10 % (v1 applies none).
K_PRIME = 0.156  # BS 8110-1:1997 cl. 3.4.4.4
# Lever arm upper limit z <= 0.95d.
LEVER_ARM_MAX_RATIO = 0.95  # BS 8110-1:1997 cl. 3.4.4.4
# Simplified stress block: depth 0.9x at 0.45 fcu, so z = d - 0.45x.
STRESS_BLOCK_STRESS_RATIO = 0.45  # BS 8110-1:1997 cl. 3.4.4.4 / Figure 3.3 (0.67/γm, γm 1.5)
STRESS_BLOCK_DEPTH_RATIO = 0.9  # BS 8110-1:1997 cl. 3.4.4.4 / Figure 3.3
NEUTRAL_AXIS_LEVER_RATIO = 0.45  # BS 8110-1:1997 cl. 3.4.4.4: x = (d - z) / 0.45
# Ultimate concrete compressive strain, used for the compression-steel strain.
CONCRETE_ULTIMATE_STRAIN = 0.0035  # BS 8110-1:1997 Figure 2.1
# Elastic modulus of reinforcement.
ES_MPa = 200_000.0  # BS 8110-1:1997 Figure 2.2 (200 kN/mm²)
# Column sections (spec 20 step 1a): cl. 3.8.4.1 uses the cl. 3.4.4.1 assumptions with the
# simplified block of Figure 3.3. VERIFY: clause text.
COLUMN_SECTION_CLAUSE = "cl. 3.8.4.1 (cl. 3.4.4.1 assumptions, Figure 3.3)"
# Minimum eccentricity 0.05 × the dimension in the plane of bending, ≤ 20 mm; with biaxial
# bending one axis at a time (cl. 3.8.2.4, founder's copy: docs/verification/bs8110-tables.md).
COLUMN_EMIN_DEPTH_RATIO = 0.05
COLUMN_EMIN_MAX_mm = 20.0
COLUMN_EMIN_CLAUSE = "cl. 3.8.2.4"
# Braced column design (spec 20 step 1c): founder's copy, docs/verification/bs8110-tables.md.
COLUMN_BRACED_CLAUSE = "cl. 3.8.1.5"
# β for braced columns, keyed (top, bottom) end condition: le = β lo.
COLUMN_BRACED_BETA = MappingProxyType(
    {
        (1, 1): 0.75,
        (1, 2): 0.80,
        (1, 3): 0.90,
        (2, 1): 0.80,
        (2, 2): 0.85,
        (2, 3): 0.95,
        (3, 1): 0.90,
        (3, 2): 0.95,
        (3, 3): 1.00,
    }
)  # BS 8110-1:1997 Table 3.19
COLUMN_BETA_TABLE = "Table 3.19"
COLUMN_SHORT_LIMIT = 15.0  # BS 8110-1:1997 cl. 3.8.1.3: braced, short when le/h < 15
COLUMN_SLENDERNESS_CLAUSE = "cl. 3.8.1.3"
COLUMN_HEIGHT_LIMIT_RATIO = 60.0  # BS 8110-1:1997 cl. 3.8.1.7: lo ≤ 60 × minimum thickness
COLUMN_HEIGHT_CLAUSE = "cl. 3.8.1.7"
# Additional moment: au = βa K h, βa = (le/b')²/2000 (equation 34), Madd = N au (equation 35);
# K = (Nuz - N)/(Nuz - Nbal) ≤ 1, Nuz = 0.45 fcu Ac + Asc fy/γms, Nbal = 0.25 fcu b d.
COLUMN_BETA_A_DIVISOR = 2000.0  # BS 8110-1:1997 cl. 3.8.3.1 equation 34
COLUMN_NUZ_CONCRETE = 0.45  # BS 8110-1:1997 cl. 3.8.3.1
COLUMN_NBAL_FACTOR = 0.25  # BS 8110-1:1997 cl. 3.8.3.1
COLUMN_ADDITIONAL_CLAUSE = "cl. 3.8.3.1"
# Braced slender design moment: greatest of M2, Mi + Madd, M1 + Madd/2, emin N;
# Mi = 0.4 M1 + 0.6 M2 ≥ 0.4 M2.
COLUMN_MI_M1 = 0.4  # BS 8110-1:1997 cl. 3.8.3.2
COLUMN_MI_M2 = 0.6  # BS 8110-1:1997 cl. 3.8.3.2
COLUMN_MI_MIN = 0.4  # BS 8110-1:1997 cl. 3.8.3.2
COLUMN_MADD_HALF = 0.5  # BS 8110-1:1997 cl. 3.8.3.2: M1 + Madd/2
COLUMN_DESIGN_MOMENT_CLAUSE = "cl. 3.8.3.2"
# Uniaxial additional moment only while longer/shorter < 3 and the major-axis le/h ≤ 20.
COLUMN_UNIAXIAL_ASPECT_MAX = 3.0  # BS 8110-1:1997 cl. 3.8.3.3-3.8.3.5
COLUMN_UNIAXIAL_SLENDERNESS_MAX = 20.0  # BS 8110-1:1997 cl. 3.8.3.3-3.8.3.5
COLUMN_UNIAXIAL_CLAUSE = "cl. 3.8.3.3-3.8.3.5"
COLUMN_BIAXIAL_ADDITIONAL_CLAUSE = "cl. 3.8.3.6"
COLUMN_FRAMING_SLENDERNESS = 20.0  # BS 8110-1:1997 cl. 3.8.3.9
COLUMN_FRAMING_CLAUSE = "cl. 3.8.3.9"
# β for biaxial bending against N/(b h fcu), linear between the columns (founder).
COLUMN_BIAXIAL_BETA = (
    (0.0, 1.00),
    (0.1, 0.88),
    (0.2, 0.77),
    (0.3, 0.65),
    (0.4, 0.53),
    (0.5, 0.42),
    (0.6, 0.30),
)  # BS 8110-1:1997 Table 3.22 (0.30 at ≥ 0.6)
COLUMN_BIAXIAL_CLAUSE = "cl. 3.8.4.5"
COLUMN_BIAXIAL_TABLE = "Table 3.22"
COLUMN_SHEAR_ECCENTRICITY_RATIO = 0.6  # BS 8110-1:1997 cl. 3.8.4.6: no check if M/N ≤ 0.6h
COLUMN_SHEAR_CLAUSE = "cl. 3.8.4.6"
COLUMN_CRACK_AXIAL_RATIO = 0.2  # BS 8110-1:1997 cl. 3.8.6: no crack check if N > 0.2 fcu Ac
COLUMN_CRACK_CLAUSE = "cl. 3.8.6"
# Column detailing (spec 20 step 1c-2), founder's copy docs/verification/bs8110-tables.md.
COLUMN_MIN_BARS = 4  # BS 8110-1:1997 cl. 3.12.5.3: rectangular columns
COLUMN_MIN_BAR_MM = 12.0  # BS 8110-1:1997 cl. 3.12.5.3
COLUMN_BARS_CLAUSE = "cl. 3.12.5.3"
COLUMN_MIN_STEEL_PCT = 0.4  # BS 8110-1:1997 Table 3.25: 100 Asc/Ac
COLUMN_MIN_STEEL_TABLE = "Table 3.25"
COLUMN_MAX_STEEL_PCT = 6.0  # BS 8110-1:1997 cl. 3.12.6.2: vertically cast columns
COLUMN_MAX_STEEL_CLAUSE = "cl. 3.12.6.2"
COLUMN_LINK_BAR_RATIO = 0.25  # BS 8110-1:1997 cl. 3.12.7.1: links ≥ ¼ largest compression bar
COLUMN_LINK_MIN_MM = 6.0  # BS 8110-1:1997 cl. 3.12.7.1
COLUMN_LINK_SPACING_RATIO = 12.0  # BS 8110-1:1997 cl. 3.12.7.1: ≤ 12 × smallest bar
COLUMN_LINKS_CLAUSE = "cl. 3.12.7.1"
# Every corner bar and each alternate bar restrained; no bar more than 150 mm from a
# restrained bar (measured here centre to centre, VERIFY).
COLUMN_RESTRAINT_MAX_MM = 150.0  # BS 8110-1:1997 cl. 3.12.7.2
COLUMN_RESTRAINT_CLAUSE = "cl. 3.12.7.2"
# Lever arm: z = d[0.5 + √(0.25 - K/0.9)].
LEVER_ARM_K_DIVISOR = 0.9  # BS 8110-1:1997 cl. 3.4.4.4
# Flanged beams, neutral axis below the flange: equation 1 valid only while hf < 0.45d.
FLANGE_DEPTH_MAX_RATIO = 0.45  # BS 8110-1:1997 cl. 3.4.4.5
# Equation 1: As = [M + 0.1 fcu bw d (0.45d - hf)] / [(fy/γms)(d - 0.5hf)].
FLANGED_EQ1_WEB_COEFF = 0.1  # BS 8110-1:1997 cl. 3.4.4.5 equation 1
FLANGED_EQ1_DEPTH_RATIO = 0.45  # BS 8110-1:1997 cl. 3.4.4.5 equation 1
# Equation 2: βf = 0.45 (hf/d)(1 - bw/b)(1 - hf/2d) + 0.15 bw/b; M must not exceed βf fcu b d².
FLANGED_EQ2_FLANGE_COEFF = 0.45  # BS 8110-1:1997 cl. 3.4.4.5 equation 2
FLANGED_EQ2_WEB_COEFF = 0.15  # BS 8110-1:1997 cl. 3.4.4.5 equation 2

# --- Beam shear: BS 8110-1:1997 cl. 3.4.5, Tables 3.7 and 3.8 (spec 04 step 2) -----

# VERIFY: every value in this block against cl. 3.4.5.2, 3.4.5.5 and Tables 3.7, 3.8.
SHEAR_STRESS_CLAUSE = "cl. 3.4.5.2"
SHEAR_VC_TABLE = "Table 3.8"
SHEAR_LINKS_TABLE = "Table 3.7"
LINK_SPACING_CLAUSE = "cl. 3.4.5.5"

# Maximum shear stress: v must not exceed the lesser of 0.8√fcu and 5 N/mm².
V_MAX_SQRT_FCU_COEFF = 0.8  # BS 8110-1:1997 cl. 3.4.5.2
V_MAX_MPa = 5.0  # BS 8110-1:1997 cl. 3.4.5.2
# vc = 0.79 [100As/(bv d)]^(1/3) (400/d)^(1/4) / γm × (fcu/25)^(1/3).
VC_COEFF = 0.79  # BS 8110-1:1997 Table 3.8
VC_STEEL_RATIO_MAX = 3.0  # BS 8110-1:1997 Table 3.8 note: 100As/(bv d) ≤ 3
VC_DEPTH_REF_MM = 400.0  # BS 8110-1:1997 Table 3.8: (400/d)^(1/4)
# Members with shear reinforcement: (400/d)^(1/4) not less than 1; members without links
# (slabs, spec 19): not less than 0.67 (founder, VERIFY).
VC_DEPTH_FACTOR_MIN_WITH_LINKS = 1.0  # BS 8110-1:1997 Table 3.8 note
VC_DEPTH_FACTOR_MIN_NO_LINKS = 0.67  # BS 8110-1:1997 Table 3.8 note, VERIFY
VC_FCU_REF_MPa = 25.0  # BS 8110-1:1997 Table 3.8 note: (fcu/25)^(1/3)
VC_FCU_MAX_MPa = 40.0  # BS 8110-1:1997 Table 3.8 note: fcu not greater than 40
# Table 3.7 bands: v < 0.5vc; 0.5vc ≤ v < vc + 0.4; vc + 0.4 ≤ v < vmax.
NOMINAL_BAND_VC_RATIO = 0.5  # BS 8110-1:1997 Table 3.7
MIN_LINK_BAND_MPa = 0.4  # BS 8110-1:1997 Table 3.7: upper bound vc + 0.4
# Minimum links: Asv ≥ 0.4 bv sv / (fyv/γms).
MIN_LINK_STRESS_MPa = 0.4  # BS 8110-1:1997 Table 3.7
# Link spacing along the span ≤ 0.75d; lateral spacing of legs ≤ d.
LINK_SPACING_MAX_RATIO = 0.75  # BS 8110-1:1997 cl. 3.4.5.5
LINK_LATERAL_SPACING_MAX_RATIO = 1.0  # BS 8110-1:1997 cl. 3.4.5.5

# --- Beam deflection: BS 8110-1:1997 cl. 3.4.6, Tables 3.9-3.11 (spec 04 step 3a) ---

# VERIFY: every value and clause number in this block against cl. 3.4.6.3-3.4.6.6 and
# Tables 3.9, 3.10, 3.11.
DEFLECTION_CLAUSE = "cl. 3.4.6"
DEFLECTION_BASIC_TABLE = "Table 3.9"
DEFLECTION_LONG_SPAN_CLAUSE = "cl. 3.4.6.4"
DEFLECTION_TENSION_TABLE = "Table 3.10"
DEFLECTION_COMPRESSION_TABLE = "Table 3.11"

# Basic span/effective depth ratios, rectangular sections.
BASIC_RATIO_RECTANGULAR = MappingProxyType(
    {
        "simply_supported": 20.0,  # BS 8110-1:1997 Table 3.9
        "continuous": 26.0,  # BS 8110-1:1997 Table 3.9
        "cantilever": 7.0,  # BS 8110-1:1997 Table 3.9
    }
)
# Flanged beams with bw/b ≤ 0.3; linear interpolation up to the rectangular value at
# bw/b = 1 (Table 3.9 note). Also used for a flanged cantilever (flange in tension):
# the conservative choice (founder, 2026-11-12). VERIFY: interpolation rule and the
# cantilever case.
BASIC_RATIO_FLANGED = MappingProxyType(
    {
        "simply_supported": 16.0,  # BS 8110-1:1997 Table 3.9
        "continuous": 20.8,  # BS 8110-1:1997 Table 3.9
        "cantilever": 5.6,  # BS 8110-1:1997 Table 3.9
    }
)
FLANGED_WEB_RATIO_LIMIT = 0.3  # BS 8110-1:1997 Table 3.9: bw/b ≤ 0.3
# Spans over 10 m: basic ratio × 10/span (span in m), except cantilevers. A cantilever
# over 10 m needs deflection calculated (founder, 2026-11-12; VERIFY).
LONG_SPAN_LIMIT_M = 10.0  # BS 8110-1:1997 cl. 3.4.6.4
# Where the span/depth method does not apply, deflection is calculated
# (founder, 2026-11-12). VERIFY: section reference in BS 8110-2.
CALCULATED_DEFLECTION_REF = "BS 8110-2 Section 3"
# Table 3.10: MFt = 0.55 + (477 - fs) / [120 (0.9 + M/bd²)] ≤ 2.0.
MFT_CONSTANT = 0.55  # BS 8110-1:1997 Table 3.10
MFT_STRESS_MPa = 477.0  # BS 8110-1:1997 Table 3.10
MFT_DIVISOR = 120.0  # BS 8110-1:1997 Table 3.10
MFT_MOMENT_OFFSET_MPa = 0.9  # BS 8110-1:1997 Table 3.10
MFT_MAX = 2.0  # BS 8110-1:1997 Table 3.10
# Service stress fs = c fy As,req / (As,prov βb): c = 2/3 in the original 1997 printing,
# 5/8 as amended (Amd 3, γms 1.15). Founder decision 2026-11-12; VERIFY against Amd 3.
SERVICE_STRESS_COEFF = MappingProxyType(
    {
        BS8110Edition.AMD3_2007: 5 / 8,  # BS 8110-1:1997 + Amd 3 (2007) Table 3.10
        BS8110Edition.ORIGINAL_1997: 2 / 3,  # BS 8110-1:1997 (original) Table 3.10
    }
)
SERVICE_STRESS_COEFF_LABEL = MappingProxyType(
    {BS8110Edition.AMD3_2007: "5/8", BS8110Edition.ORIGINAL_1997: "2/3"}
)
# βb = 1: v1 applies no moment redistribution (cl. 3.2.2.1).
BETA_B_NO_REDISTRIBUTION = 1.0  # BS 8110-1:1997 Table 3.10 note
# Table 3.11: MFc = 1 + ρ'/(3 + ρ') ≤ 1.5, ρ' = 100As',prov/(b d).
MFC_DIVISOR_OFFSET = 3.0  # BS 8110-1:1997 Table 3.11
MFC_MAX = 1.5  # BS 8110-1:1997 Table 3.11

# --- Beam detailing: BS 8110-1:1997 Tables 3.3, 3.25, 3.28, cl. 3.12 (unit 2.5b) ------

# VERIFY: every value and clause number in this block.
MIN_STEEL_TABLE = "Table 3.25"
MAX_STEEL_CLAUSE = "cl. 3.12.6.1"
MIN_SPACING_CLAUSE = "cl. 3.12.11.1"
MAX_SPACING_TABLE = "Table 3.28"
COVER_TABLE = "Table 3.3"
COVER_BAR_SIZE_CLAUSE = "cl. 3.3.1.2"  # VERIFY: clause for nominal cover ≥ bar size
# Amd 3 (2007) refers durability (cover and grade) to BS 8500 instead of Table 3.3
# (founder, 2026-11-12). VERIFY: Amd 3 wording and clause.
COVER_BS8500_CLAUSE = "cl. 3.3 (durability per BS 8500)"

# Table 3.25 columns by fy. fy 250 and fy 460 are tabulated; fy 410 (common Nigerian high-yield
# bar) is a named grade (founder, 2026-12-17); fy 500 (Amd 3) is rejected until the founder
# confirms its values (VERIFY).
STEEL_CLASS_BY_FY = MappingProxyType({250.0: "mild", 410.0: "high_yield_410", 460.0: "high_yield"})
# fy 410: Table 3.25 has no column; the minimum tension steel scales with As,min fy constant,
# as the code's own columns do (0.24 × 250 ≈ 0.13 × 460 ≈ 60): % = fy-250 value × 250 / fy.
# VERIFY (founder rule, 2026-12-17). Compression minima are the same in both columns.
FY_410_MPa = 410.0
FY_250_MPa = 250.0


def _scaled_from_250(pct_250: float) -> float:
    return pct_250 * FY_250_MPa / FY_410_MPa


# Minimum tension steel, 100As/Ac.
MIN_TENSION_PCT_RECTANGULAR = MappingProxyType(
    {
        "mild": 0.24,
        "high_yield_410": _scaled_from_250(0.24),
        "high_yield": 0.13,
    }  # BS 8110-1:1997 Table 3.25, Ac = b h
)
FLANGED_WEB_RATIO_MIN_STEEL = 0.4  # BS 8110-1:1997 Table 3.25: bw/b < 0.4
MIN_TENSION_PCT_WEB_NARROW = MappingProxyType(
    {
        "mild": 0.32,
        "high_yield_410": _scaled_from_250(0.32),
        "high_yield": 0.18,
    }  # BS 8110-1:1997 Table 3.25, web in tension, bw/b < 0.4
)
MIN_TENSION_PCT_WEB_WIDE = MappingProxyType(
    {
        "mild": 0.24,
        "high_yield_410": _scaled_from_250(0.24),
        "high_yield": 0.13,
    }  # BS 8110-1:1997 Table 3.25, web in tension, bw/b ≥ 0.4
)
MIN_TENSION_PCT_FLANGE_T = MappingProxyType(
    {
        "mild": 0.48,
        "high_yield_410": _scaled_from_250(0.48),
        "high_yield": 0.26,
    }  # BS 8110-1:1997 Table 3.25, T-beam flange in tension
)
MIN_TENSION_PCT_FLANGE_L = MappingProxyType(
    {
        "mild": 0.36,
        "high_yield_410": _scaled_from_250(0.36),
        "high_yield": 0.20,
    }  # BS 8110-1:1997 Table 3.25, L-beam flange in tension
)
# fy 410 maximum clear spacing from the expression the table is built on, 70 000 βb / fy ≤ 300
# mm (Table 3.28; founder, 2026-12-17, VERIFY), unrounded.
TABLE_3_28_NUMERATOR = 70000.0  # BS 8110-1:1997 Table 3.28 (70 000 βb / fy)
TABLE_3_28_CAP_MM = 300.0  # BS 8110-1:1997 Table 3.28

# Minimum compression steel where compression steel is required (both fy columns).
MIN_COMPRESSION_PCT_RECTANGULAR = 0.2  # BS 8110-1:1997 Table 3.25, Ac = b h
MIN_COMPRESSION_PCT_FLANGE = 0.4  # BS 8110-1:1997 Table 3.25, flange in compression, bf hf
MIN_COMPRESSION_PCT_WEB = 0.2  # BS 8110-1:1997 Table 3.25, web in compression, bw h
# Neither As nor As' more than 4 % of the gross section.
MAX_STEEL_PCT = 4.0  # BS 8110-1:1997 cl. 3.12.6.1
# Minimum clear distance between bars: hagg + 5 mm, and not less than the bar size.
MIN_CLEAR_AGGREGATE_EXTRA_MM = 5.0  # BS 8110-1:1997 cl. 3.12.11.1
# VERIFY: two or more rows of bars: bars vertically in line, vertical clear gap between
# rows ≥ 2 hagg / 3 (founder, 2026-12-03).
LAYER_GAP_AGGREGATE_FACTOR = 2.0 / 3.0  # BS 8110-1:1997 cl. 3.12.11.1
# Maximum clear distance between tension bars, 0 % redistribution (beams: elastic moments,
# no redistribution). fy 500 not tabulated here. Values: docs/verification/bs8110-tables.md.
MAX_CLEAR_MM_BY_STEEL_CLASS = MappingProxyType(
    {
        "mild": 280.0,
        "high_yield_410": min(TABLE_3_28_NUMERATOR / FY_410_MPa, TABLE_3_28_CAP_MM),
        "high_yield": 155.0,
    }  # BS 8110-1:1997 Table 3.28, 0 % redistribution
)
# Nominal cover (mm) to all reinforcement for 20 mm aggregate, by exposure and grade.
# Applied for the "1997 original" edition only. VERIFY: no C25 column.
# A grade missing for an exposure is not permitted ("—" in the table). Grades between
# columns use the next lower column.
COVER_GRADES_MPa = (30.0, 35.0, 40.0, 45.0, 50.0)  # BS 8110-1:1997 Table 3.3 columns
NOMINAL_COVER_MM = MappingProxyType(
    {
        "mild": {30.0: 25.0, 35.0: 20.0, 40.0: 20.0, 45.0: 20.0, 50.0: 20.0},  # Table 3.3
        "moderate": {35.0: 35.0, 40.0: 30.0, 45.0: 25.0, 50.0: 20.0},  # Table 3.3
        "severe": {40.0: 40.0, 45.0: 30.0, 50.0: 25.0},  # Table 3.3
        "very_severe": {40.0: 50.0, 45.0: 40.0, 50.0: 30.0},  # Table 3.3 (air-entrained note)
        "most_severe": {50.0: 50.0},  # Table 3.3
    }
)

# --- SLS load factors: BS 8110-2:1985 cl. 3.3.3 -----------------------------------

# VERIFY: clause reference and all SLS values below against BS 8110-2 cl. 3.3.3.
SLS_CLAUSE = f"{PART_2} cl. 3.3.3"

SLS_DI_DEAD = _gamma_f(1.0, 1.0)  # BS 8110-2:1985 cl. 3.3.3
SLS_DI_IMPOSED = _gamma_f(1.0, 0.0)  # BS 8110-2:1985 cl. 3.3.3

SLS_DW_DEAD = _gamma_f(1.0, 1.0)  # BS 8110-2:1985 cl. 3.3.3
SLS_DW_WIND = _gamma_f(1.0, 1.0)  # BS 8110-2:1985 cl. 3.3.3

SLS_DWI_DEAD = _gamma_f(1.0, 1.0)  # BS 8110-2:1985 cl. 3.3.3
SLS_DWI_IMPOSED = _gamma_f(0.8, 0.8)  # BS 8110-2:1985 cl. 3.3.3
SLS_DWI_WIND = _gamma_f(0.8, 0.8)  # BS 8110-2:1985 cl. 3.3.3

# --- Material factors γm, persistent: BS 8110-1:1997 Table 2.2 ---------------------

GAMMA_M_TABLE = "Table 2.2"

GAMMA_M_PERSISTENT_CONCRETE = MappingProxyType(
    {
        GammaMPurpose.CONCRETE_FLEXURE_AXIAL: 1.5,  # BS 8110-1:1997 Table 2.2
        GammaMPurpose.CONCRETE_SHEAR: 1.25,  # BS 8110-1:1997 Table 2.2 (without shear reinf.)
        GammaMPurpose.CONCRETE_BOND: 1.4,  # BS 8110-1:1997 Table 2.2
    }
)

# Reinforcement γm depends on the edition (project setting, founder 2026-11-10).
# BS 8110-1:1997 cl. 3.12.8.13: lap × 1.4 where the cover is < 2φ (top as cast, or at a
# corner) or the clear distance between adjacent laps is < max(75 mm, 6φ).
LAP_COVER_BAR_RATIO = 2.0
LAP_CLEAR_MIN_MM = 75.0
LAP_CLEAR_BAR_RATIO = 6.0
GAMMA_M_PERSISTENT_STEEL = MappingProxyType(
    {
        BS8110Edition.AMD3_2007: 1.15,  # BS 8110-1:1997 + Amd 3 (2007) Table 2.2
        BS8110Edition.ORIGINAL_1997: 1.05,  # BS 8110-1:1997 (original) Table 2.2
    }
)

# --- Material factors γm, accidental: BS 8110-1:1997 cl. 2.4.4.2 -------------------

# VERIFY: clause reference, and whether 1.3 applies to shear and bond as well as
# flexure (it exceeds the persistent shear value of 1.25).
GAMMA_M_ACCIDENTAL_REF = "cl. 2.4.4.2"

GAMMA_M_ACCIDENTAL = MappingProxyType(
    {
        GammaMPurpose.CONCRETE_FLEXURE_AXIAL: 1.3,  # BS 8110-1:1997 cl. 2.4.4.2
        GammaMPurpose.CONCRETE_SHEAR: 1.3,  # BS 8110-1:1997 cl. 2.4.4.2
        GammaMPurpose.CONCRETE_BOND: 1.3,  # BS 8110-1:1997 cl. 2.4.4.2
        GammaMPurpose.STEEL: 1.0,  # BS 8110-1:1997 cl. 2.4.4.2
    }
)

# --- One-way slabs: BS 8110-1:1997 cl. 3.5 (spec 19 step 1, founder) ------------------

# Values and clauses checked against docs/verification/bs8110-tables.md (founder's copy).
SLAB_COEFF_TABLE = "Table 3.12"
SLAB_COEFF_CONDITIONS_CLAUSE = "cl. 3.5.2.3 and 3.5.2.4"
SLAB_SHEAR_CLAUSE = "cl. 3.5.5.2"
SLAB_SPACING_CLAUSE = "cl. 3.12.11.2.7"
SLAB_NOMINAL_TOP_CLAUSE = "cl. 3.12.10.3.2"
# A cantilever forming the end of a continuous member is measured to the centre of the
# support (founder's copy, spec 19 step 3a-2): leff = clear projection + b/2.
SLAB_CANTILEVER_SPAN_CLAUSE = "cl. 3.4.1.4"
# Table 3.12 applies where: approximately equal spans (within 15 % of the longest,
# founder; cl. 3.5.2.4), bay area over 30 m², Qk ≤ 1.25 Gk, Qk ≤ 5 kN/m² excluding
# partitions (cl. 3.5.2.3). At least 3 spans is PRACTICE (founder), not a code rule: two
# equal spans give 0.125 F l × 0.8 = 0.100 F l at the support, more than 0.086 F l.
SLAB_COEFF_MIN_SPANS = 3  # practice (founder)
SLAB_COEFF_SPAN_DIFFERENCE = 0.15  # BS 8110-1:1997 cl. 3.5.2.4 (founder: within 15 %)
SLAB_COEFF_MIN_BAY_AREA_m2 = 30.0  # BS 8110-1:1997 cl. 3.5.2.4
SLAB_COEFF_QK_GK_MAX = 1.25  # BS 8110-1:1997 cl. 3.5.2.4
SLAB_COEFF_QK_MAX_kN_per_m2 = 5.0  # BS 8110-1:1997 cl. 3.5.2.4
# Table 3.12 includes 20 % redistribution (βb 0.8): K' = 0.402(βb - 0.4) - 0.18(βb - 0.4)²
SLAB_COEFF_K_MAX = 0.132  # BS 8110-1:1997 cl. 3.4.4.4, βb 0.8 (founder)
# Table 3.12 coefficients, simple end supports (founder): × F l for moments, × F for shear.
SLAB_M_END_SPAN = 0.086  # BS 8110-1:1997 Table 3.12, near middle of end span
SLAB_M_FIRST_INTERIOR_SUPPORT = 0.086  # Table 3.12, at first interior support (hogging)
SLAB_M_INTERIOR_SPAN = 0.063  # Table 3.12, middle of interior spans
SLAB_M_INTERIOR_SUPPORT = 0.063  # Table 3.12, interior supports (hogging)
SLAB_V_OUTER_SUPPORT = 0.4  # Table 3.12, outer support (simple end)
SLAB_V_FIRST_INTERIOR = 0.6  # Table 3.12, first interior support
SLAB_V_INTERIOR = 0.5  # Table 3.12, interior supports
# Maximum clear spacing of slab bars: 3d and 750 mm in every case; no further check where
# h ≤ 250 mm (fy 250) / 200 mm (fy 460) or 100As/bd < 0.3 %; otherwise Table 3.28, divided
# by 100As/bd where it is below 1 % (cl. 3.12.11.2.7).
SLAB_MAX_CLEAR_D_RATIO = 3.0  # BS 8110-1:1997 cl. 3.12.11.2.7
SLAB_MAX_CLEAR_MM = 750.0  # BS 8110-1:1997 cl. 3.12.11.2.7
SLAB_SPACING_FREE_H_MM = MappingProxyType(
    {
        "mild": 250.0,
        "high_yield_410": 200.0,  # fy 410: the stricter fy 460 limit (founder 2026-12-17, VERIFY)
        "high_yield": 200.0,
    }  # BS 8110-1:1997 cl. 3.12.11.2.7
)
SLAB_SPACING_FREE_PCT = 0.3  # BS 8110-1:1997 cl. 3.12.11.2.7
SLAB_SPACING_FULL_TABLE_PCT = 1.0  # BS 8110-1:1997 cl. 3.12.11.2.7
# Table 3.28 at the redistribution the strip's moments include (founder): Table 3.12
# coefficients include 20 % redistribution at the supports: the -20 % column for support
# (hogging) bars, 0 % for span bars; solver strips and two-way panels (no redistribution,
# cl. 3.5.3.5) use the 0 % column (`MAX_CLEAR_MM_BY_STEEL_CLASS`).
SLAB_COEFF_REDISTRIBUTION_PERCENT = -20.0  # BS 8110-1:1997 Table 3.12 (20 % redistribution)
MAX_CLEAR_MM_MINUS_20_PERCENT = MappingProxyType(
    {
        "mild": 225.0,
        "high_yield_410": min(TABLE_3_28_NUMERATOR * 0.8 / FY_410_MPa, TABLE_3_28_CAP_MM),
        "high_yield": 125.0,
    }  # BS 8110-1:1997 Table 3.28, -20 % (βb 0.8)
)
# Simply supported edge built into a beam: top steel half the mid-span bottom steel (not
# below the minimum), extending 0.15 l or 45 bar diameters into the span, the greater.
SLAB_NOMINAL_TOP_RATIO = 0.5  # BS 8110-1:1997 cl. 3.12.10.3.2
SLAB_NOMINAL_TOP_SPAN_RATIO = 0.15  # BS 8110-1:1997 cl. 3.12.10.3.2
SLAB_NOMINAL_TOP_BAR_DIAMETERS = 45.0  # BS 8110-1:1997 cl. 3.12.10.3.2

# --- Two-way slabs (spec 19 step 2b) ---------------------------------------------------
# Coefficients: Tables 3.13 / 3.14 / 3.15 (data in `codes/shared/two_way_coefficients.py`,
# from docs/verification/bs8110-tables.md). Restrained panels (Table 3.14) where every
# cl. 3.5.3.5 condition holds; otherwise span moments from Table 3.13 (founder, no
# refusal). Table 3.14 moments are not redistributed (cl. 3.5.3.5): 0 % Table 3.28 column.
SLAB_TWO_WAY_SIMPLE_TABLE = "Table 3.13"
SLAB_TWO_WAY_MOMENT_TABLE = "Table 3.14"
SLAB_TWO_WAY_SHEAR_TABLE = "Table 3.15"
SLAB_TWO_WAY_CONDITIONS_CLAUSE = "cl. 3.5.3.5"
SLAB_TORSION_CLAUSE = "cl. 3.5.3.5"
# Bar spacing of two-way panels: the Table 3.28 -20 % column, as one-way coefficient
# strips (founder, VERIFY).
# Adjacent panels: spans perpendicular to the common edge within 15 % (founder) and
# characteristic loads (gk + qk) within 15 % ("approximately equal", founder practice).
SLAB_TWO_WAY_SPAN_DIFFERENCE = 0.15  # cl. 3.5.3.5 "approximately the same" (founder: 15 %)
SLAB_TWO_WAY_LOAD_DIFFERENCE = 0.15  # cl. 3.5.3.5 "approximately the same", practice
# Corner torsion steel in each of four layers (top and bottom, both ways) over lx/5:
# 3/4 of the maximum mid-span steel where both edges are discontinuous, 1/2 where one is.
SLAB_TORSION_BOTH_DISCONTINUOUS = 0.75  # BS 8110-1:1997 cl. 3.5.3.5
SLAB_TORSION_ONE_DISCONTINUOUS = 0.5  # BS 8110-1:1997 cl. 3.5.3.5
SLAB_TORSION_EXTENT_RATIO = 0.2  # BS 8110-1:1997 cl. 3.5.3.5 (lx / 5)


# --- Pad footings (spec 22 step 1b): docs/verification/bs8110-tables.md, pad clauses -------

PAD_SYMBOLS_CLAUSE = "cl. 3.11.1"  # bases: lx the LONGER side (opposite to slabs)
PAD_BENDING_CLAUSE = "cl. 3.11.2.2, 3.11.3.1"  # moment at the column face, full width
PAD_DISTRIBUTION_CLAUSE = "cl. 3.11.3.2"
PAD_SHEAR_CLAUSE = "cl. 3.11.3.4 a), 3.5.5.2"  # section at d (cl. 3.4.5.10), VERIFY
PAD_PUNCHING_FACE_CLAUSE = "cl. 3.7.7.2, equation 27"
PAD_PUNCHING_CLAUSE = "cl. 3.7.7.3, 3.7.7.6"
# cl. 3.11.3.4 b) refers to cl. 3.7.6: punching shear raised for moment transfer,
# Veff = V (1 + 1.5 M / (V x)), equation 25, x the side of the perimeter parallel to the axis of
# bending; each axis on its own, the worse governs (founder 2026-12-16; not the 1.15V shortcut,
# which is for internal flat-slab columns). docs/verification/bs8110-tables.md.
PUNCHING_MOMENT_CLAUSE = "cl. 3.11.3.4 b), 3.7.6.2, equation 25"
PUNCHING_MOMENT_FACTOR = 1.5
# cl. 3.7.6.4: the stress at the column face is checked with eq. 25 or 26 on the column
# perimeter, x the column side parallel to the bending axis (founder 2026-12-16).
PUNCHING_FACE_MOMENT_CLAUSE = "cl. 3.7.6.4"
# cl. 3.7.6.3, eq. 26, at the open (flush) end of a combined footing: about an axis parallel to
# the free edge Veff = 1.25 V; perpendicular Veff = V (1.25 + 1.5 M / (V x)); 1.25 V also with
# no base moment (inherent moment transfer at an edge). Decided by the founder, 2026-12-16: the
# flat-slab edge-column clause applies to footings through cl. 3.11.3.4 b).
PUNCHING_EDGE_CLAUSE = "cl. 3.11.3.4 b), 3.7.6.3, equation 26"
EDGE_SHEAR_FACTOR = 1.25
PAD_DESIGN_CLAUSE = "cl. 3.11.3"

# --- Bond, anchorage and laps (spec 25 step 1a): docs/verification/bs8110-detailing.md -------

# Table 3.26 bond coefficient β (γm 1.4 included), (tension, compression). The deformed values
# are type 2; the engine takes high-yield bars (fy 410, 460) as deformed type 2 and fy 250 as
# plain (founder to confirm for Nigerian 410 bars: VERIFY).
BOND_BETA = MappingProxyType(
    {"plain": (0.28, 0.35), "deformed": (0.50, 0.63)}  # BS 8110-1:1997 Table 3.26
)
BOND_CLAUSE = "cl. 3.12.8.3, 3.12.8.4, equations 48 and 49, Table 3.26"
# Laps: ≥ 15φ and ≥ 300 mm (cl. 3.12.8.11); tension lap ≥ the tension anchorage length, × 1.4 at
# the top as cast with cover < 2φ or at a corner / close laps, × 2.0 for both (cl. 3.12.8.13);
# compression lap ≥ 1.25 × the compression anchorage length (cl. 3.12.8.15) and not less than
# the tension anchorage length, as Table 3.27 prints it (VERIFY: about 1 % above 1.25 lc).
LAP_MIN_BAR_RATIO = 15.0  # BS 8110-1:1997 cl. 3.12.8.11
LAP_MIN_MM = 300.0  # BS 8110-1:1997 cl. 3.12.8.11
LAP_FACTOR_ONE_CASE = 1.4  # BS 8110-1:1997 cl. 3.12.8.13 a) or b)
LAP_FACTOR_BOTH_CASES = 2.0  # BS 8110-1:1997 cl. 3.12.8.13 c)
COMPRESSION_LAP_FACTOR = 1.25  # BS 8110-1:1997 cl. 3.12.8.15
LAP_CLAUSE = "cl. 3.12.8.11, 3.12.8.13, 3.12.8.15"
# Bend radius ≥ twice the manufacturer's test-bend radius (cl. 3.12.8.24); bends conform to
# BS 8666 (cl. 3.12.8.22): the minimum former diameter of BS 8666 Table 2 (VERIFY).
MANDREL_CLAUSE = "cl. 3.12.8.22, 3.12.8.24"

# --- Simplified curtailment (spec 25 step 1c): cl. 3.12.10.2 / 3.12.10.3, Figures 3.24 and
# 3.25 as read in docs/verification/bs8110-detailing.md (VERIFY against the printed figures).
# Values per member kind: top 100 %, top part extent, top part fraction, top through fraction,
# bottom cut (interior, end), bottom continuing fraction, simple-support cut and fraction,
# cantilever 100 % extent and tip fraction. Slabs: "50 % to 0.3l", no through top steel, end
# supports simple (Figure 3.25 b, 0.1l and 40 %).
CURTAILMENT = MappingProxyType(
    {
        "beam": (0.15, 0.25, 0.6, 0.2, 0.15, 0.1, 0.3, 0.08, 0.5, 0.5, 0.5),  # Figure 3.24
        "slab": (0.15, 0.3, 0.5, 0.0, 0.2, 0.1, 0.4, 0.1, 0.4, 0.5, 0.5),  # Figure 3.25
    }
)
CURTAILMENT_CLAUSE = MappingProxyType(
    {"beam": "cl. 3.12.10.2, Figure 3.24", "slab": "cl. 3.12.10.3, Figure 3.25"}
)
# BS 8110-1:1997 cl. 3.12.11.2.6 and 3.12.5.4 (docs/verification/bs8110-tables.md, founder):
# beams deeper than 750 mm get side bars at sb ≤ 250 mm over 2h/3 from the tension face,
# φ ≥ √(sb b / fy) with b ≤ 500 mm.
SIDE_BARS_CLAUSE = "cl. 3.12.11.2.6"
SIDE_BARS_MIN_DEPTH_mm = 750.0
SIDE_BARS_MAX_SPACING_mm = 250.0
SIDE_BARS_MAX_BREADTH_mm = 500.0
SIDE_BARS_ZONE_RATIO = 2 / 3
CURTAILMENT_MIN_BAR_RATIO = 45.0  # BS 8110-1:1997 Figures 3.24, 3.25 ("not less than 45φ")
END_ANCHORAGE_BAR_RATIO = 12.0  # BS 8110-1:1997 cl. 3.12.9.4 a)
# "Approximately equal spans": within 15 % of the longest, as for Table 3.12 (founder practice).
CURTAILMENT_EQUAL_SPAN_TOLERANCE = 0.15
