"""Foundation explanations (spec 24 step 24d-2b): pads, strips, combined and strap footings.
The three footing forms share one set of kinds (`fill.kind`): "footing" (bending), "shear"
(a straight cut across the footing), "punching" (around the column) and "sizing"; a strap
footing's two pads use them too. The strap beam's
own section, link and span/depth steps are a beam's and take the beam paragraphs."""

from engine.reports.notes.explain import beam_bs8110, beam_ec2, beam_shared
from engine.reports.notes.explain.slab import same
from engine.reports.notes.explain.template import ENGINE, Library, Template

_NO_LINKS = "A footing has no links, so the concrete must carry all of the shear on its own. "
_CUT = "This checks a straight cut across the whole footing, a little way from the column or wall."
_CONE = (
    "The column could push a block of concrete out through the bottom of the footing. The shear is "
    "therefore checked on a line drawn around the column, some distance from its faces, where the "
    "concrete must carry it without links. A moment in the column makes this shear uneven, and an "
    "allowance is made for it."
)


SHARED: Library = {
    "sizing.soil_note": Template(
        "The allowable pressure comes from the soil investigation. The engine takes it as already "
        "allowing for ground water and for settlement, and it does not check settlement.",
        "The engineer must confirm both with the geotechnical report.",
        covers=("sizing.soil",),
        source=ENGINE,
    ),
    "sizing.plan": Template(
        "The engine takes the smallest plan size, in practical steps, that keeps the pressure on "
        "the soil within its limits. A size given by the engineer is checked but not changed.",
        source=ENGINE,
    ),
    "sizing.resultant": Template(
        "The footing is placed so that its middle lies under the combined force of the two "
        "columns, which makes the pressure on the soil as even as it can be.",
        "Here that point is {value} from the centre of the first column.",
        covers=("sizing.e",),
        source=ENGINE,
    ),
    "sizing.min_width": Template(
        "A strip is made wider than its wall by a practical least amount on each side, so that it "
        "can be built and can spread the load.",
        source=ENGINE,
    ),
    "sizing.q_max": Template(
        "The footing spreads the load of the building over the soil. The largest pressure under it "
        "must stay within what the soil can safely carry. The loads here are the real ones, "
        "without the safety factors used for the concrete; the moments from the columns keep "
        "theirs, which is on the safe side.",
        covers=("sizing.moments", "sizing.w", "sizing.P"),
    ),
    "sizing.q_min": Template(
        "If one side of the footing lifted off the soil, the rest would have to carry more. The "
        "smallest pressure must therefore not fall below zero.",
        source=ENGINE,
    ),
    "footing.M": Template(
        "The soil pushes up on the part of the footing that stands out beyond the column or wall "
        "and bends it like a cantilever turned upside down. This moment sets the bottom bars.",
        "Here it is {value}.",
        source="docs/verification/bs8110-tables.md (cl. 3.11.2.2); EC2 VERIFY",
    ),
    "footing.top.M": Template(
        "Between the two columns the soil bends the footing the other way, so its top is stretched "
        "and needs bars.",
        "Here the moment is {value}.",
        source=ENGINE,
    ),
    "footing.d": same(beam_shared.TEXTS, "geometry.d", ("footing.lx",)),
    "footing.utilisation": same(beam_shared.TEXTS, "flexure.utilisation"),
    "footing.shear": Template(
        "The shear is checked a little way out from the column or wall.",
        "Here that place lies outside the footing, so there is nothing to check.",
        source=ENGINE,
    ),
    "detailing.starters": Template(
        "The bars that start in the footing and carry on into the column must go deep enough for "
        "the concrete to grip them. A footing too thin for that has to be made thicker.",
    ),
    "strap.assumptions": Template(
        "The boundary column stands at the edge of its footing and would tip it over. The strap is "
        "a stiff beam that ties it to the footing of the next column and holds it level. The "
        "beam itself is taken as not resting on the soil.",
        covers=("strap.geometry",),
        source=ENGINE,
    ),
    "strap.R1": Template(
        "The boundary column stands off the middle of its footing, so the soil under that footing "
        "must push up with more than the load of the column.",
        "Here it pushes with {value}.",
        source=ENGINE,
    ),
    "strap.gap": Template(
        "The two footings must stand clear of each other. If they come too close, one combined "
        "footing is the better choice.",
        source=ENGINE,
    ),
    "strap.stiffness": Template(
        "The strap must be stiff enough to make the two footings work together. The engine asks "
        "for it to be at least as deep as the boundary footing is thick.",
        source=ENGINE,
    ),
    "strap.M": Template(
        "Between the two columns the top of the strap is stretched. This moment sets its top bars.",
        "Here the largest is {value}.",
        source=ENGINE,
    ),
    "strap.V": Template(
        "This is the largest shear in the strap, taken from the face of the column. It sets the "
        "links.",
        "Here it is {value}.",
        covers=("shear.strap_V",),
        source=ENGINE,
    ),
    "strap.bottom_bars": Template(
        "The bottom of the strap is stretched very little, so its bars may be set by something "
        "other than that moment: the bars needed to help the concrete in compression, the least "
        "steel of the code, or the bars that hold the links. The largest of these is provided.",
        covers=("strap.M_sag",),
        source=ENGINE,
    ),
    "strap.side_bars": Template(
        "A deep strap can crack along its sides, away from the main bars, so it needs small bars "
        "there as well.",
        source="docs/verification/bs8110-tables.md (cl. 3.12.11.2.6); EC2 VERIFY",
    ),
    "strap.link_spacing_min": Template(
        "Links set too close together leave no room to place the concrete.",
        source=ENGINE,
    ),
}  # fmt: skip

