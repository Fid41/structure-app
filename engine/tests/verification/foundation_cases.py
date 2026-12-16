"""Spec 22 step 2e: the foundation cases of the founder's workbooks, built for the engine.

Sheets (read from copies; the founder's files are not changed):
  docs/verification/Foundation_Design_BS8110.xlsx  "Pad Footing", "Strip Footing",
      "Combined Footing" (BS 8110, 0.95 fy: designed here to the "1997 original" edition)
  docs/verification/Foundation_Design_Workbook.xlsx  "1 Pad", "2 Combined", "3 Strap",
      "4 Strip" (EC2, Expr. 6.10 1.35 / 1.5, fyk/1.15, UK NA K' 0.167)

Every case is given the sheet's plan size and thickness, so the structural values compare at
the same footing. The same geometry is also designed to the other code for the independent hand
calculation (`foundation_hand_calc.py`)."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from engine.calc_trace import CalcStep
from engine.codes.base import CodeSettings
from engine.codes.bs8110.beam import BeamMaterials
from engine.codes.bs8110.code import BS8110
from engine.codes.bs8110.combined import design_combined as bs_combined
from engine.codes.bs8110.edition import BS8110Edition
from engine.codes.bs8110.pad import PadInputs
from engine.codes.bs8110.pad import design_pad as bs_pad
from engine.codes.ec2.beam import EC2BeamMaterials
from engine.codes.ec2.code import EC2
from engine.codes.ec2.combined import design_combined as ec2_combined
from engine.codes.ec2.pad import EC2PadInputs
from engine.codes.ec2.pad import design_pad as ec2_pad
from engine.design import combined as cb
from engine.design.beam_sections import Detailing
from engine.design.pad import PadLoads, PadSoil
from engine.design.pad_rules import _BS8110Pads, _EC2Pads
from engine.design.quick_beam_codes import BS8110BeamInputs, EC2BeamInputs
from engine.design.strap import StrapInputs, design_strap
from engine.detailing.slab_bars import BarSpacing

Code = Literal["BS8110", "EC2"]

BS_ORIGINAL = BS8110(CodeSettings(edition=BS8110Edition.ORIGINAL_1997.value))  # sheets: 0.95 fy
BS = BS8110()  # Amd 3, for the hand calculation runs
EC = EC2()  # UK NA, Expr. (6.10)
BS_MATERIALS = BeamMaterials(30.0, 460.0)
EC2_MATERIALS = EC2BeamMaterials(25.0, 500.0)
GAMMA = {"BS8110": (1.4, 1.6), "EC2": (1.35, 1.5)}
STEEL_FACTOR = {"BS8110": 1.15, "EC2": 1.15}  # γms (Amd 3) / γs
UNIT_WEIGHT = {"BS8110": 24.0, "EC2": 25.0}


@dataclass(frozen=True)
class Result:
    steps: Mapping[str, CalcStep]
    status: str

    def value(self, key: str) -> float:
        """The value of the step whose id ends with `key`."""
        found = [s for k, s in self.steps.items() if k.endswith("." + key)]
        assert len(found) == 1, (key, [s.id for s in found])
        v = found[0].value
        assert isinstance(v, float | int), (key, v)
        return float(v)

    def text(self, key: str) -> str:
        found = [s for k, s in self.steps.items() if k.endswith("." + key)]
        assert len(found) == 1, key
        return str(found[0].value)


def result(steps: tuple[CalcStep, ...], status: str) -> Result:
    return Result({s.id: s for s in steps}, status)


def uls(code: Code, gk_kN: float, qk_kN: float) -> tuple[tuple[str, float], ...]:
    g, q = GAMMA[code]
    return ((f"{g}Gk + {q}Qk", (g * gk_kN + q * qk_kN) * 1e3),)


def loads(code: Code, gk_kN: float, qk_kN: float, my_kNm: float = 0.0) -> PadLoads:
    return PadLoads(gk_kN * 1e3, qk_kN * 1e3, uls(code, gk_kN, qk_kN), 0.0, my_kNm * 1e6)


# BS 8110 "Pad Footing": 400 × 400 column, Gk 900 / Qk 400, M along L 30 + 10 (ULS 58) kN·m,
# 3000 × 3000 × 600, D 1.0 m, qa 200 gross, cover 50, Y16 both ways.
def bs_sheet_pad(sls_moment_kNm: float | None = None) -> Result:
    """`sls_moment_kNm`: run with this base moment in place of the ULS 58 kN·m (the sheet's
    service moment 40 for sizing, or 0 for the face check without the moment term)."""
    pad_loads = PadLoads(900e3, 400e3, (("1.4Gk + 1.6Qk", 1900e3),), 0.0, 58e6)
    if sls_moment_kNm is not None:
        pad_loads = PadLoads(900e3, 400e3, pad_loads.uls, 0.0, sls_moment_kNm * 1e6)
    bars = BarSpacing(16.0, 225.0)
    i = PadInputs(
        "F1",
        pad_loads,
        PadSoil("SP1", "Sheet", 200.0, "gross", 18.0, 1000.0),
        (400.0, 400.0),
        24.0,
        50.0,
        (16.0,),
        "Y",
        (3000.0, 3000.0, 600.0),
        (bars, bars),
    )
    d = bs_pad(i, BS_MATERIALS, BS_ORIGINAL)
    return result(d.steps, d.status)


# Strip footings, a 1 m run: (wall t, Gk, Qk kN/m, B, h, D, qa, cover, transverse bar).
STRIPS = {
    "BS8110": (230.0, 150.0, 60.0, 1200.0, 400.0, 1000.0, 200.0, 50.0, 12.0),  # "Strip Footing"
    "EC2": (225.0, 60.0, 20.0, 900.0, 250.0, 250.0, 100.0, 50.0, 12.0),  # "4 Strip"
}


def strip(sheet: Code, code: Code, original: bool = True) -> Result:
    """The `sheet` strip designed to `code` (Y12 transverse bars at the sheet's spacing)."""
    t, gk, qk, b, h, depth, qa, cover, bar = STRIPS[sheet]
    spacing = 200.0 if sheet == "BS8110" else 300.0
    soil = PadSoil("SP1", "Sheet", qa, "gross", 18.0, depth)
    given = (1000.0, b, h)
    bars = (None, BarSpacing(bar, spacing))
    if code == "BS8110":
        d = bs_pad(
            PadInputs(
                "F1",
                loads(code, gk, qk),
                soil,
                (1000.0, t),
                UNIT_WEIGHT[code],
                cover,
                (10.0, 12.0),
                "Y",
                given,
                bars,
                strip=True,
            ),
            BS_MATERIALS,
            BS_ORIGINAL if original else BS,
        )
        return result(d.steps, d.status)
    e = ec2_pad(
        EC2PadInputs(
            "F1",
            loads(code, gk, qk),
            soil,
            (1000.0, t),
            UNIT_WEIGHT[code],
            cover,
            (12.0,),
            "Y",
            given,
            bars,
            strip=True,
        ),
        EC2_MATERIALS,
        EC,
    )
    return result(e.steps, e.status)


# EC2 "1 Pad": 400 × 400 column, Gk 800 / Qk 400, 2600 × 2600 × 600, qa 200, cover 50, Y16.
def ec2_sheet_pad() -> Result:
    bars = BarSpacing(16.0, 225.0)  # the sheet's 276 mm exceeds the Table 7.3N spacing
    i = EC2PadInputs(
        "F1",
        loads("EC2", 800.0, 400.0),
        PadSoil("SP1", "Sheet", 200.0, "gross", 18.0, 600.0),
        (400.0, 400.0),
        25.0,
        50.0,
        (16.0,),
        "Y",
        (2600.0, 2600.0, 600.0),
        (bars, bars),
    )
    d = ec2_pad(i, EC2_MATERIALS, EC)
    return result(d.steps, d.status)


@dataclass(frozen=True)
class CombinedCase:
    """Columns (side, Gk, Qk), spacing, projection of the left end beyond column 1's centre,
    L, B, h, founding depth, allowable, cover, bar sizes."""

    columns: tuple[tuple[float, float, float], tuple[float, float, float]]
    spacing_mm: float
    projection_mm: float
    size_mm: tuple[float, float, float]
    depth_mm: float
    allowable_kPa: float
    cover_mm: float
    bars_mm: tuple[float, ...]


COMBINED = {
    # "Combined Footing": 400 / 450 columns, 800 + 300 / 1100 + 450 kN, column 1 0.6 m from the
    # left end, L 5.9, B 2.6, h 900, D 1.0, qa 200 gross, cover 50, Y16 bottom / Y20 top.
    "BS8110": CombinedCase(
        ((400.0, 800.0, 300.0), (450.0, 1100.0, 450.0)),
        4000.0,
        600.0,
        (5900.0, 2600.0, 900.0),
        1000.0,
        200.0,
        50.0,
        (16.0, 20.0),
    ),
    # "2 Combined": column A (400, face on the boundary) 500 + 250, B (450) 700 + 350 kN,
    # S 4.0, L = 2 × 2.5333 = 5.0667 m, B 2.0, h 900, qa 200, cover 50, Y20.
    "EC2": CombinedCase(
        ((400.0, 500.0, 250.0), (450.0, 700.0, 350.0)),
        4000.0,
        200.0,
        (5066.0 + 2.0 / 3.0, 2000.0, 900.0),
        900.0,
        200.0,
        50.0,
        (20.0,),
    ),
}


def combined_inputs(sheet: Code, code: Code) -> cb.CombinedInputs:
    c = COMBINED[sheet]
    columns = tuple(
        cb.CombinedColumn(f"C{k + 1}", side, side, loads(code, gk, qk))
        for k, (side, gk, qk) in enumerate(c.columns)
    )
    assert len(columns) == 2
    return cb.CombinedInputs(
        "F1",
        (columns[0], columns[1]),
        c.spacing_mm,
        PadSoil("SP1", "Sheet", c.allowable_kPa, "gross", 18.0, c.depth_mm),
        UNIT_WEIGHT[code],
        c.cover_mm,
        c.bars_mm,
        "Y",
        given_mm=c.size_mm,
        fixed_end=(0, c.projection_mm),
    )


def combined(sheet: Code, code: Code, original: bool = True) -> Result:
    i = combined_inputs(sheet, code)
    if code == "BS8110":
        d = bs_combined(i, BS_MATERIALS, BS_ORIGINAL if original else BS)
        return result(d.steps, d.status)
    e = ec2_combined(i, EC2_MATERIALS, EC)
    return result(e.steps, e.status)


# "3 Strap": column 1 (400, face on the boundary) 600 + 300, column 2 (400) 800 + 400 kN, l 6.0,
# exterior pad L1 2.0 (sheet's choice) × B1 2.9 × 600, strap 500 × 1000, cover 40 (strap) / 50
# (pads), links 10, Y25 strap bars, Y16 pad bars, qa 200.
STRAP_COLUMNS = ((400.0, 600.0, 300.0), (400.0, 800.0, 400.0))
STRAP_SPACING_MM = 6000.0
STRAP_PAD_MM = (2000.0, 2900.0, 600.0)
STRAP_BEAM_MM = (500.0, 1000.0)


def strap_inputs(code: Code, unit_weight_kN_per_m3: float | None = None) -> StrapInputs:
    columns = [
        cb.CombinedColumn(f"C{k + 1}", side, side, loads(code, gk, qk))
        for k, (side, gk, qk) in enumerate(STRAP_COLUMNS)
    ]
    weight = UNIT_WEIGHT[code] if unit_weight_kN_per_m3 is None else unit_weight_kN_per_m3
    return StrapInputs(
        "F1",
        columns[0],
        columns[1],
        STRAP_SPACING_MM,
        PadSoil("SP1", "Sheet", 200.0, "gross", 18.0, 1000.0),
        weight,
        (GAMMA[code][0],),
        300.0,
        STRAP_PAD_MM,
        STRAP_BEAM_MM,
    )


def strap(code: Code) -> Result:
    i = strap_inputs(code)
    detailing = Detailing(40.0, 10.0, 2, 20.0, 25.0, 12.0, "Y", 25.0)
    pad_common = (UNIT_WEIGHT[code], 50.0, (16.0,), "Y")
    if code == "BS8110":
        pads_bs = _BS8110Pads(BS, BS_MATERIALS, pad_common)
        beams_bs = BS8110BeamInputs(30.0, 460.0, 460.0, "mild")
        d = design_strap(i, BS, pads_bs, beams_bs, detailing)
        return result(d.steps, d.status)
    pads_ec2 = _EC2Pads(EC, EC2_MATERIALS, pad_common)
    d = design_strap(i, EC, pads_ec2, EC2BeamInputs(25.0, 500.0, 500.0), detailing)
    return result(d.steps, d.status)
