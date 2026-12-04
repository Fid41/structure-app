"""EN 1992-1-1 two-way slab rules (spec 19 step 2c, unit 5.2).

Coefficients per UK practice (Concrete Centre, after BS 8110 Tables 3.13-3.15) with the
same conditions and fallback as BS 8110 (founder); n from the governing EN 1990
combination (6.10, or the worse of 6.10a/b). Sections, bars (cl. 9.3.1.1, Table 7.3N above
200 mm), VEd ≤ VRd,c, span/depth (Table 7.4N) and top steel at simple edges are the
one-way slab rules; corner torsion steel per Concrete Centre practice. All VERIFY.
"""

from dataclasses import dataclass, replace
from typing import Self

from engine.calc_trace import CalcStep
from engine.codes.ec2 import factors as f
from engine.codes.ec2.slab import EC2SlabRules
from engine.codes.shared import two_way_coefficients as tw
from engine.design.errors import DesignInputError
from engine.design.slab_panel import PanelBasis, SlabPanel, panel_coefficients, panel_conditions
from engine.design.slab_strip import Steps
from engine.units import n_per_mm2_to_kn_per_m2


@dataclass(frozen=True)
class EC2PanelRules:
    slab: EC2SlabRules
    tables: tw.TwoWayTables | None = tw.ENTERED_TABLES

    @property
    def strip_rules(self) -> EC2SlabRules:
        return self.slab

    def with_grade(self, grade_MPa: float) -> Self:
        return replace(self, slab=self.slab.with_grade(grade_MPa))

    def _info(self, panel: SlabPanel, key: str, title: str, ref: str, value: str) -> CalcStep:
        return self.slab._step(panel.strip(), key, title, ref, title, "", {}, value, "-")

    def basis(self, panel: SlabPanel, gk_N_per_mm2: float) -> PanelBasis:
        if self.tables is None:
            raise DesignInputError(
                f"{panel.element_id}: two-way slabs need the coefficients of BS 8110-1 Tables "
                "3.13-3.15 (Concrete Centre practice), which are not entered yet"
            )
        found = panel_conditions(
            panel, gk_N_per_mm2, f.SLAB_TWO_WAY_LOAD_DIFFERENCE, f.SLAB_TWO_WAY_SPAN_DIFFERENCE
        )
        ref = f.SLAB_TWO_WAY_CONDITIONS_REF
        steps = [self._info(panel, f"analysis.{c.key}", c.title, ref, c.text) for c in found]
        restrained = all(c.met for c in found)
        case, coefficients = panel_coefficients(panel, self.tables, restrained)
        warnings: tuple[str, ...] = ()
        if restrained:
            method_ref, method = f.SLAB_TWO_WAY_MOMENT_REF, f"Restrained panel: {case}"
        else:
            method_ref = f.SLAB_TWO_WAY_SIMPLE_REF
            method = "Simply supported panel (a restrained-panel condition is not met)"
            warnings = (
                f"{panel.element_id}: a restrained-panel condition is not met: span moments "
                "for a simply supported panel, nominal top steel at every edge",
            )
        qk = panel.qk_N_per_mm2
        n, g, q, n_clause = self.slab._uls_load(gk_N_per_mm2, qk)
        steps += [
            self.slab._step(
                panel.strip(),
                "analysis.two_way.ratio",
                "Panel aspect ratio",
                f.SLAB_TWO_WAY_MOMENT_REF,
                "ly / lx",
                "{y} / {x}",
                {"y": panel.ly_mm, "x": panel.lx_mm},
                panel.ratio,
                "-",
            ),
            self._info(panel, "analysis.method", "Analysis method", method_ref, method),
            self.slab._step(
                panel.strip(),
                "analysis.n",
                "Design load",
                n_clause,
                "n = γG gk + γQ qk",
                f"{g:g} × {{g}} + {q:g} × {{q}}",
                {"g": n_per_mm2_to_kn_per_m2(gk_N_per_mm2), "q": n_per_mm2_to_kn_per_m2(qk)},
                n_per_mm2_to_kn_per_m2(n),
                "kN/m²",
            ),
        ]
        return PanelBasis(
            tuple(steps),
            restrained,
            n,
            coefficients,
            method_ref,
            f.SLAB_TWO_WAY_SHEAR_REF,
            warnings,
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
            f"detailing.{corner}.torsion",
            f"Corner torsion steel ({edges} discontinuous)",
            f.SLAB_TORSION_REF,
            f"As,t = {share:g} As,span (each of four layers)",
            f"{share:g} × {{a}}",
            {"a": mid_as_mm2},
            area,
            "mm²",
        )
        bar_steps, _ = self.slab._bars(
            strip, corner, area, "Torsion bars per metre", f.SLAB_SPACING_ELSEWHERE_MAIN
        )
        extent = self.slab._step(
            strip,
            f"detailing.{corner}.extent",
            "Torsion steel extends from the corner",
            f.SLAB_TORSION_REF,
            "lx / 5 in both directions",
            "{l} / 5",
            {"l": panel.lx_mm},
            f.SLAB_TORSION_EXTENT_RATIO * panel.lx_mm,
            "mm",
        )
        return (req, *bar_steps, extent)
