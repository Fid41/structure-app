"""Beam explanations for BS 8110 (spec 24 step 24d-1). `CHECKED` marks wording the founder has
read; new or changed wording goes back to the default source, VERIFY."""

from engine.reports.notes.explain.template import CHECKED, Library, Template

TEXTS: Library = {
    "geometry.bf": Template(
        "The slab cast with the beam helps it carry sagging moments, so the beam acts as a "
        "flanged section. Only a limited width of slab can be relied on, and never more than "
        "is really there.",
        "Here that width is {value}.",
        covers=("geometry.lz", "geometry.bf_rule", "geometry.bf_actual"),
        source="docs/verification/bs8110-tables.md (cl. 3.4.1.5)",
    ),
    "flexure.As": Template(
        "The moment is carried by compression in the concrete on one side and tension in the "
        "bars on the other, a lever arm apart. Dividing the moment by the lever arm gives the "
        "pull in the bars, and the design strength of the steel turns it into an area.",
        "Here a moment of {M} needs {value} of tension steel.",
        covers=(
            "flexure.M", "flexure.fyd", "flexure.b", "flexure.K", "flexure.compression_steel",
            "flexure.z_calc", "flexure.z", "flexure.x", "flexure.Mf", "flexure.neutral_axis",
            "flexure.beta_f",
        ),
        source=CHECKED,
    ),
    "flexure.As2": Template(
        "The moment is more than the concrete can balance on its own, so bars are added on the "
        "compressed side to share the compression.",
        "Here {value} of compression steel is needed.",
        covers=("flexure.d2_x_limit", "flexure.d2_x", "flexure.fsc"),
        source=CHECKED,
    ),
    "flexure.hf_limit": Template(
        "The code's simple equation for a flanged beam holds only while the flange is thin "
        "compared with the effective depth.",
        source=CHECKED,
    ),
    "flexure.Mu": Template(
        "This is the largest moment the flanged section may carry without compression steel.",
        source=CHECKED,
    ),
    "shear.vmax": Template(
        "However many links are provided, the concrete between the cracks can still crush. The "
        "code therefore caps the average shear stress.",
        source=CHECKED,
    ),
    "shear.vc": Template(
        "Concrete carries part of the shear without any links. How much depends on the tension "
        "steel crossing the cracks, the depth of the beam and the concrete grade.",
        "Here the concrete can carry a stress of {value}, against a design shear stress of {v}.",
        covers=("shear.rho", "shear.depth_factor", "shear.fcu_factor", "shear.v"),
        source=CHECKED,
    ),
    "shear.asv_sv": Template(
        "Links carry the shear that the concrete cannot, and a minimum amount is always "
        "provided in a beam. The need is expressed as link area for each unit length of beam.",
        "Here it is {value}.",
        covers=("shear.band", "shear.fyvd"),
        source=CHECKED,
    ),
    "shear.sv_prov": Template(
        "The links are set out at a practical spacing, rounded down from the spacing worked "
        "out. This check confirms that the rounded spacing can still be built.",
        covers=("shear.asv", "shear.sv_calc", "shear.sv_max", "shear.sv"),
        source="engine",
    ),
    "shear.sv_prov_strength": Template(
        "The spacing must be close enough for the links to carry the shear.",
        source="engine",
    ),
    "shear.sv_prov_max": Template(
        "The spacing must also be small compared with the depth of the beam, so that every "
        "sloping crack meets a link.",
        source=CHECKED,
    ),
    "shear.lateral": Template(
        "Across the width of the beam the legs of the links must not be too far apart, or the "
        "middle of a wide beam is left without a leg.",
        covers=("shear.asv_sv_prov",),
        source=CHECKED,
    ),
    "deflection.actual": Template(
        "A beam that is slender for its span sags too much in use. Comparing the span with the "
        "effective depth controls this without working out the deflection itself. The basic "
        "ratio for the support conditions is adjusted for the stress in the tension steel and "
        "for any compression steel.",
        covers=(
            "deflection.basic", "deflection.span_factor", "deflection.m_bd2", "deflection.fs",
            "deflection.mft", "deflection.rho2", "deflection.mfc", "deflection.allowable",
        ),
        source=CHECKED,
    ),
    "deflection.span_limit": Template(
        "The span/depth method covers cantilevers only up to a limiting span. Beyond it the "
        "deflection has to be calculated.",
        source=CHECKED,
    ),
    "detailing.spacing_max": Template(
        "Bars too far apart let wide cracks form between them. The limit depends on the grade "
        "of the steel.",
        source="docs/verification/bs8110-tables.md (Table 3.28)",
    ),
    "detailing.cover_bar": Template(
        "The concrete over a main bar must be at least as thick as the bar, so that it can "
        "grip the bar without splitting.",
        source=CHECKED,
    ),
    "detailing.durability": Template(
        "Cover and concrete grade protect the steel from rusting. For this edition they are "
        "found from a separate standard, and the engine does not check them.",
        "The engineer must confirm the cover and the grade for the exposure.",
        source=CHECKED,
    ),
    "detailing.grade_exposure": Template(
        "Harsher conditions call for a stronger, denser concrete to protect the steel.",
        source=CHECKED,
    ),
    "detailing.cover_durability": Template(
        "Enough concrete must cover the steel to protect it from rusting in these conditions.",
        source=CHECKED,
    ),
}  # fmt: skip
