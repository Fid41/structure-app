"""EC2 / EN 1990 partial factors, ψ factors and αcc, per National Annex.

Every constant cites its clause. Every value a National Annex may set is marked VERIFY
until the founder confirms it against the documents (see progress-tracker.md).
"""

from dataclasses import dataclass
from types import MappingProxyType

from engine.codes.ec2.settings import EC2NationalAnnex


@dataclass(frozen=True)
class Psi:
    """Combination (ψ0), frequent (ψ1) and quasi-permanent (ψ2) factors for one action."""

    psi0: float
    psi1: float
    psi2: float


@dataclass(frozen=True)
class NationalAnnexValues:
    gamma_g_sup: float  # EN 1990 Table A1.2(B): permanent action, unfavourable
    gamma_g_inf: float  # EN 1990 Table A1.2(B): permanent action, favourable
    gamma_q: float  # EN 1990 Table A1.2(B): variable action, unfavourable
    xi: float  # EN 1990 Table A1.2(B): reduction factor on γG,sup in Expr. (6.10b)
    psi_imposed: Psi  # EN 1990 Table A1.1
    psi_wind: Psi  # EN 1990 Table A1.1
    gamma_c: float  # EN 1992-1-1 Table 2.1N: persistent & transient
    gamma_s: float  # EN 1992-1-1 Table 2.1N: persistent & transient
    gamma_c_accidental: float  # EN 1992-1-1 Table 2.1N: accidental
    gamma_s_accidental: float  # EN 1992-1-1 Table 2.1N: accidental
    alpha_cc: float  # EN 1992-1-1 cl. 3.1.6(1)P: compression in flexure and axial load


# Clause references used in clause text (prefixed with the NA label, see settings.py).
TABLE_A1_1 = "Table A1.1"
TABLE_A1_2B = "Table A1.2(B)"
TABLE_2_1N = "Table 2.1N"
CL_3_1_6 = "cl. 3.1.6(1)P"

# Pattern loading of continuous beams: EN 1992-1-1 cl. 5.1.3(1)P and its NA.
# VERIFY: arrangements per NA. Recommended (CEN): (a) alternate spans with γG·Gk + γQ·Qk,
# other spans γG·Gk; (b) any two adjacent spans with γG·Gk + γQ·Qk, other spans γG·Gk.
# UK NA: (a) alternate spans as above; (b) all spans with γG·Gk + γQ·Qk.
# VERIFY: γG,sup on every span, loaded or not (EN 1990 Table A1.2(B) Note 3, permanent
# actions from one source), and that both Expr. (6.10a) and (6.10b) are enveloped.
CL_5_1_3 = "cl. 5.1.3(1)P"

# Analysis assumptions printed on beam calc sheets (spec 03 step 3).
# VERIFY: linear elastic analysis clause (EN 1992-1-1 cl. 5.4).
CL_5_4 = "cl. 5.4"
# VERIFY: moment redistribution clause (EN 1992-1-1 cl. 5.5). v1 applies none.
CL_5_5 = "cl. 5.5"
# VERIFY: EC2 has no column-load clause; practice (as BS 8110 cl. 3.8.2.3): the larger of the
# simply supported and the continuous all-spans-loaded beam reaction (founder).
COLUMN_LOADS_PRACTICE = "Column loads from beam reactions (practice)"
# VERIFY (founder 2026-12-09): the BS 8110 simplified sub-frame used for EC2 column moments.
COLUMN_MOMENTS_PRACTICE = "Simplified sub-frame after BS 8110-1 cl. 3.2.1.2.3 (practice)"
# VERIFY: end restraint from the members framing in (cl. 5.8.3.2(3), relative flexibilities).
COLUMN_END_RESTRAINT_CLAUSE = "cl. 5.8.3.2(3)"

# Imposed load reduction with the number of storeys carried (spec 15 step 3, unit 4.3).
# VERIFY: EN 1991-1-1 cl. 6.3.1.2(11), Expr. (6.2): αn = (2 + (n - 2)ψ0)/n for n > 2
# (categories A to D), ψ0 from EN 1990 Table A1.1; n ≤ 2 taken as αn = 1.0.
CL_6_3_1_2_11 = "cl. 6.3.1.2(11), Expr. (6.2)"
ALPHA_N_MIN_STOREYS_CEN = 2  # the expression applies for n > 2
# VERIFY: UK NA to BS EN 1991-1-1, NA.2.6 (cl. 6.3.1.2(11)): αn = 1.1 - n/10 for
# 1 ≤ n ≤ 5; 0.6 for 5 < n ≤ 10; 0.5 for n > 10.
CL_6_3_1_2_11_UK = "cl. 6.3.1.2(11) and NA.2.6"
ALPHA_N_UK_INTERCEPT = 1.1
ALPHA_N_UK_PER_STOREY = 0.1
ALPHA_N_UK_LINEAR_UP_TO = 5
ALPHA_N_UK_MIDDLE = 0.6
ALPHA_N_UK_MIDDLE_UP_TO = 10
ALPHA_N_UK_ABOVE = 0.5
# VERIFY: EN 1991-1-1 cl. 6.2.2(2): where imposed load is an accompanying action, αn and ψ
# are not applied together (founder, spec 15 step 3).
IMPOSED_REDUCTION_NOTE = (
    "Where imposed load is an accompanying action, apply only one of ψ and αn "
    "(EN 1991-1-1 cl. 6.2.2(2)): Qk,reduced is used only where imposed load leads"
)

