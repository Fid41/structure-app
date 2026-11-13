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
