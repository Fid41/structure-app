"""Beam explanations that hold for both design codes (spec 24 step 24d-1)."""

from engine.reports.notes.explain.template import CHECKED_BS, ENGINE, Library, Template

TEXTS: Library = {
    "loads.sum": Template(
        "Every load on the beam line is followed down to its supports, one source at a time. "
        "The reactions passed down must add up to at least the load applied; they may add up "
        "to more, because each support takes the larger of the continuous and the simply "
        "supported reaction.",
        covers=(
            "loads.source", "loads.gk", "loads.qk", "loads.reaction",
            "loads.assumption.supports", "loads.assumption.reactions",
            "loads.assumption.crossing",
        ),
        source=ENGINE,
    ),
    "analysis.assumption.method": Template(
        "The beam is analysed as one continuous member over all its supports, so a load on one "
        "span also bends the spans beside it. The analysis is {value}: moments grow in "
        "proportion to the loads, and none are moved from the supports to the spans afterwards.",
        covers=(
            "analysis.assumption.redistribution", "analysis.assumption.stiffness",
            "analysis.assumption.supports", "analysis.assumption.top_bars",
        ),
        source=ENGINE,
    ),
    "analysis.load": Template(
        "Imposed load can come and go, so the spans are loaded in several arrangements and "
        "each section is designed for the worst of them.",
        source=CHECKED_BS,
    ),
    "analysis.M_sag": Template(
        "A sagging moment stretches the bottom of the beam, so it sets the bottom bars.",
        "The largest from all the load arrangements is {value}.",
        source=ENGINE,
    ),
    "analysis.M_hog": Template(
        "Over a support the beam hogs: the top is stretched, so this moment sets the top bars. "
        "The engine prints hogging as negative.",
        "The largest from all the load arrangements is {value}.",
        source=ENGINE,
    ),
    "analysis.V_left": Template(
        "Shear is largest beside the supports, where the links are designed.",
        "At this end the largest from all the load arrangements is {value}.",
        covers=("analysis.V_right",),
        source=ENGINE,
    ),
    "analysis.R_max": Template(
        "This is the largest force the beam puts on the support under the design loads.",
        "Here it is {value}.",
        source=ENGINE,
    ),
    "analysis.R_min": Template(
        "A negative reaction means the beam tries to lift off this support under one of the "
        "load arrangements.",
        "Here the reaction is {value}.",
        source=ENGINE,
    ),
    "geometry.d": Template(
        "The effective depth is measured from the compressed face to the centre of the tension "
        "bars, not to the edge of the concrete. A larger effective depth needs less steel.",
        "Here it is {value}.",
        covers=("geometry.d2",),
        source=ENGINE,
    ),
    "geometry.bar_size": Template(
        "The effective depth depends on the bars, and the bars depend on the effective depth. "
        "This check confirms that the depth used belongs to the bars finally chosen.",
        source=ENGINE,
    ),
    "flexure.utilisation": Template(
        "This compares the tension steel the moment needs with the steel provided.",
        source=ENGINE,
    ),
    "flexure.nominal": Template(
        "No arrangement of the loads makes this span sag, so no bottom steel is needed for "
        "strength. The minimum steel is still provided.",
        source=ENGINE,
    ),
    "shear.V": Template(
        "This is the shear force the beam must carry at this end.",
        "Here it is {value}, taken at the centre of the support, which is on the safe side of "
        "the face of the support where the code allows it to be checked.",
        source=CHECKED_BS,
    ),
    "shear.utilisation": Template(
        "This compares the link steel the shear needs with the link steel provided.",
        source=ENGINE,
    ),
    "shear.not_designed": Template(
        "The shear design uses the tension steel at this end. The bending design found none, "
        "so the shear is not designed until the bending design is resolved.",
        source=ENGINE,
    ),
    "detailing.as_prov": Template(
        "The bars chosen must give at least the steel the design asks for: the larger of the "
        "steel for the moment and the code's minimum, which guards against a sudden failure "
        "when the concrete first cracks.",
        covers=("detailing.as_min", "detailing.as_design", "detailing.bars"),
        source=CHECKED_BS,
    ),
    "detailing.as2_prov": Template(
        "This section also needs bars on its compressed side. The bars chosen there must give "
        "at least the steel the design asks for.",
        covers=("detailing.as2_min", "detailing.as2_design", "detailing.bars2"),
        source=CHECKED_BS,
    ),
    "detailing.spacing_min": Template(
        "The bars need enough clear space between them for the concrete to flow around them "
        "and grip them.",
        source="docs/verification/bs8110-tables.md (cl. 3.12.11.1); EC2 cl. 8.2 VERIFY",
    ),
    "detailing.spacing_min_layer2": Template(
        "The second layer of bars needs the same clear space between its bars as the first.",
        source="docs/verification/bs8110-tables.md (cl. 3.12.11.1); EC2 cl. 8.2 VERIFY",
    ),
    "detailing.spacing2_min": Template(
        "The compression bars also need enough clear space for the concrete to flow around "
        "them.",
        source="docs/verification/bs8110-tables.md (cl. 3.12.11.1); EC2 cl. 8.2 VERIFY",
    ),
    "detailing.layer_gap": Template(
        "Where the bars stand in two layers, the gap between the layers must also let the "
        "concrete through.",
        source="docs/verification/bs8110-tables.md (cl. 3.12.11.1); EC2 cl. 8.2 VERIFY",
    ),
    "detailing.as_max": Template(
        "Too much steel in one section crowds the concrete and makes it hard to place, so the "
        "code sets an upper limit.",
        source="docs/verification/bs8110-tables.md (cl. 3.12.6.1); EC2 cl. 9.2.1.1 VERIFY",
    ),
    "detailing.as2_max": Template(
        "The upper limit on steel applies to the compression bars as well.",
        source="docs/verification/bs8110-tables.md (cl. 3.12.6.1); EC2 cl. 9.2.1.1 VERIFY",
    ),
}  # fmt: skip