# Beam flexure (spec 07 step 1, unit 2.9). Rectangular stress block, fck ≤ 50 MPa.
CL_3_1_6_EXPR = "cl. 3.1.6(1)P, Expr. (3.15)"
CL_3_1_7 = "cl. 3.1.7(3)"
CL_3_2_7 = "cl. 3.2.7"
CL_6_1 = "cl. 6.1"
# VERIFY: λ = 0.8 for fck ≤ 50 MPa (EN 1992-1-1 cl. 3.1.7(3), Expr. (3.19)).
STRESS_BLOCK_DEPTH_FACTOR = 0.8
# VERIFY: η = 1.0 for fck ≤ 50 MPa (EN 1992-1-1 cl. 3.1.7(3), Expr. (3.21)).
STRESS_BLOCK_STRENGTH_FACTOR = 1.0
# VERIFY: εcu3 = 0.0035 for fck ≤ 50 MPa (EN 1992-1-1 Table 3.1).
CONCRETE_ULTIMATE_STRAIN = 0.0035
# VERIFY: Es = 200 kN/mm² (EN 1992-1-1 cl. 3.2.7(4)).
ES_MPa = 200_000.0
# Column sections (spec 20 step 1a). VERIFY: εc2 = 0.002 for fck ≤ 50 MPa (Table 3.1); a
# section wholly in compression pivots about εc2 (cl. 6.1(5), Figure 6.1).
CONCRETE_PIVOT_STRAIN = 0.002
COLUMN_SECTION_CLAUSE = "cl. 6.1, Figure 6.1 (cl. 3.1.7(3) stress block)"
# VERIFY: minimum eccentricity e0 = max(h/30, 20 mm) of the axial force (cl. 6.1(4)).
COLUMN_E0_DEPTH_DIVISOR = 30.0
COLUMN_E0_MIN_mm = 20.0
COLUMN_E0_CLAUSE = "cl. 6.1(4)"
# Braced column design (spec 20 step 1d-1). Every value below is VERIFY against EN 1992-1-1
# and the UK NA (founder to confirm; listed in the tracker).
COLUMN_BRACED_CLAUSE = "cl. 5.8.1 (braced members)"  # VERIFY: clause for the braced definition
# VERIFY: geometric imperfection θi = θ0 αh αm, αh = 2/√l (2/3 ≤ αh ≤ 1), αm = √(0.5(1 + 1/m)),
# m = 1 for an isolated member; ei = θi l0/2 (cl. 5.2(5), (7)); one direction at a time
# (cl. 5.8.9(2)).
IMPERFECTION_THETA0 = 1.0 / 200.0
IMPERFECTION_ALPHA_H_COEFF = 2.0
IMPERFECTION_ALPHA_H_MIN = 2.0 / 3.0
IMPERFECTION_ALPHA_H_MAX = 1.0
IMPERFECTION_MEMBERS = 1
IMPERFECTION_CLAUSE = "cl. 5.2(5), (7)"
# VERIFY: braced l0 = 0.5 l √((1 + k1/(0.45 + k1))(1 + k2/(0.45 + k2))) (Expr. (5.15)), k ≥ 0.1
# (cl. 5.8.3.2(3) note); k = Σ(EI/l)col / Σ 2(EI/l)beam for cracked beams with far ends fixed
# (Concrete Centre, How to: Columns, practice).
EFFECTIVE_LENGTH_FACTOR = 0.5
EFFECTIVE_LENGTH_K_OFFSET = 0.45
EFFECTIVE_LENGTH_K_MIN = 0.1
BEAM_CRACKED_STIFFNESS_FACTOR = 2.0
EFFECTIVE_LENGTH_CLAUSE = "cl. 5.8.3.2(3), Expr. (5.15)"
# VERIFY: λlim = 20 A B C / √n, A = 1/(1 + 0.2 φef), B = √(1 + 2ω), C = 1.7 - rm (rm positive in
# single curvature), C = 0.7 where the moments come from imperfections only (Expr. (5.13N)).
SLENDERNESS_LIMIT_COEFF = 20.0
SLENDERNESS_A_CREEP = 0.2
SLENDERNESS_C_BASE = 1.7
SLENDERNESS_C_IMPERFECTION = 0.7
SLENDERNESS_CLAUSE = "cl. 5.8.3.1, Expr. (5.13N)"
SLENDERNESS_RATIO_CLAUSE = "cl. 5.8.3.2(1)"
# VERIFY: M0e = 0.6 M02 + 0.4 M01 ≥ 0.4 M02 (Expr. (5.32)); MEd = max(M02, M0e + M2,
# M01 + 0.5 M2) (cl. 5.8.8.2, Concrete Centre form); M01, M02 include ei NEd.
EQUIVALENT_M02 = 0.6
EQUIVALENT_M01 = 0.4
EQUIVALENT_MIN = 0.4
SECOND_ORDER_HALF = 0.5
DESIGN_MOMENT_CLAUSE = "cl. 5.8.8.2, Expr. (5.32)"
# VERIFY: nominal curvature e2 = (1/r) l0²/c, c = 10; 1/r = Kr Kφ εyd/(0.45 d), d = h/2 + is;
# Kr = (1 + ω - n)/(1 + ω - 0.4) ≤ 1; Kφ = 1 + β φef ≥ 1, β = 0.35 + fck/200 - λ/150
# (cl. 5.8.8.2(4), 5.8.8.3, Expr. (5.33)-(5.37)).
CURVATURE_C = 10.0
CURVATURE_DEPTH_FACTOR = 0.45
CURVATURE_N_BAL = 0.4
CREEP_BETA_BASE = 0.35
CREEP_BETA_FCK_DIVISOR = 200.0
CREEP_BETA_LAMBDA_DIVISOR = 150.0
CURVATURE_CLAUSE = "cl. 5.8.8.3"
# VERIFY: biaxial exemption λy/λz ≤ 2, λz/λy ≤ 2 and relative eccentricity ≤ 0.2 or ≥ 5
# (cl. 5.8.9(3), Expr. (5.38a/b)); otherwise (MEdz/MRdz)^a + (MEdy/MRdy)^a ≤ 1 with a 1.0 / 1.5 /
# 2.0 at NEd/NRd 0.1 / 0.7 / 1.0, linear between, NRd = Ac fcd + As fyd (Expr. (5.39)).
BIAXIAL_SLENDERNESS_RATIO_MAX = 2.0
BIAXIAL_ECCENTRICITY_LOW = 0.2
BIAXIAL_ECCENTRICITY_HIGH = 5.0
BIAXIAL_EXEMPT_CLAUSE = "cl. 5.8.9(3), Expr. (5.38a/b)"
BIAXIAL_EXPONENT = ((0.1, 1.0), (0.7, 1.5), (1.0, 2.0))
BIAXIAL_CLAUSE = "cl. 5.8.9(4), Expr. (5.39)"
# Column detailing (spec 20 step 1d-2). VERIFY every value against EN 1992-1-1 + UK NA.
# VERIFY: bars φ ≥ 12 mm (cl. 9.5.2(1), UK NA); at least 4 bars in a rectangular column
# (cl. 9.5.2(4)).
COLUMN_MIN_BAR_MM = 12.0
COLUMN_MIN_BARS = 4
COLUMN_BARS_CLAUSE = "cl. 9.5.2(1), (4)"
# VERIFY: As,min = max(0.10 NEd/fyd, 0.002 Ac) (cl. 9.5.2(2), Expr. (9.12N)); As,max = 0.04 Ac
# outside laps (cl. 9.5.2(3), UK NA).
COLUMN_MIN_STEEL_AXIAL = 0.10
COLUMN_MIN_STEEL_GROSS = 0.002
COLUMN_MIN_STEEL_CLAUSE = "cl. 9.5.2(2), Expr. (9.12N)"
COLUMN_MAX_STEEL_RATIO = 0.04
COLUMN_MAX_STEEL_CLAUSE = "cl. 9.5.2(3)"
# VERIFY: links φ ≥ max(6 mm, φmax/4) (cl. 9.5.3(1)).
COLUMN_LINK_MIN_MM = 6.0
COLUMN_LINK_BAR_RATIO = 0.25
COLUMN_LINK_SIZE_CLAUSE = "cl. 9.5.3(1)"
# VERIFY (HIGH, founder): scl,tmax = min(20 φmin, the smaller column dimension, 400 mm) is the
# recommended value (cl. 9.5.3(3)); the UK NA may tighten it (founder recalls about 12 φmin /
# 240 mm, unconfirmed).
COLUMN_LINK_SPACING_BAR_RATIO = 20.0
COLUMN_LINK_SPACING_MAX_MM = 400.0
COLUMN_LINK_SPACING_CLAUSE = "cl. 9.5.3(3) (recommended value; UK NA to confirm)"
# VERIFY: × 0.6 within the larger column dimension above or below a beam or slab, and at laps
# (cl. 9.5.3(4)).
COLUMN_LINK_REDUCTION = 0.6
COLUMN_LINK_REDUCTION_CLAUSE = "cl. 9.5.3(4)"
# VERIFY: every corner bar held; no bar in a compression zone more than 150 mm from a
# restrained bar (cl. 9.5.3(6)), measured centre to centre, every face taken as compression.
COLUMN_RESTRAINT_MAX_MM = 150.0
COLUMN_RESTRAINT_CLAUSE = "cl. 9.5.3(6)"
# VERIFY: λ, η and εcu3 above take these values only up to fck 50 MPa (Expr. (3.19)-(3.22),
# Table 3.1); higher grades are rejected until their values are implemented.
FCK_MAX_MPa = 50.0
# Practice limits, not EN 1992-1-1 clauses (founder, 2026-11-14).
PRACTICE_LIMIT_REF = "Concrete Centre, How to: Beams (practice limit)"
# VERIFY: x/d ≤ 0.45 without redistribution; gives K' 0.167 (αcc 0.85) / 0.197 (αcc 1.0).
NEUTRAL_AXIS_MAX_RATIO = 0.45
# VERIFY: lever arm z ≤ 0.95d.
LEVER_ARM_MAX_RATIO = 0.95