BS8110: Library = {
    "flexure.As": same(beam_bs8110.TEXTS, "flexure.As"),
    "footing.lc": Template(
        "Where the footing stands out far beyond the column, more of the bars are placed near the "
        "column, where the bending is greatest, and fewer outside.",
        "Here the bars are {value}.",
        source="docs/verification/bs8110-tables.md (cl. 3.11.3.2)",
    ),
    "footing.as_prov": same(
        beam_shared.TEXTS, "detailing.as_prov", ("footing.as_min", "footing.bars")
    ),
    "shear.v": Template(
        "The code caps the average shear stress, whatever the reinforcement, so that the concrete "
        "does not crush.",
        covers=("shear.V",),
    ),
    "shear.v_vc": Template(
        _NO_LINKS + _CUT,
        covers=("shear.rho", "shear.depth_factor", "shear.fcu_factor", "shear.vc"),
        source="docs/verification/bs8110-tables.md (cl. 3.11.3.4)",
    ),
    "punching.v_face": Template(
        "The shear stress is highest right at the faces of the column, where the concrete could "
        "crush. The code caps it there.",
        covers=("punching.veff_face",),
        source="docs/verification/bs8110-tables.md (cl. 3.7.7.2, 3.7.6.4)",
    ),
    "punching.v": Template(
        "The same cap on the shear stress applies on the line around the column that is used for "
        "the next check.",
        covers=("punching.V",),
    ),
    "punching.v_vc": Template(
        _CONE,
        covers=(
            "punching.u", "punching.perimeter", "punching.veff", "punching.rho",
            "punching.depth_factor", "punching.fcu_factor", "punching.vc",
        ),
        source="docs/verification/bs8110-tables.md (cl. 3.7.7, 3.7.6)",
    ),
}  # fmt: skip

EC2: Library = {
    "flexure.As": same(beam_ec2.TEXTS, "flexure.As"),
    "footing.as_prov": same(
        beam_ec2.TEXTS, "detailing.as_prov", ("footing.as_min", "footing.bars")
    ),
    "footing.spacing_max": same(
        beam_ec2.TEXTS, "detailing.spacing_crack", ("footing.quasi_permanent_ratio",)
    ),
    "shear.v_ed": Template(
        _NO_LINKS + _CUT,
        covers=("shear.k", "shear.rho_l", "shear.c_rd_c", "shear.v_min", "shear.v_rd_c"),
    ),
    "punching.v_face": Template(
        "The shear stress is highest right at the faces of the column, where the concrete could "
        "crush. The code caps it there.",
    ),
    "punching.v_rd": Template(
        _CONE + " The engine tries several such lines and prints the worst.",
        covers=("punching.perimeter", "punching.v_ed"),
    ),
}  # fmt: skip
