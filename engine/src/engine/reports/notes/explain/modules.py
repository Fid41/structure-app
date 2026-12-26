"""What each module of the Structural Notes is about (spec 24 step 24d), printed under the
module's title when explanations are on. The structural layout has a line of its own."""

MODULE_TEXT = {
    "basis": "This module records what the design rests on: the code and its safety factors, the "
    "materials, the loads and how they are combined, the soil, and the assumptions of the "
    "analysis. Every later calculation uses these values.",
    "load_path": "Gk is dead load, which is always there; Qk is imposed load, which comes and "
    "goes. The two are kept apart all the way down, because the code factors them differently.",
    "slabs": "A slab carries the load on its floor to the beams or walls around it. It is "
    "designed as a strip of unit width: for bending, for shear and for deflection.",
    "beams": "A beam carries the slabs, and any walls on it, to the columns. Its bottom is "
    "stretched between the supports and its top over them, so it has main bars in both places, "
    "with links along its length to carry the shear.",
    "columns": "A column carries the beams above it down to the foundation. It is squeezed by "
    "the load and also bent: the beams framing into it seldom load it evenly – an edge column has "
    "beams on one side only – and the code adds a minimum eccentricity in any case. Its main bars "
    "and concrete resist both together, and its links hold the bars in place.",
    "foundations": "A foundation spreads the load of a column or wall over enough ground for "
    "the soil to carry it. Its size comes from the soil; its thickness and bars come from the "
    "bending and shear in the concrete.",
    "bar_schedule": "This schedule lists every bar to be cut and bent. The bar mark links each "
    "row to the drawings, and the shape code with its dimensions tells the bender what to make.",
    "summary": "This table gives the outcome for every element in the book: its reinforcement, "
    "the check that governs it and how much of the capacity is used.",
}