# Beam shear (spec 07 step 2, unit 2.9). Members requiring design shear reinforcement,
# vertical links (α = 90°), no axial force (σcp = 0), non-prestressed (αcw = 1).
# The values below are the recommended ones; VERIFY that the UK NA adopts each unchanged.
CL_6_2_2 = "cl. 6.2.2(1), Expr. (6.2)"
CL_6_2_3_Z = "cl. 6.2.3(1)"
CL_6_2_3_THETA = "cl. 6.2.3(2), Expr. (6.7N)"
CL_6_2_3_NU = "cl. 6.2.3(3), Expr. (6.6N)"
CL_6_2_3_VRD_MAX = "cl. 6.2.3(3), Expr. (6.9)"
CL_6_2_3_ASW = "cl. 6.2.3(3), Expr. (6.8)"
CL_9_2_2_MIN = "cl. 9.2.2(5), Expr. (9.5N)"
CL_9_2_2_SL = "cl. 9.2.2(6), Expr. (9.6N)"
CL_9_2_2_ST = "cl. 9.2.2(8), Expr. (9.8N)"
# VERIFY: CRd,c = 0.18/γc (cl. 6.2.2(1) Note, recommended; UK NA same).
SHEAR_CRDC_NUMERATOR = 0.18
# VERIFY: vmin = 0.035 k^(3/2) fck^(1/2) (cl. 6.2.2(1), Expr. (6.3N); UK NA same).
SHEAR_VMIN_COEFF = 0.035
# VERIFY: k = 1 + √(200/d) ≤ 2.0, d in mm (cl. 6.2.2(1)).
SHEAR_K_DEPTH_REF_MM = 200.0
SHEAR_K_MAX = 2.0
# VERIFY: ρl = Asl/(bw d) ≤ 0.02 (cl. 6.2.2(1)).
SHEAR_RHO_L_MAX = 0.02
# VERIFY: z = 0.9d for shear (cl. 6.2.3(1)).
SHEAR_LEVER_ARM_RATIO = 0.9
# VERIFY: 1 ≤ cot θ ≤ 2.5 (cl. 6.2.3(2), Expr. (6.7N); UK NA same).
COT_THETA_MIN = 1.0
COT_THETA_MAX = 2.5
# VERIFY: ν1 = ν = 0.6(1 - fck/250) (cl. 6.2.3(3) Note 1, Expr. (6.6N)).
NU_COEFF = 0.6
NU_FCK_REF_MPa = 250.0
# VERIFY: αcw = 1 for non-prestressed members (cl. 6.2.3(3) Note 3).
ALPHA_CW = 1.0
# VERIFY: αcc = 1.0 in fcd for the strut check (VRd,max) under both NAs. UK NA
# cl. 3.1.6(1)P: 0.85 for compression in flexure and axial load, 1.0 for other phenomena
# (0.85 may be taken conservatively for all). Checked against the UK NA text (scan) and
# Tekla docs (founder, 2026-11-15); confirm against an official NA copy.
ALPHA_CC_SHEAR = 1.0
# VERIFY: ρw,min = 0.08 √fck / fyk (cl. 9.2.2(5), Expr. (9.5N); UK NA same).
RHO_W_MIN_COEFF = 0.08
# VERIFY: sl,max = 0.75d (1 + cot α), α = 90° (cl. 9.2.2(6), Expr. (9.6N)).
LINK_SPACING_MAX_RATIO = 0.75
# VERIFY: st,max = 0.75d ≤ 600 mm (cl. 9.2.2(8), Expr. (9.8N)).
LINK_LATERAL_SPACING_MAX_RATIO = 0.75
LINK_LATERAL_SPACING_MAX_MM = 600.0

