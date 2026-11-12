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
