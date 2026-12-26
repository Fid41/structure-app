"""Slab explanations (spec 24 step 24d-2a). A beam paragraph is reused word for word where the
rule and the wording hold for a slab as well (`same`): it keeps its source and the founder's
check. Everything else is new wording: `VERIFY` until the founder has read it."""

from dataclasses import replace

from engine.reports.notes.explain import beam_bs8110, beam_ec2, beam_shared
from engine.reports.notes.explain.template import ENGINE, Library, Template


def same(library: Library, name: str, covers: tuple[str, ...] | None = None) -> Template:
    """A beam paragraph as it is, speaking for the slab's own steps when `covers` is given."""
    t = library[name]
    return t if covers is None else replace(t, covers=covers)


_MAIN = ("detailing.as_min", "detailing.as_req", "detailing.bars")

SHARED: Library = {
    "analysis.method": Template(
        "This names where the bending moments come from. Where a slab meets the conditions listed "
        "for them, ready-made coefficients give its moments. Where it does not, the engine uses "
        "the method named here instead.",
        covers=(
            "analysis.two_way", "analysis.coefficients", "analysis.redistribution",
            "analysis.one_way", "analysis.end", "analysis.assumption.method",
            "analysis.assumption.redistribution", "analysis.assumption.stiffness",
            "analysis.assumption.supports", "analysis.assumption.constant_ei",
        ),
        source=ENGINE,
    ),
    "analysis.n": Template(
        "The design load is the dead load and the imposed load, each multiplied by its safety "
        "factor in the code.",
        "Here it is {value}.",
        covers=("loads.sw", "loads.gk", "loads.qk"),
    ),
    "analysis.load": same(beam_shared.TEXTS, "analysis.load"),
    "loads.tip": Template(
        "A load along the free edge, such as a parapet, acts at the full length of the "
        "cantilever, so it bends the slab more than the same load placed near the support.",
        "Here it is {value}.",
        source=ENGINE,
    ),
    "geometry.leff": Template(
        "The design takes the cantilever as starting inside its supporting beam, not at the face "
        "of the beam, so its span is a little longer than the part that can be seen.",
        "Here it is {value}.",
    ),
    "analysis.M": Template(
        "This moment bends a strip of slab of unit width and sets the bars of that strip. A "
        "sagging moment needs its bars at the bottom, a hogging moment at the top.",
        "Here it is {value}.",
        source=ENGINE,
    ),
    "analysis.V": Template(
        "This is the shear the slab passes to its support along this edge.",
        "Here it is {value}.",
        source=ENGINE,
    ),
    "analysis.M_sag": Template(
        "A sagging moment stretches the bottom of the slab, so it sets the bottom bars.",
        "The largest from all the load arrangements is {value}.",
        source=ENGINE,
    ),
    "analysis.M_hog": Template(
        "Over a support the slab hogs: the top is stretched, so this moment sets the top bars. "
        "The engine prints hogging as negative.",
        "The largest from all the load arrangements is {value}.",
        source=ENGINE,
    ),
    "analysis.V_left": Template(
        "Shear is largest beside the supports, so the slab is checked there.",
        "At this end the largest from all the load arrangements is {value}.",
        covers=("analysis.V_right",),
        source=ENGINE,
    ),
    "analysis.R_max": Template(
        "This is the largest force the strip of slab puts on the support under the design loads.",
        "Here it is {value}.",
        source=ENGINE,
    ),
    "analysis.R_min": Template(
        "A negative reaction means the slab tries to lift off this support under one of the load "
        "arrangements.",
        "Here the reaction is {value}.",
        source=ENGINE,
    ),
    "analysis.r_far": Template(
        "The load on the cantilever tries to lift the far edge of the slab behind it. That slab "
        "must be heavy enough to stay down. The check takes the slab behind at its lightest and "
        "the cantilever at its heaviest. A reaction below zero would mean uplift.",
        covers=(
            "analysis.assumption", "analysis.w_back", "analysis.n_cantilever",
            "analysis.m_root",
        ),
        source=ENGINE,
    ),
    "analysis.extent": Template(
        "The top bars over the beam must reach back until the top of the slab behind is no "
        "longer stretched.",
        "Here that is {value} from the centre of the beam.",
        source=ENGINE,
    ),
    "geometry.d": same(beam_shared.TEXTS, "geometry.d", ()),
    "geometry.bar_size": Template(
        "The effective depth depends on the bars, and the bars depend on the effective depth. "
        "This check confirms that the bars finally chosen are no larger than the ones the depth "
        "was worked out for.",
        source=ENGINE,
    ),
    "flexure.no_compression_steel": Template(
        "A slab is too thin for bars on its compressed side to be practical, so the engine does "
        "not provide them.",
        source=ENGINE,
        failed="This section would need {value} of them, so this check is not met.",
    ),
    "detailing.distribution.as_prov": Template(
        "Bars are also needed across the main bars. They share the load between one strip of the "
        "slab and the next, and control the cracks that form as the concrete dries and cools.",
        covers=(
            "detailing.distribution.as_min", "detailing.distribution.as_req",
            "detailing.distribution.bars",
        ),
    ),
    "detailing.top.as_prov": Template(
        "The design takes this edge as free to turn, but the beam or wall under it holds it to "
        "some extent, so the top of the slab can crack along it. A smaller amount of top steel "
        "controls that.",
        covers=(
            "detailing.top.as_min", "detailing.top.as_req", "detailing.top.bars",
            "detailing.top.extent",
        ),
    ),
    "detailing.corner.as_prov": Template(
        "Where two edges meet, the corner of the slab tries to lift as the slab bends. Holding "
        "it down twists the slab there, so bars are needed at the top and at the bottom, in both "
        "directions.",
        covers=(
            "detailing.corner.torsion", "detailing.corner.bars", "detailing.corner.extent",
        ),
    ),
    "detailing.shared_top": Template(
        "The slabs on both sides of this beam need top steel over it. One set of bars serves "
        "both, so the larger need is provided.",
        source=ENGINE,
    ),
    "detailing.note": Template(
        "The cantilever pulls on the top of the slab behind it. The top bars across the beam are "
        "designed for the whole moment of the cantilever, and the slab behind is given no credit "
        "for the relief this brings to its own span.",
        source=ENGINE,
    ),
    "detailing.as_max": same(beam_shared.TEXTS, "detailing.as_max"),
}  # fmt: skip