# Beam deflection by span/effective depth (spec 07 step 3a, unit 2.9).
CL_7_4_2_K = "cl. 7.4.2(2), Table 7.4N"
CL_7_4_2_RHO0 = "cl. 7.4.2(2)"
CL_7_4_2_A = "cl. 7.4.2(2), Expr. (7.16a)"
CL_7_4_2_B = "cl. 7.4.2(2), Expr. (7.16b)"
CL_7_4_2_STEEL = "cl. 7.4.2(2), Expr. (7.17)"
CL_7_4_2 = "cl. 7.4.2(2)"
# VERIFY: Table 7.4N structural system factor K (UK NA Table NA.5 same): simply supported
# 1.0, end span of a continuous beam 1.3, interior span 1.5, cantilever 0.4.
DEFLECTION_K = MappingProxyType(
    {"simply_supported": 1.0, "end_span": 1.3, "interior_span": 1.5, "cantilever": 0.4}
)
# VERIFY: reference ratio ρ0 = √fck × 10⁻³ (cl. 7.4.2(2)).
RHO0_COEFF = 1e-3
# VERIFY: Expr. (7.16a) l/d = K[11 + 1.5√fck ρ0/ρ + 3.2√fck (ρ0/ρ - 1)^(3/2)], ρ ≤ ρ0;
# Expr. (7.16b) l/d = K[11 + 1.5√fck ρ0/(ρ - ρ') + (1/12)√fck √(ρ'/ρ0)], ρ > ρ0.
LD_BASE = 11.0
LD_COEFF_1 = 1.5
LD_COEFF_A2 = 3.2
LD_POWER_A = 1.5
LD_COEFF_B2 = 1.0 / 12.0
# VERIFY: Expr. (7.17) 310/σs = 500/(fyk As,req/As,prov), 500 MPa in N/mm².
STEEL_STRESS_REF_MPa = 500.0
# VERIFY: UK NA caps the steel stress factor 310/σs at 1.5.
STEEL_STRESS_FACTOR_MAX = 1.5
# VERIFY: flanged section factor F = 1 - 0.1 (bf/bw - 1) ≥ 0.8 (Concrete Centre, founder
# 2026-11-15), interpolating EC2 cl. 7.4.2(2) (× 0.8 for bf/bw > 3); applied to every
# flanged section, cantilevers included (conservative).
FLANGE_FACTOR_REF = "Concrete Centre (interpolation of cl. 7.4.2(2))"
FLANGE_FACTOR_SLOPE = 0.1
FLANGE_FACTOR_MIN = 0.8
# VERIFY: UK NA upper limit on span/effective depth: l/d ≤ 40K (founder 2026-11-15).
LD_CAP_K_MULTIPLIER = 40.0
LD_CAP_REF = "cl. 7.4.2(2) (UK NA: l/d ≤ 40K)"
# VERIFY: a cantilever over 7 m is outside the span/depth method's intended range: an info
# step asks for deflection to be calculated (cl. 7.4.3) (founder 2026-11-15).
CL_7_4_3 = "cl. 7.4.3"
# VERIFY: spans over 7 m supporting partitions liable to damage: l/d × 7/leff (leff in m)
# (cl. 7.4.2(2)); applied to every support type, cantilevers included.
LONG_SPAN_LIMIT_M = 7.0
# VERIFY (PD 6687 / Concrete Centre): ρ for a flanged span (flange in compression) uses the
# concrete area above the tension steel centroid, bf·hf + bw(d - hf); a cantilever (flange
# in tension) uses bw·d.
FLANGED_RHO_REF = "PD 6687 / Concrete Centre"

