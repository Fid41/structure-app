"""Unit conversions for the API boundary. Internally the engine uses N, mm and MPa (N/mm²).

Every factor is an exact SI definition. Functions are linear and do not validate input.
"""

N_PER_KN = 1e3  # SI: 1 kN = 1000 N
MM_PER_M = 1e3  # SI: 1 m = 1000 mm
NMM_PER_KNM = 1e6  # SI: 1 kN·m = 1000 N × 1000 mm
KPA_PER_MPA = 1e3  # SI: 1 MPa = 1 N/mm² = 1000 kPa; 1 kPa = 1 kN/m²


def kn_to_n(value_kN: float) -> float:
    return value_kN * N_PER_KN


def n_to_kn(value_N: float) -> float:
    return value_N / N_PER_KN


def knm_to_nmm(value_kNm: float) -> float:
    return value_kNm * NMM_PER_KNM


def nmm_to_knm(value_Nmm: float) -> float:
    return value_Nmm / NMM_PER_KNM


def m_to_mm(value_m: float) -> float:
    return value_m * MM_PER_M


def mm_to_m(value_mm: float) -> float:
    return value_mm / MM_PER_M


def n_per_mm_to_kn_per_m(value_N_per_mm: float) -> float:
    """1 N/mm = 1000 N per 1000 mm = 1 kN/m."""
    return value_N_per_mm / N_PER_KN * MM_PER_M


def kn_per_m_to_n_per_mm(value_kN_per_m: float) -> float:
    return value_kN_per_m * N_PER_KN / MM_PER_M


def kpa_to_n_per_mm2(value_kPa: float) -> float:
    return value_kPa / KPA_PER_MPA


def n_per_mm2_to_kpa(value_N_per_mm2: float) -> float:
    return value_N_per_mm2 * KPA_PER_MPA


def kn_per_m2_to_n_per_mm2(value_kN_per_m2: float) -> float:
    """1 kN/m² = 1 kPa, so this equals `kpa_to_n_per_mm2`."""
    return value_kN_per_m2 / KPA_PER_MPA


def n_per_mm2_to_kn_per_m2(value_N_per_mm2: float) -> float:
    return value_N_per_mm2 * KPA_PER_MPA


def mm2_to_m2(value_mm2: float) -> float:
    return value_mm2 / MM_PER_M**2


def kn_per_m3_to_n_per_mm3(value_kN_per_m3: float) -> float:
    """1 kN/m³ = 1000 N / 10⁹ mm³."""
    return value_kN_per_m3 * N_PER_KN / MM_PER_M**3


MM_PER_LENGTH_UNIT = {"mm": 1.0, "m": MM_PER_M}  # project length units (unit 3.4)


def length_to_mm(value: float, unit: str) -> float:
    """A plan length in the project length unit ("mm" or "m") to mm."""
    return value * MM_PER_LENGTH_UNIT[unit]


def mm_to_length(value_mm: float, unit: str) -> float:
    """A plan length in mm to the project length unit ("mm" or "m")."""
    return value_mm / MM_PER_LENGTH_UNIT[unit]
