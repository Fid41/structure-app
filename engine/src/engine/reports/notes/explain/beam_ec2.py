"""Beam explanations for EC2 (spec 24 step 24d-1). # VERIFY: no transcription of EN 1992-1-1 is
held, so every code rule's wording here awaits the founder's check
(docs/verification/explanations.md lists them)."""

from engine.reports.notes.explain.template import Library, Template

TEXTS: Library = {
    "geometry.bf": Template(
        "The slab cast with the beam helps it carry sagging moments, so the beam acts as a "
        "flanged section. Only a limited width of slab on each side can be relied on, and "
        "never more than is really there.",
        "Here that width is {value}.",
        covers=("geometry.l0", "geometry.beff"),
    ),
    "analysis.quasi_permanent_ratio": Template(
        "Cracks are judged under the load that is on the beam most of the time, not under the "
        "full design load.",
        "Here that long-term load is {value} of the design load.",
    ),
    "flexure.As": Template(
        "The moment is carried by compression in the concrete on one side and tension in the "
        "bars on the other, a lever arm apart. Dividing the moment by the lever arm gives the "
        "pull in the bars, and the design strength of the steel turns it into an area.",
        "Here a moment of {M} needs {value} of tension steel.",
        covers=(
            "flexure.M", "flexure.fyd", "flexure.fcd", "flexure.b", "flexure.K_prime",
            "flexure.K", "flexure.compression_steel", "flexure.z_calc", "flexure.z", "flexure.x",
            "flexure.Mf", "flexure.neutral_axis", "flexure.MRf",
        ),
    ),
    "flexure.As2": Template(
        "The moment is more than the concrete can balance on its own, so bars are added on the "
        "compressed side to share the compression.",
        "Here {value} of compression steel is needed.",
        covers=("flexure.d2_x_limit", "flexure.d2_x", "flexure.fsc"),
    ),
    "flexure.Kw": Template(
        "The flange carries part of the moment and the web the rest. This checks that the web "
        "can carry its part without compression steel.",
    ),
    "shear.v_rd_c": Template(
        "Concrete carries some shear without any links. How much depends on the tension steel "
        "crossing the cracks, the depth of the beam and the concrete grade.",
        "Here the concrete alone can carry {value}, against a design shear of {V}.",
        covers=("shear.k", "shear.rho_l", "shear.c_rd_c", "shear.v_min", "shear.regime"),
    ),
    "shear.v_rd_max_45": Template(
        "With links, the beam works like a truss: the links are the ties and the concrete "
        "between the cracks forms sloping struts. However many links are provided, the struts "
        "must not crush.",
        covers=("shear.z", "shear.fcd", "shear.nu1"),
    ),
    "shear.cot_theta": Template(
        "The flatter the struts, the more links each crack crosses and the fewer links are "
        "needed, but the harder the struts are squeezed. The engine uses the flattest strut "
        "the code allows that does not crush.",
        "Here the cotangent of the strut angle is {value}.",
        covers=("shear.v_rd_max",),
    ),
    "shear.asw_s": Template(
        "Where links are designed they carry the whole shear, and a minimum amount is always "
        "provided in a beam. The need is expressed as link area for each unit length of beam.",
        "Here it is {value}.",
        covers=("shear.fywd", "shear.rho_w_min", "shear.asw_s_min", "shear.asw_s_strength"),
    ),
    "shear.s_prov": Template(
        "The links are set out at a practical spacing, rounded down from the spacing worked "
        "out. This check confirms that the rounded spacing can still be built.",
        covers=("shear.asw", "shear.s_calc", "shear.sl_max", "shear.s"),
        source="engine",
    ),
    "shear.s_prov_strength": Template(
        "The spacing must be close enough for the links to carry the shear.",
        source="engine",
    ),
    "shear.s_prov_max": Template(
        "The spacing must also be small compared with the depth of the beam, so that every "
        "sloping crack meets a link.",
    ),
    "shear.lateral": Template(
        "Across the width of the beam the legs of the links must not be too far apart, or the "
        "middle of a wide beam is left without a leg.",
        covers=("shear.asw_s_prov",),
    ),
    "deflection.actual": Template(
        "A beam that is slender for its span sags too much in use. Comparing the span with the "
        "effective depth controls this without working out the deflection itself. The basic "
        "ratio depends on the concrete, the amount of tension steel and the support "
        "conditions, and is adjusted for the steel provided, the flange and long spans.",
        covers=(
            "deflection.K", "deflection.rho0", "deflection.ac_ref", "deflection.rho",
            "deflection.rho2", "deflection.basic", "deflection.steel_factor",
            "deflection.flange_factor", "deflection.span_factor",
            "deflection.allowable_uncapped", "deflection.allowable",
        ),
    ),
    "deflection.cantilever_long": Template(
        "This cantilever is long enough that comparing span and depth may not control its "
        "deflection.",
        "The deflection should be calculated.",
    ),
    "detailing.spacing_crack": Template(
        "Bars too far apart let wide cracks form between them. The harder the steel works "
        "under the long-term load, the closer the bars must be.",
        covers=("detailing.sigma_s", "detailing.crack_spacing_max"),
    ),
    "detailing.as_prov": Template(
        "The bars chosen must give at least the steel the design asks for: the larger of the "
        "steel for the moment and the code's minimum. The minimum rises with the tensile "
        "strength of the concrete, so that the bars can take over when the concrete first "
        "cracks.",
        covers=(
            "detailing.fctm", "detailing.as_min", "detailing.as_design", "detailing.bars",
        ),
    ),
    "detailing.as2_prov": Template(
        "This section also needs bars on its compressed side. The bars chosen there must give "
        "at least the steel the design asks for.",
        covers=("detailing.bars2",),
    ),
    "detailing.cover_bond": Template(
        "The concrete over a main bar must be thick enough to grip the bar without splitting, "
        "with an allowance for bars placed slightly out of position.",
    ),
    "detailing.cover_link": Template(
        "The links are the steel nearest the surface, so they need enough cover of their own, "
        "with the same allowance for position.",
    ),
    "detailing.cover_durability": Template(
        "Cover and concrete quality protect the steel from rusting. The engine does not check "
        "them for the exposure.",
        "The engineer must confirm the cover for the exposure class.",
    ),
}  # fmt: skip