# Beam detailing (spec 07 step 3b, unit 2.9).
CL_TABLE_3_1 = "Table 3.1"
CL_9_2_1_1_MIN = "cl. 9.2.1.1(1), Expr. (9.1N)"
CL_9_2_1_1_MAX = "cl. 9.2.1.1(3)"
CL_8_2 = "cl. 8.2(2)"
CL_7_3_3 = "cl. 7.3.3(2), Table 7.3N"
CL_4_4_1_BOND = "cl. 4.4.1.2(3), Table 4.2; cl. 4.4.1.3"
CL_4_4_1_MIN = "cl. 4.4.1.2(2), Expr. (4.2); cl. 4.4.1.3"
CL_4_4_1_DUR = "cl. 4.4.1.2(5), Table 4.4N (UK: BS 8500)"
# VERIFY: fctm = 0.30 fck^(2/3) for fck ≤ 50 MPa (Table 3.1).
FCTM_COEFF = 0.30
# VERIFY: As,min = 0.26 (fctm/fyk) bt d ≥ 0.0013 bt d (cl. 9.2.1.1(1), Expr. (9.1N); UK NA
# same). bt: b (rectangular), bw (flanged, flange in compression), bf (flanged, flange in
# tension; founder 2026-11-15, conservative).
AS_MIN_FCTM_COEFF = 0.26
AS_MIN_RATIO = 0.0013
# VERIFY: As,max = 0.04 Ac for tension and for compression steel, outside laps
# (cl. 9.2.1.1(3); UK NA same).
AS_MAX_RATIO = 0.04
# VERIFY: clear distance ≥ max(k1 φ, dg + k2, 20 mm), k1 = 1, k2 = 5 mm (cl. 8.2(2);
# UK NA same).
MIN_CLEAR_K1 = 1.0
MIN_CLEAR_K2_MM = 5.0
MIN_CLEAR_ABS_MM = 20.0
# VERIFY: the same minimum, max(k1 φ, dg + k2, 20 mm), applies to the vertical clear gap
# between layers, bars of the layers vertically above each other (cl. 8.2(2), (3);
# founder, 2026-12-03).
# VERIFY: Table 7.3N maximum bar spacing (centre to centre) for wk = 0.3 mm (Table 7.1N,
# XC2-XC4, UK NA same), σs (N/mm²) → spacing (mm); linear between rows, 300 mm below
# 160 N/mm², none above 360 N/mm².
CRACK_SPACING_WK_0_3 = (
    (160.0, 300.0),
    (200.0, 250.0),
    (240.0, 200.0),
    (280.0, 150.0),
    (320.0, 100.0),
    (360.0, 50.0),
)
# VERIFY: σs ≈ fyd × (Gk + ψ2 Qk)/(γG Gk + γQ Qk) × As,req/As,prov (founder 2026-11-15,
# Concrete Centre How to: Beams).
CRACK_STRESS_REF = "Concrete Centre, How to: Beams"
# VERIFY: steel grades accepted, fyk 400-600 MPa (EN 1992-1-1 cl. 3.2.2(3), Annex C).
FYK_MIN_MPa = 400.0
FYK_MAX_MPa = 600.0
# VERIFY: cnom = cmin + Δcdev (Expr. 4.1); cmin,b = bar diameter (Table 4.2); cmin ≥ 10 mm
# (Expr. 4.2); Δcdev 10 mm recommended (cl. 4.4.1.3). cmin,dur not automated.
CMIN_ABS_MM = 10.0
DELTA_C_DEV_DEFAULT_MM = 10.0