BS8110: Library = {
    "flexure.As": same(beam_bs8110.TEXTS, "flexure.As"),
    "shear.V": Template(
        "This is the shear a strip of slab of unit width must carry along this edge.",
        "Here it is {value}.",
        source=ENGINE,
    ),
    "shear.vmax": Template(
        "The code caps the average shear stress, whatever the reinforcement, so that the concrete "
        "does not crush.",
    ),
    "shear.v_vc": Template(
        "A slab has no links, so the concrete must carry all of the shear on its own. How much it "
        "can carry depends on the tension steel, the depth of the slab and the concrete grade.",
        covers=(
            "shear.v", "shear.rho", "shear.depth_factor", "shear.fcu_factor", "shear.vc",
        ),
    ),
    "deflection.actual": Template(
        "A slab that is thin for its span sags too much in use. Comparing the span with the "
        "effective depth controls this without working out the deflection itself. The basic "
        "ratio for the support conditions is adjusted for the stress in the tension steel.",
        covers=beam_bs8110.TEXTS["deflection.actual"].covers,
    ),
    "deflection.span_limit": same(beam_bs8110.TEXTS, "deflection.span_limit"),
    "detailing.as_prov": same(beam_shared.TEXTS, "detailing.as_prov", _MAIN),
    "detailing.spacing_max": Template(
        "Bars too far apart let wide cracks form between them. The limit comes from the depth of "
        "the slab and, in thicker or more heavily reinforced slabs, from the grade of the steel "
        "as well.",
        source="docs/verification/bs8110-tables.md (cl. 3.12.11.2.7)",
    ),
    "detailing.cover_bar": same(beam_bs8110.TEXTS, "detailing.cover_bar"),
}  # fmt: skip

EC2: Library = {
    "analysis.quasi_permanent_ratio": Template(
        "Cracks are judged under the load that is on the slab most of the time, not under the "
        "full design load.",
        "Here that long-term load is {value} of the design load.",
    ),
    "flexure.As": same(beam_ec2.TEXTS, "flexure.As"),
    "shear.VEd": Template(
        "A slab has no links, so the concrete must carry all of the shear on its own. How much it "
        "can carry depends on the tension steel, the depth of the slab and the concrete grade.",
        covers=(
            "shear.k", "shear.rho_l", "shear.c_rd_c", "shear.v_min", "shear.v_rd_c",
        ),
    ),
    "deflection.actual": Template(
        "A slab that is thin for its span sags too much in use. Comparing the span with the "
        "effective depth controls this without working out the deflection itself. The basic "
        "ratio depends on the concrete, the amount of tension steel and the support conditions, "
        "and is adjusted for the steel provided and for long spans.",
        covers=beam_ec2.TEXTS["deflection.actual"].covers,
    ),
    "deflection.cantilever_long": same(beam_ec2.TEXTS, "deflection.cantilever_long"),
    "detailing.as_prov": same(beam_ec2.TEXTS, "detailing.as_prov", _MAIN),
    "detailing.spacing_max": Template(
        "Bars too far apart let wide cracks form between them. The limit comes from the thickness "
        "of the slab.",
    ),
    "detailing.crack": same(beam_ec2.TEXTS, "detailing.spacing_crack", ()),
    "detailing.cover_bond": same(beam_ec2.TEXTS, "detailing.cover_bond"),
    "detailing.cover_min": Template(
        "Every bar needs a least thickness of concrete over it, with an allowance for bars placed "
        "slightly out of position.",
    ),
}  # fmt: skip
