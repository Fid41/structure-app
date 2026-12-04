"""BS 8110-1 two-way slab rules (spec 19 step 2b, unit 5.2).

Restrained panels: Table 3.14 moments and Table 3.15 shears where every cl. 3.5.3.4
condition holds (printed met / not met); otherwise Table 3.13 span moments with nominal
top steel at every edge and a warning (founder). Corner torsion steel to cl. 3.5.3.5.
Sections, bars, shear, span/depth and nominal top steel are the one-way slab rules.
Coefficients come from `codes/shared/two_way_coefficients.py` (entered by the founder).
"""

from dataclasses import dataclass, replace
from typing import Self

from engine.calc_trace import CalcStep
from engine.codes.bs8110 import factors as f
from engine.codes.bs8110.slab import BS8110SlabRules
from engine.codes.shared import two_way_coefficients as tw
from engine.design.errors import DesignInputError
from engine.design.slab_panel import PanelBasis, SlabPanel, panel_coefficients, panel_conditions
from engine.design.slab_strip import Steps
from engine.units import n_per_mm2_to_kn_per_m2


@dataclass(frozen=True)
class BS8110PanelRules:
    slab: BS8110SlabRules
    tables: tw.TwoWayTables | None = tw.ENTERED_TABLES

    @property
    def strip_rules(self) -> BS8110SlabRules:
        return self.slab

    def with_grade(self, grade_MPa: float) -> Self:
        return replace(self, slab=self.slab.with_grade(grade_MPa))

    def _info(self, panel: SlabPanel, key: str, title: str, ref: str, value: str) -> CalcStep:
        strip = panel.strip()
        return self.slab._step(strip, "analysis", key, title, ref, title, "", {}, value, "-")

    def _conditions(self, panel: SlabPanel, gk_N_per_mm2: float) -> tuple[list[CalcStep], bool]:
        found = panel_conditions(
            panel, gk_N_per_mm2, f.SLAB_TWO_WAY_LOAD_DIFFERENCE, f.SLAB_TWO_WAY_SPAN_DIFFERENCE
        )
        ref = f.SLAB_TWO_WAY_CONDITIONS_CLAUSE
        steps = [self._info(panel, c.key, c.title, ref, c.text) for c in found]
        return steps, all(c.met for c in found)

    def basis(self, panel: SlabPanel, gk_N_per_mm2: float) -> PanelBasis:
        if self.tables is None:
            raise DesignInputError(
                f"{panel.element_id}: two-way slabs need BS 8110-1 Tables 3.13-3.15, which "
                "are not entered yet"
            )
        qk = panel.qk_N_per_mm2
        n = f.ULS_DI_DEAD.adverse * gk_N_per_mm2 + f.ULS_DI_IMPOSED.adverse * qk
        steps, restrained = self._conditions(panel, gk_N_per_mm2)
        case, coefficients = panel_coefficients(panel, self.tables, restrained)
        warnings: tuple[str, ...] = ()
        if restrained:
            method = f"Table 3.14 restrained panel: {case}"
        else:
            method = "Table 3.13 simply supported (cl. 3.5.3.4 condition not met)"
            warnings = (
                f"{panel.element_id}: a cl. 3.5.3.4 condition is not met: span moments from "
                "Table 3.13 (simply supported), nominal top steel at every edge",
            )
        ratio_step = self.slab._step(
            panel.strip(),
            "analysis",
            "two_way.ratio",
            "Panel aspect ratio",
            f.SLAB_TWO_WAY_MOMENT_TABLE,
            "ly / lx",
            "{y} / {x}",
            {"y": panel.ly_mm, "x": panel.lx_mm},
            panel.ratio,
            "-",
        )
        n_step = self.slab._step(
            panel.strip(),
            "analysis",
            "n",
            "Design load",
            f.ULS_TABLE,
            "n = 1.4 gk + 1.6 qk",
            "1.4 × {g} + 1.6 × {q}",
            {"g": n_per_mm2_to_kn_per_m2(gk_N_per_mm2), "q": n_per_mm2_to_kn_per_m2(qk)},
            n_per_mm2_to_kn_per_m2(n),
            "kN/m²",
        )
        method_ref = f.SLAB_TWO_WAY_MOMENT_TABLE if restrained else f.SLAB_TWO_WAY_SIMPLE_TABLE
        steps += [
            ratio_step,
            self._info(panel, "method", "Analysis method", method_ref, method),
            n_step,
        ]
        return PanelBasis(
            tuple(steps),
            restrained,
            n,
            coefficients,
            self.slab.code.clause(method_ref),
            self.slab.code.clause(f.SLAB_TWO_WAY_SHEAR_TABLE),
            warnings,
            f.SLAB_COEFF_REDISTRIBUTION_PERCENT,  # Table 3.28 -20 % column (founder)
        )

    def torsion(
        self,
        panel: SlabPanel,
        corner: str,
        discontinuous_edges: int,
        mid_as_mm2: float,
        d_mm: float,
        redistribution_percent: float,
    ) -> Steps:
        both = discontinuous_edges == 2
        share = f.SLAB_TORSION_BOTH_DISCONTINUOUS if both else f.SLAB_TORSION_ONE_DISCONTINUOUS
        strip, area = panel.strip(), share * mid_as_mm2
        edges = "both edges" if both else "one edge"
        req = self.slab._step(
            strip,
            "detailing",
            f"{corner}.torsion",
            f"Corner torsion steel ({edges} discontinuous)",
            f.SLAB_TORSION_CLAUSE,
            f"As,t = {share:g} As,span (each of four layers)",
            f"{share:g} × {{a}}",
            {"a": mid_as_mm2},
            area,
            "mm²",
        )
        bar_steps, _ = self.slab.bar_steps(
            strip,
            corner,
            d_mm,
            area,
            "Torsion bars per metre",
            "top and bottom, in both directions",
            redistribution_percent,
        )
        extent = self.slab._step(
            strip,
            "detailing",
            f"{corner}.extent",
            "Torsion steel extends from the corner",
            f.SLAB_TORSION_CLAUSE,
            "lx / 5 in both directions",
            "{l} / 5",
            {"l": panel.lx_mm},
            f.SLAB_TORSION_EXTENT_RATIO * panel.lx_mm,
            "mm",
        )
        return (req, *bar_steps, extent)