# Self-weight (unit 2.7).
# VERIFY: reinforced concrete unit weight for EC2 projects (EN 1991-1-1 Table A.1).
# Founder default (2026-11-13).
CONCRETE_UNIT_WEIGHT_kN_per_m3 = 25.0

# VERIFY (spec 14 open item): imposed ψ is fixed at Category A/B (domestic, residential,
# office). Other categories differ, e.g. Category E (storage). Make it selectable per load
# before any warehouse design.

VALUES = MappingProxyType(
    {
        EC2NationalAnnex.UK_NA: NationalAnnexValues(
            gamma_g_sup=1.35,  # BS EN 1990 UK NA Table NA.A1.2(B). VERIFY
            gamma_g_inf=1.0,  # BS EN 1990 UK NA Table NA.A1.2(B). VERIFY
            gamma_q=1.5,  # BS EN 1990 UK NA Table NA.A1.2(B). VERIFY
            xi=0.925,  # BS EN 1990 UK NA Table NA.A1.2(B). VERIFY
            # BS EN 1990 UK NA Table NA.A1.1, Category A/B. VERIFY
            psi_imposed=Psi(psi0=0.7, psi1=0.5, psi2=0.3),
            # BS EN 1990 UK NA Table NA.A1.1, wind. VERIFY (ψ1, ψ2)
            psi_wind=Psi(psi0=0.5, psi1=0.2, psi2=0.0),
            gamma_c=1.5,  # BS EN 1992-1-1 UK NA, Table 2.1N. VERIFY
            gamma_s=1.15,  # BS EN 1992-1-1 UK NA, Table 2.1N. VERIFY
            gamma_c_accidental=1.2,  # BS EN 1992-1-1 UK NA, Table 2.1N. VERIFY
            gamma_s_accidental=1.0,  # BS EN 1992-1-1 UK NA, Table 2.1N. VERIFY
            # BS EN 1992-1-1 UK NA, cl. 3.1.6(1)P. VERIFY, incl. Nigerian practice
            alpha_cc=0.85,
        ),
        EC2NationalAnnex.CEN: NationalAnnexValues(
            gamma_g_sup=1.35,  # EN 1990:2002 Table A1.2(B) recommended. VERIFY
            gamma_g_inf=1.0,  # EN 1990:2002 Table A1.2(B) recommended. VERIFY
            gamma_q=1.5,  # EN 1990:2002 Table A1.2(B) recommended. VERIFY
            xi=0.85,  # EN 1990:2002 Table A1.2(B) recommended. VERIFY
            # EN 1990:2002 Table A1.1, Category A/B. VERIFY
            psi_imposed=Psi(psi0=0.7, psi1=0.5, psi2=0.3),
            # EN 1990:2002 Table A1.1, wind. VERIFY (ψ1, ψ2)
            psi_wind=Psi(psi0=0.6, psi1=0.2, psi2=0.0),
            gamma_c=1.5,  # EN 1992-1-1:2004 Table 2.1N recommended. VERIFY
            gamma_s=1.15,  # EN 1992-1-1:2004 Table 2.1N recommended. VERIFY
            gamma_c_accidental=1.2,  # EN 1992-1-1:2004 Table 2.1N recommended. VERIFY
            gamma_s_accidental=1.0,  # EN 1992-1-1:2004 Table 2.1N recommended. VERIFY
            alpha_cc=1.0,  # EN 1992-1-1:2004 cl. 3.1.6(1)P recommended. VERIFY
        ),
    }
)

# --- One-way slabs (spec 19 step 1, founder) ------------------------------------------

