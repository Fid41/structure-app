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
# Members with shear reinforcement: (400/d)^(1/4) not less than 1. Members without links
# (slabs) use 0.67 instead; not implemented here (open item, spec 19).
VC_DEPTH_FACTOR_MIN_WITH_LINKS = 1.0  # BS 8110-1:1997 Table 3.8 note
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