# VERIFY: every value and clause in this block.
# One-way coefficients as given for EC2 design by the Concrete Centre (from BS 8110-1
# Table 3.12, simple end supports), where: at least 3 approximately equal spans (within
# 15 %, founder), bay area over 30 m², qk ≤ 1.25 gk, qk ≤ 5 kN/m².
SLAB_COEFF_REF = "Concrete Centre, How to: Slabs (one-way coefficients)"
SLAB_COEFF_MIN_SPANS = 3
SLAB_COEFF_SPAN_DIFFERENCE = 0.15
SLAB_COEFF_MIN_BAY_AREA_m2 = 30.0
SLAB_COEFF_QK_GK_MAX = 1.25
SLAB_COEFF_QK_MAX_kN_per_m2 = 5.0
SLAB_M_END_SPAN = 0.086  # × F l, near middle of end span
SLAB_M_FIRST_INTERIOR_SUPPORT = 0.086  # × F l, at first interior support (hogging)
SLAB_M_INTERIOR_SPAN = 0.063  # × F l, middle of interior spans
SLAB_M_INTERIOR_SUPPORT = 0.063  # × F l, interior supports (hogging)
SLAB_V_OUTER_SUPPORT = 0.4  # × F, outer support
SLAB_V_FIRST_INTERIOR = 0.6  # × F, first interior support
SLAB_V_INTERIOR = 0.5  # × F, interior supports
# The coefficients include 20 % redistribution (δ = 0.8): used only where xu/d at every
# section is within cl. 5.5(4) δ ≥ k1 + k2 xu/d, i.e. xu/d ≤ (δ - k1)/k2 (founder).
CL_5_5_4 = "cl. 5.5(4)"
SLAB_COEFF_DELTA = 0.8
REDISTRIBUTION_K1_K2 = MappingProxyType(
    {
        EC2NationalAnnex.UK_NA: (0.4, 1.0),  # UK NA: k1 0.4, k2 0.6 + 0.0014/εcu2. VERIFY
        EC2NationalAnnex.CEN: (0.44, 1.25),  # recommended: k1 0.44, k2 1.25(0.6 + 0.0014/εcu2)
    }
)
# Slab detailing (cl. 9.3.1.1, 9.3.1.2): secondary steel ≥ 20 % of the main steel; bar
# spacing: main 2h ≤ 250 mm and secondary 3h ≤ 400 mm in areas of maximum moment (the
# designed sections), elsewhere main 3h ≤ 400 mm (top bars at simple edges); top steel at
# a simple edge ≥ 25 % of the span steel, extending 0.2 l from the face of the support.
CL_9_3_1_1 = "cl. 9.3.1.1"
CL_9_3_1_2 = "cl. 9.3.1.2(2)"
CL_6_2_1_SLAB = "cl. 6.2.1(4) and 6.2.2(1)"  # slabs: VEd ≤ VRd,c without shear links
# VERIFY: cantilever effective span leff = ln + a, a = min(h/2, t/2) (cl. 5.3.2.2(1),
# Expr. (5.8), Fig. 5.4), t the supporting beam's width (founder, spec 19 step 3a-2).
SLAB_CANTILEVER_SPAN_CLAUSE = "cl. 5.3.2.2(1), Expr. (5.8)"
SLAB_CANTILEVER_SUPPORT_RATIO = 0.5
SLAB_SECONDARY_RATIO = 0.2
SLAB_SPACING_MAX_MOMENT = ((2.0, 250.0), (3.0, 400.0))  # (× h, mm cap): main, secondary
SLAB_SPACING_ELSEWHERE_MAIN = (3.0, 400.0)
SLAB_EDGE_TOP_RATIO = 0.25
SLAB_EDGE_TOP_SPAN_RATIO = 0.2
# Crack control: slabs up to 200 mm thick that meet cl. 9.3 need no further measures
# (cl. 7.3.3(1)); thicker slabs get the Table 7.3N spacing check.
CL_7_3_3_1 = "cl. 7.3.3(1)"
SLAB_CRACK_FREE_H_MM = 200.0

# --- Two-way slabs (spec 19 step 2c, founder) -----------------------------------------
# VERIFY: every value and citation in this block. UK practice (Concrete Centre) designs
# EC2 two-way slabs with BS 8110-1 Tables 3.13-3.15 and their conditions; the data are in
# `codes/shared/two_way_coefficients.py` (entered by the founder). Same fallback as BS:
# a failed condition → Table 3.13 span moments, nominal top at every edge, a warning.
SLAB_TWO_WAY_MOMENT_REF = "Concrete Centre, after BS 8110 Table 3.14"
SLAB_TWO_WAY_SIMPLE_REF = "Concrete Centre, after BS 8110 Table 3.13"
SLAB_TWO_WAY_SHEAR_REF = "Concrete Centre, after BS 8110 Table 3.15"
SLAB_TWO_WAY_CONDITIONS_REF = "Concrete Centre, after BS 8110 cl. 3.5.3.5"
SLAB_TWO_WAY_LOAD_DIFFERENCE = 0.15  # practice value (founder)
SLAB_TWO_WAY_SPAN_DIFFERENCE = 0.15  # founder
# Corner torsion steel per Concrete Centre practice: 3/4 (both edges discontinuous) or 1/2
# (one) of the maximum mid-span steel, each of four layers, over lx/5.
SLAB_TORSION_REF = "Concrete Centre, after BS 8110 cl. 3.5.3.5"
SLAB_TORSION_BOTH_DISCONTINUOUS = 0.75
SLAB_TORSION_ONE_DISCONTINUOUS = 0.5
SLAB_TORSION_EXTENT_RATIO = 0.2

# --- Pad footings (spec 22 step 1c). VERIFY: every value and clause in this block. --------

# Bending at the column face across the full width (Concrete Centre "How to: Foundations";
# EN 1992-1-1 gives no clause for the section: practice).
PAD_BENDING_CLAUSE = "cl. 9.8.2.1 (moment at the column face: Concrete Centre practice)"
PAD_MIN_STEEL_CLAUSE = "cl. 9.2.1.1(1), Expr. (9.1N)"
PAD_SPACING_CLAUSE = "cl. 9.3.1.1(3); cl. 7.3.3, Table 7.3N"
PAD_SHEAR_CLAUSE = "cl. 6.2.2(1)"  # full width, section at d from the face
PAD_PUNCHING_CLAUSE = "cl. 6.4.4(2), Expr. (6.50), (6.51)"
PAD_FACE_CLAUSE = "cl. 6.4.5(3), Expr. (6.53)"
# Control perimeters searched from 0.5d to 2d from the column face in 0.25d steps (engine
# choice; cl. 6.4.4(2) asks for perimeters within 2d).
PAD_PUNCHING_FIRST_A_D = 0.5
PAD_PUNCHING_LAST_A_D = 2.0
PAD_PUNCHING_STEP_A_D = 0.25
# β = 1 + 1.8 √((ey/bz)² + (ez/by)²) for a rectangular column eccentric about both axes
# (cl. 6.4.3(3), Expr. (6.43)), by, bz the control perimeter dimensions.
PAD_BETA_COEFF = 1.8
# vRd,max = 0.4 ν fcd at the column face (cl. 6.4.5(3) as amended, used by JRC EUR 26566 p. 72;
# the UK NA value to confirm), fcd with αcc 1.0 as the beam strut (founder).
PAD_VRD_MAX_NU_FACTOR = 0.4
# Combined footings (spec 22 step 2b-2): β at a control perimeter open at a footing end, as
# the edge column value of cl. 6.4.3(6), Fig. 6.21N (VERIFY: recommended 1.4).
PAD_BETA_OPEN_END = 1.4

# --- Bond, anchorage and laps (spec 25 step 1a). No founder transcription yet: every value
# below is VERIFY against EN 1992-1-1 and the UK NA.
FCTK_005_RATIO = 0.7  # VERIFY: fctk,0.05 = 0.7 fctm (EN 1992-1-1 Table 3.1)
ALPHA_CT = 1.0  # VERIFY: αct (cl. 3.1.6(2)P; UK NA and recommended value 1.0)
BOND_FBD_COEFF = 2.25  # VERIFY: fbd = 2.25 η1 η2 fctd (cl. 8.4.2(2), Expr. (8.2))
ETA1_POOR_BOND = 0.7  # VERIFY: η1 = 0.7 for poor bond conditions (cl. 8.4.2(2))
ETA2_BAR_LIMIT_MM = 32.0  # VERIFY: η2 = 1.0 for φ ≤ 32, else (132 - φ)/100 (cl. 8.4.2(2))
# VERIFY: lb,min = max(0.3 lb,rqd, 10φ, 100 mm) in tension, max(0.6 lb,rqd, 10φ, 100 mm) in
# compression (cl. 8.4.4(1), Expr. (8.6), (8.7)); α1 … α5 taken as 1.0 (conservative).
LB_MIN_TENSION_RATIO = 0.3
LB_MIN_COMPRESSION_RATIO = 0.6
LB_MIN_BAR_RATIO = 10.0
LB_MIN_MM = 100.0
# VERIFY: l0 = α6 lb,rqd ≥ l0,min = max(0.3 α6 lb,rqd, 15φ, 200 mm), α6 = (ρ1/25)^0.5 within
# 1.0 … 1.5, ρ1 the percentage of bars lapped within 0.65 l0 (cl. 8.7.3(1), Expr. (8.10),
# (8.11), Table 8.3); α1, α2, α3, α5 taken as 1.0 (conservative).
LAP_MIN_RATIO = 0.3
LAP_MIN_BAR_RATIO = 15.0
LAP_MIN_MM = 200.0
ALPHA6_REFERENCE_PERCENT = 25.0
ALPHA6_MIN = 1.0
ALPHA6_MAX = 1.5
# VERIFY: minimum mandrel diameter φm,min = 4φ for φ ≤ 16 mm, 7φ for φ > 16 mm (cl. 8.3(2),
# Table 8.1N; UK NA).
MANDREL_SMALL_BAR_MAX_MM = 16.0
MANDREL_SMALL_RATIO = 4.0
MANDREL_LARGE_RATIO = 7.0
BOND_CLAUSE = "cl. 8.4.2, 8.4.3, 8.4.4"
LAP_CLAUSE = "cl. 8.7.3, Table 8.3"
MANDREL_CLAUSE = "cl. 8.3, Table 8.1N"

# --- Simplified curtailment (spec 25 step 1c). EN 1992-1-1 gives no simplified rules; UK
# practice (IStructE Manual for EC2, Concrete Centre) uses the BS 8110 Figure 3.24 / 3.25
# rules, cited here as practice (VERIFY), values as BS 8110 (see that factors module).
CURTAILMENT = MappingProxyType(
    {
        "beam": (0.15, 0.25, 0.6, 0.2, 0.15, 0.1, 0.3, 0.08, 0.5, 0.5, 0.5),
        "slab": (0.15, 0.3, 0.5, 0.0, 0.2, 0.1, 0.4, 0.1, 0.4, 0.5, 0.5),
    }
)
CURTAILMENT_CLAUSE = MappingProxyType(
    {
        "beam": "Simplified curtailment (practice, after BS 8110-1 Figure 3.24)",
        "slab": "Simplified curtailment (practice, after BS 8110-1 Figure 3.25)",
    }
)
CURTAILMENT_MIN_BAR_RATIO = 45.0  # practice, after BS 8110-1 Figures 3.24 / 3.25
END_ANCHORAGE_BAR_RATIO = 12.0  # practice; EN 1992-1-1 cl. 9.2.1.4 anchors at end supports
CURTAILMENT_EQUAL_SPAN_TOLERANCE = 0.15  # practice

# VERIFY: EN 1992-1-1 cl. 7.3.3 / 9.2.4: surface reinforcement in beams h ≥ 1000 mm (founder);
# warned only, not detailed.
SURFACE_REINFORCEMENT_MIN_DEPTH_mm = 1000.0
SURFACE_REINFORCEMENT_CLAUSE = "EN 1992-1-1 cl. 7.3.3, 9.2.4"
