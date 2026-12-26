# Explanations in the Structural Notes

Written by `engine/tests/reports/test_notes_explanations.py` from the templates
(`engine/src/engine/reports/notes/explain/`); regenerate with `UPDATE_SNAPSHOTS=1`.
Do not edit by hand.

Places in braces are filled with the engine's printed values; the outcome of a check
is added from its status ("Here 10.0 is within the 23.0 allowed."). **Source**:
`VERIFY` = the wording says what a code rule means and awaits the founder's check;
`checked by reviewer` = the founder has read and accepted that wording;
`engine` = it says what the engine does; otherwise the founder's transcription.

## Modules

- **basis**: This module records what the design rests on: the code and its safety factors, the materials, the loads and how they are combined, the soil, and the assumptions of the analysis. Every later calculation uses these values.
- **load_path**: Gk is dead load, which is always there; Qk is imposed load, which comes and goes. The two are kept apart all the way down, because the code factors them differently.
- **slabs**: A slab carries the load on its floor to the beams or walls around it. It is designed as a strip of unit width: for bending, for shear and for deflection.
- **beams**: A beam carries the slabs, and any walls on it, to the columns. Its bottom is stretched between the supports and its top over them, so it has main bars in both places, with links along its length to carry the shear.
- **columns**: A column carries the beams above it down to the foundation. It is squeezed by the load and also bent: the beams framing into it seldom load it evenly – an edge column has beams on one side only – and the code adds a minimum eccentricity in any case. Its main bars and concrete resist both together, and its links hold the bars in place.
- **foundations**: A foundation spreads the load of a column or wall over enough ground for the soil to carry it. Its size comes from the soil; its thickness and bars come from the bending and shear in the concrete.
- **bar_schedule**: This schedule lists every bar to be cut and bent. The bar mark links each row to the drawings, and the shape code with its dimensions tells the bender what to make.
- **summary**: This table gives the outcome for every element in the book: its reinforcement, the check that governs it and how much of the capacity is used.

## Beam, BS8110

42 paragraphs, 0 with wording to VERIFY.

| Step | Text | Also speaks for | Source |
|---|---|---|---|
| analysis.M_hog | Over a support the beam hogs: the top is stretched, so this moment sets the top bars. The engine prints hogging as negative. The largest from all the load arrangements is {value}. | – | engine |
| analysis.M_sag | A sagging moment stretches the bottom of the beam, so it sets the bottom bars. The largest from all the load arrangements is {value}. | – | engine |
| analysis.R_max | This is the largest force the beam puts on the support under the design loads. Here it is {value}. | – | engine |
| analysis.R_min | A negative reaction means the beam tries to lift off this support under one of the load arrangements. Here the reaction is {value}. | – | engine |
| analysis.V_left | Shear is largest beside the supports, where the links are designed. At this end the largest from all the load arrangements is {value}. | V_right | engine |
| analysis.assumption.method | The beam is analysed as one continuous member over all its supports, so a load on one span also bends the spans beside it. The analysis is {value}: moments grow in proportion to the loads, and none are moved from the supports to the spans afterwards. | assumption.redistribution, assumption.stiffness, assumption.supports, assumption.top_bars | engine |
| analysis.load | Imposed load can come and go, so the spans are loaded in several arrangements and each section is designed for the worst of them. | – | checked by reviewer, 2026-12-26 |
| deflection.actual | A beam that is slender for its span sags too much in use. Comparing the span with the effective depth controls this without working out the deflection itself. The basic ratio for the support conditions is adjusted for the stress in the tension steel and for any compression steel. | basic, span_factor, m_bd2, fs, mft, rho2, mfc, allowable | checked by reviewer, 2026-12-26 |
| deflection.span_limit | The span/depth method covers cantilevers only up to a limiting span. Beyond it the deflection has to be calculated. | – | checked by reviewer, 2026-12-26 |
| detailing.as2_max | The upper limit on steel applies to the compression bars as well. | – | docs/verification/bs8110-tables.md (cl. 3.12.6.1) |
| detailing.as2_prov | This section also needs bars on its compressed side. The bars chosen there must give at least the steel the design asks for. | as2_min, as2_design, bars2 | checked by reviewer, 2026-12-26 |
| detailing.as_max | Too much steel in one section crowds the concrete and makes it hard to place, so the code sets an upper limit. | – | docs/verification/bs8110-tables.md (cl. 3.12.6.1) |
| detailing.as_prov | The bars chosen must give at least the steel the design asks for: the larger of the steel for the moment and the code's minimum, which guards against a sudden failure when the concrete first cracks. | as_min, as_design, bars | checked by reviewer, 2026-12-26 |
| detailing.cover_bar | The concrete over a main bar must be at least as thick as the bar, so that it can grip the bar without splitting. | – | checked by reviewer, 2026-12-26 |
| detailing.cover_durability | Enough concrete must cover the steel to protect it from rusting in these conditions. | – | checked by reviewer, 2026-12-26 |
| detailing.durability | Cover and concrete grade protect the steel from rusting. For this edition they are found from a separate standard, and the engine does not check them. The engineer must confirm the cover and the grade for the exposure. | – | checked by reviewer, 2026-12-26 |
| detailing.grade_exposure | Harsher conditions call for a stronger, denser concrete to protect the steel. | – | checked by reviewer, 2026-12-26 |
| detailing.layer_gap | Where the bars stand in two layers, the gap between the layers must also let the concrete through. | – | docs/verification/bs8110-tables.md (cl. 3.12.11.1) |
| detailing.spacing2_min | The compression bars also need enough clear space for the concrete to flow around them. | – | docs/verification/bs8110-tables.md (cl. 3.12.11.1) |
| detailing.spacing_max | Bars too far apart let wide cracks form between them. The limit depends on the grade of the steel. | – | docs/verification/bs8110-tables.md (Table 3.28) |
| detailing.spacing_min | The bars need enough clear space between them for the concrete to flow around them and grip them. | – | docs/verification/bs8110-tables.md (cl. 3.12.11.1) |
| detailing.spacing_min_layer2 | The second layer of bars needs the same clear space between its bars as the first. | – | docs/verification/bs8110-tables.md (cl. 3.12.11.1) |
| flexure.As | The moment is carried by compression in the concrete on one side and tension in the bars on the other, a lever arm apart. Dividing the moment by the lever arm gives the pull in the bars, and the design strength of the steel turns it into an area. Here a moment of {M} needs {value} of tension steel. | M, fyd, b, K, compression_steel, z_calc, z, x, Mf, neutral_axis, beta_f | checked by reviewer, 2026-12-26 |
| flexure.As2 | The moment is more than the concrete can balance on its own, so bars are added on the compressed side to share the compression. Here {value} of compression steel is needed. | d2_x_limit, d2_x, fsc | checked by reviewer, 2026-12-26 |
| flexure.Mu | This is the largest moment the flanged section may carry without compression steel. | – | checked by reviewer, 2026-12-26 |
| flexure.hf_limit | The code's simple equation for a flanged beam holds only while the flange is thin compared with the effective depth. | – | checked by reviewer, 2026-12-26 |
| flexure.nominal | No arrangement of the loads makes this span sag, so no bottom steel is needed for strength. The minimum steel is still provided. | – | engine |
| flexure.utilisation | This compares the tension steel the moment needs with the steel provided. | – | engine |
| geometry.bar_size | The effective depth depends on the bars, and the bars depend on the effective depth. This check confirms that the depth used belongs to the bars finally chosen. | – | engine |
| geometry.bf | The slab cast with the beam helps it carry sagging moments, so the beam acts as a flanged section. Only a limited width of slab can be relied on, and never more than is really there. Here that width is {value}. | lz, bf_rule, bf_actual | docs/verification/bs8110-tables.md (cl. 3.4.1.5) |
| geometry.d | The effective depth is measured from the compressed face to the centre of the tension bars, not to the edge of the concrete. A larger effective depth needs less steel. Here it is {value}. | d2 | engine |
| loads.sum | Every load on the beam line is followed down to its supports, one source at a time. The reactions passed down must add up to at least the load applied; they may add up to more, because each support takes the larger of the continuous and the simply supported reaction. | source, gk, qk, reaction, assumption.supports, assumption.reactions, assumption.crossing | engine |
| shear.V | This is the shear force the beam must carry at this end. Here it is {value}, taken at the centre of the support, which is on the safe side of the face of the support where the code allows it to be checked. | – | checked by reviewer, 2026-12-26 |
| shear.asv_sv | Links carry the shear that the concrete cannot, and a minimum amount is always provided in a beam. The need is expressed as link area for each unit length of beam. Here it is {value}. | band, fyvd | checked by reviewer, 2026-12-26 |
| shear.lateral | Across the width of the beam the legs of the links must not be too far apart, or the middle of a wide beam is left without a leg. | asv_sv_prov | checked by reviewer, 2026-12-26 |
| shear.not_designed | The shear design uses the tension steel at this end. The bending design found none, so the shear is not designed until the bending design is resolved. | – | engine |
| shear.sv_prov | The links are set out at a practical spacing, rounded down from the spacing worked out. This check confirms that the rounded spacing can still be built. | asv, sv_calc, sv_max, sv | engine |
| shear.sv_prov_max | The spacing must also be small compared with the depth of the beam, so that every sloping crack meets a link. | – | checked by reviewer, 2026-12-26 |
| shear.sv_prov_strength | The spacing must be close enough for the links to carry the shear. | – | engine |
| shear.utilisation | This compares the link steel the shear needs with the link steel provided. | – | engine |
| shear.vc | Concrete carries part of the shear without any links. How much depends on the tension steel crossing the cracks, the depth of the beam and the concrete grade. Here the concrete can carry a stress of {value}, against a design shear stress of {v}. | rho, depth_factor, fcu_factor, v | checked by reviewer, 2026-12-26 |
| shear.vmax | However many links are provided, the concrete between the cracks can still crush. The code therefore caps the average shear stress. | – | checked by reviewer, 2026-12-26 |

## Beam, EC2

42 paragraphs, 27 with wording to VERIFY.

| Step | Text | Also speaks for | Source |
|---|---|---|---|
| analysis.M_hog | Over a support the beam hogs: the top is stretched, so this moment sets the top bars. The engine prints hogging as negative. The largest from all the load arrangements is {value}. | – | engine |
| analysis.M_sag | A sagging moment stretches the bottom of the beam, so it sets the bottom bars. The largest from all the load arrangements is {value}. | – | engine |
| analysis.R_max | This is the largest force the beam puts on the support under the design loads. Here it is {value}. | – | engine |
| analysis.R_min | A negative reaction means the beam tries to lift off this support under one of the load arrangements. Here the reaction is {value}. | – | engine |
| analysis.V_left | Shear is largest beside the supports, where the links are designed. At this end the largest from all the load arrangements is {value}. | V_right | engine |
| analysis.assumption.method | The beam is analysed as one continuous member over all its supports, so a load on one span also bends the spans beside it. The analysis is {value}: moments grow in proportion to the loads, and none are moved from the supports to the spans afterwards. | assumption.redistribution, assumption.stiffness, assumption.supports, assumption.top_bars | engine |
| analysis.load | Imposed load can come and go, so the spans are loaded in several arrangements and each section is designed for the worst of them. | – | VERIFY |
| analysis.quasi_permanent_ratio | Cracks are judged under the load that is on the beam most of the time, not under the full design load. Here that long-term load is {value} of the design load. | – | VERIFY |
| deflection.actual | A beam that is slender for its span sags too much in use. Comparing the span with the effective depth controls this without working out the deflection itself. The basic ratio depends on the concrete, the amount of tension steel and the support conditions, and is adjusted for the steel provided, the flange and long spans. | K, rho0, ac_ref, rho, rho2, basic, steel_factor, flange_factor, span_factor, allowable_uncapped, allowable | VERIFY |
| deflection.cantilever_long | This cantilever is long enough that comparing span and depth may not control its deflection. The deflection should be calculated. | – | VERIFY |
| detailing.as2_max | The upper limit on steel applies to the compression bars as well. | – | cl. 9.2.1.1 VERIFY |
| detailing.as2_prov | This section also needs bars on its compressed side. The bars chosen there must give at least the steel the design asks for. | bars2 | VERIFY |
| detailing.as_max | Too much steel in one section crowds the concrete and makes it hard to place, so the code sets an upper limit. | – | cl. 9.2.1.1 VERIFY |
| detailing.as_prov | The bars chosen must give at least the steel the design asks for: the larger of the steel for the moment and the code's minimum. The minimum rises with the tensile strength of the concrete, so that the bars can take over when the concrete first cracks. | fctm, as_min, as_design, bars | VERIFY |
| detailing.cover_bond | The concrete over a main bar must be thick enough to grip the bar without splitting, with an allowance for bars placed slightly out of position. | – | VERIFY |
| detailing.cover_durability | Cover and concrete quality protect the steel from rusting. The engine does not check them for the exposure. The engineer must confirm the cover for the exposure class. | – | VERIFY |
| detailing.cover_link | The links are the steel nearest the surface, so they need enough cover of their own, with the same allowance for position. | – | VERIFY |
| detailing.layer_gap | Where the bars stand in two layers, the gap between the layers must also let the concrete through. | – | cl. 8.2 VERIFY |
| detailing.spacing2_min | The compression bars also need enough clear space for the concrete to flow around them. | – | cl. 8.2 VERIFY |
| detailing.spacing_crack | Bars too far apart let wide cracks form between them. The harder the steel works under the long-term load, the closer the bars must be. | sigma_s, crack_spacing_max | VERIFY |
| detailing.spacing_min | The bars need enough clear space between them for the concrete to flow around them and grip them. | – | cl. 8.2 VERIFY |
| detailing.spacing_min_layer2 | The second layer of bars needs the same clear space between its bars as the first. | – | cl. 8.2 VERIFY |
| flexure.As | The moment is carried by compression in the concrete on one side and tension in the bars on the other, a lever arm apart. Dividing the moment by the lever arm gives the pull in the bars, and the design strength of the steel turns it into an area. Here a moment of {M} needs {value} of tension steel. | M, fyd, fcd, b, K_prime, K, compression_steel, z_calc, z, x, Mf, neutral_axis, MRf | VERIFY |
| flexure.As2 | The moment is more than the concrete can balance on its own, so bars are added on the compressed side to share the compression. Here {value} of compression steel is needed. | d2_x_limit, d2_x, fsc | VERIFY |
| flexure.Kw | The flange carries part of the moment and the web the rest. This checks that the web can carry its part without compression steel. | – | VERIFY |
| flexure.nominal | No arrangement of the loads makes this span sag, so no bottom steel is needed for strength. The minimum steel is still provided. | – | engine |
| flexure.utilisation | This compares the tension steel the moment needs with the steel provided. | – | engine |
| geometry.bar_size | The effective depth depends on the bars, and the bars depend on the effective depth. This check confirms that the depth used belongs to the bars finally chosen. | – | engine |
| geometry.bf | The slab cast with the beam helps it carry sagging moments, so the beam acts as a flanged section. Only a limited width of slab on each side can be relied on, and never more than is really there. Here that width is {value}. | l0, beff | VERIFY |
| geometry.d | The effective depth is measured from the compressed face to the centre of the tension bars, not to the edge of the concrete. A larger effective depth needs less steel. Here it is {value}. | d2 | engine |
| loads.sum | Every load on the beam line is followed down to its supports, one source at a time. The reactions passed down must add up to at least the load applied; they may add up to more, because each support takes the larger of the continuous and the simply supported reaction. | source, gk, qk, reaction, assumption.supports, assumption.reactions, assumption.crossing | engine |
| shear.V | This is the shear force the beam must carry at this end. Here it is {value}, taken at the centre of the support, which is on the safe side of the face of the support where the code allows it to be checked. | – | VERIFY |
| shear.asw_s | Where links are designed they carry the whole shear, and a minimum amount is always provided in a beam. The need is expressed as link area for each unit length of beam. Here it is {value}. | fywd, rho_w_min, asw_s_min, asw_s_strength | VERIFY |
| shear.cot_theta | The flatter the struts, the more links each crack crosses and the fewer links are needed, but the harder the struts are squeezed. The engine uses the flattest strut the code allows that does not crush. Here the cotangent of the strut angle is {value}. | v_rd_max | VERIFY |
| shear.lateral | Across the width of the beam the legs of the links must not be too far apart, or the middle of a wide beam is left without a leg. | asw_s_prov | VERIFY |
| shear.not_designed | The shear design uses the tension steel at this end. The bending design found none, so the shear is not designed until the bending design is resolved. | – | engine |
| shear.s_prov | The links are set out at a practical spacing, rounded down from the spacing worked out. This check confirms that the rounded spacing can still be built. | asw, s_calc, sl_max, s | engine |
| shear.s_prov_max | The spacing must also be small compared with the depth of the beam, so that every sloping crack meets a link. | – | VERIFY |
| shear.s_prov_strength | The spacing must be close enough for the links to carry the shear. | – | engine |
| shear.utilisation | This compares the link steel the shear needs with the link steel provided. | – | engine |
| shear.v_rd_c | Concrete carries some shear without any links. How much depends on the tension steel crossing the cracks, the depth of the beam and the concrete grade. Here the concrete alone can carry {value}, against a design shear of {V}. | k, rho_l, c_rd_c, v_min, regime | VERIFY |
| shear.v_rd_max_45 | With links, the beam works like a truss: the links are the ties and the concrete between the cracks forms sloping struts. However many links are provided, the struts must not crush. | z, fcd, nu1 | VERIFY |

## Slab, BS8110

32 paragraphs, 8 with wording to VERIFY.

| Step | Text | Also speaks for | Source |
|---|---|---|---|
| analysis.M | This moment bends a strip of slab of unit width and sets the bars of that strip. A sagging moment needs its bars at the bottom, a hogging moment at the top. Here it is {value}. | – | engine |
| analysis.M_hog | Over a support the slab hogs: the top is stretched, so this moment sets the top bars. The engine prints hogging as negative. The largest from all the load arrangements is {value}. | – | engine |
| analysis.M_sag | A sagging moment stretches the bottom of the slab, so it sets the bottom bars. The largest from all the load arrangements is {value}. | – | engine |
| analysis.R_max | This is the largest force the strip of slab puts on the support under the design loads. Here it is {value}. | – | engine |
| analysis.R_min | A negative reaction means the slab tries to lift off this support under one of the load arrangements. Here the reaction is {value}. | – | engine |
| analysis.V | This is the shear the slab passes to its support along this edge. Here it is {value}. | – | engine |
| analysis.V_left | Shear is largest beside the supports, so the slab is checked there. At this end the largest from all the load arrangements is {value}. | V_right | engine |
| analysis.extent | The top bars over the beam must reach back until the top of the slab behind is no longer stretched. Here that is {value} from the centre of the beam. | – | engine |
| analysis.load | Imposed load can come and go, so the spans are loaded in several arrangements and each section is designed for the worst of them. | – | checked by reviewer, 2026-12-26 |
| analysis.method | This names where the bending moments come from. Where a slab meets the conditions listed for them, ready-made coefficients give its moments. Where it does not, the engine uses the method named here instead. | two_way, coefficients, redistribution, one_way, end, assumption.method, assumption.redistribution, assumption.stiffness, assumption.supports, assumption.constant_ei | engine |
| analysis.n | The design load is the dead load and the imposed load, each multiplied by its safety factor in the code. Here it is {value}. | sw, gk, qk | VERIFY |
| analysis.r_far | The load on the cantilever tries to lift the far edge of the slab behind it. That slab must be heavy enough to stay down. The check takes the slab behind at its lightest and the cantilever at its heaviest. A reaction below zero would mean uplift. | assumption, w_back, n_cantilever, m_root | engine |
| deflection.actual | A slab that is thin for its span sags too much in use. Comparing the span with the effective depth controls this without working out the deflection itself. The basic ratio for the support conditions is adjusted for the stress in the tension steel. | basic, span_factor, m_bd2, fs, mft, rho2, mfc, allowable | VERIFY |
| deflection.span_limit | The span/depth method covers cantilevers only up to a limiting span. Beyond it the deflection has to be calculated. | – | checked by reviewer, 2026-12-26 |
| detailing.as_max | Too much steel in one section crowds the concrete and makes it hard to place, so the code sets an upper limit. | – | docs/verification/bs8110-tables.md (cl. 3.12.6.1) |
| detailing.as_prov | The bars chosen must give at least the steel the design asks for: the larger of the steel for the moment and the code's minimum, which guards against a sudden failure when the concrete first cracks. | as_min, as_req, bars | checked by reviewer, 2026-12-26 |
| detailing.corner.as_prov | Where two edges meet, the corner of the slab tries to lift as the slab bends. Holding it down twists the slab there, so bars are needed at the top and at the bottom, in both directions. | corner.torsion, corner.bars, corner.extent | VERIFY |
| detailing.cover_bar | The concrete over a main bar must be at least as thick as the bar, so that it can grip the bar without splitting. | – | checked by reviewer, 2026-12-26 |
| detailing.distribution.as_prov | Bars are also needed across the main bars. They share the load between one strip of the slab and the next, and control the cracks that form as the concrete dries and cools. | distribution.as_min, distribution.as_req, distribution.bars | VERIFY |
| detailing.note | The cantilever pulls on the top of the slab behind it. The top bars across the beam are designed for the whole moment of the cantilever, and the slab behind is given no credit for the relief this brings to its own span. | – | engine |
| detailing.shared_top | The slabs on both sides of this beam need top steel over it. One set of bars serves both, so the larger need is provided. | – | engine |
| detailing.spacing_max | Bars too far apart let wide cracks form between them. The limit comes from the depth of the slab and, in thicker or more heavily reinforced slabs, from the grade of the steel as well. | – | docs/verification/bs8110-tables.md (cl. 3.12.11.2.7) |
| detailing.top.as_prov | The design takes this edge as free to turn, but the beam or wall under it holds it to some extent, so the top of the slab can crack along it. A smaller amount of top steel controls that. | top.as_min, top.as_req, top.bars, top.extent | VERIFY |
| flexure.As | The moment is carried by compression in the concrete on one side and tension in the bars on the other, a lever arm apart. Dividing the moment by the lever arm gives the pull in the bars, and the design strength of the steel turns it into an area. Here a moment of {M} needs {value} of tension steel. | M, fyd, b, K, compression_steel, z_calc, z, x, Mf, neutral_axis, beta_f | checked by reviewer, 2026-12-26 |
| flexure.no_compression_steel | A slab is too thin for bars on its compressed side to be practical, so the engine does not provide them. | – | engine |
| geometry.bar_size | The effective depth depends on the bars, and the bars depend on the effective depth. This check confirms that the bars finally chosen are no larger than the ones the depth was worked out for. | – | engine |
| geometry.d | The effective depth is measured from the compressed face to the centre of the tension bars, not to the edge of the concrete. A larger effective depth needs less steel. Here it is {value}. | – | engine |
| geometry.leff | The design takes the cantilever as starting inside its supporting beam, not at the face of the beam, so its span is a little longer than the part that can be seen. Here it is {value}. | – | VERIFY |
| loads.tip | A load along the free edge, such as a parapet, acts at the full length of the cantilever, so it bends the slab more than the same load placed near the support. Here it is {value}. | – | engine |
| shear.V | This is the shear a strip of slab of unit width must carry along this edge. Here it is {value}. | – | engine |
| shear.v_vc | A slab has no links, so the concrete must carry all of the shear on its own. How much it can carry depends on the tension steel, the depth of the slab and the concrete grade. | v, rho, depth_factor, fcu_factor, vc | VERIFY |
| shear.vmax | The code caps the average shear stress, whatever the reinforcement, so that the concrete does not crush. | – | VERIFY |

## Slab, EC2

33 paragraphs, 17 with wording to VERIFY.

| Step | Text | Also speaks for | Source |
|---|---|---|---|
| analysis.M | This moment bends a strip of slab of unit width and sets the bars of that strip. A sagging moment needs its bars at the bottom, a hogging moment at the top. Here it is {value}. | – | engine |
| analysis.M_hog | Over a support the slab hogs: the top is stretched, so this moment sets the top bars. The engine prints hogging as negative. The largest from all the load arrangements is {value}. | – | engine |
| analysis.M_sag | A sagging moment stretches the bottom of the slab, so it sets the bottom bars. The largest from all the load arrangements is {value}. | – | engine |
| analysis.R_max | This is the largest force the strip of slab puts on the support under the design loads. Here it is {value}. | – | engine |
| analysis.R_min | A negative reaction means the slab tries to lift off this support under one of the load arrangements. Here the reaction is {value}. | – | engine |
| analysis.V | This is the shear the slab passes to its support along this edge. Here it is {value}. | – | engine |
| analysis.V_left | Shear is largest beside the supports, so the slab is checked there. At this end the largest from all the load arrangements is {value}. | V_right | engine |
| analysis.extent | The top bars over the beam must reach back until the top of the slab behind is no longer stretched. Here that is {value} from the centre of the beam. | – | engine |
| analysis.load | Imposed load can come and go, so the spans are loaded in several arrangements and each section is designed for the worst of them. | – | VERIFY |
| analysis.method | This names where the bending moments come from. Where a slab meets the conditions listed for them, ready-made coefficients give its moments. Where it does not, the engine uses the method named here instead. | two_way, coefficients, redistribution, one_way, end, assumption.method, assumption.redistribution, assumption.stiffness, assumption.supports, assumption.constant_ei | engine |
| analysis.n | The design load is the dead load and the imposed load, each multiplied by its safety factor in the code. Here it is {value}. | sw, gk, qk | VERIFY |
| analysis.quasi_permanent_ratio | Cracks are judged under the load that is on the slab most of the time, not under the full design load. Here that long-term load is {value} of the design load. | – | VERIFY |
| analysis.r_far | The load on the cantilever tries to lift the far edge of the slab behind it. That slab must be heavy enough to stay down. The check takes the slab behind at its lightest and the cantilever at its heaviest. A reaction below zero would mean uplift. | assumption, w_back, n_cantilever, m_root | engine |
| deflection.actual | A slab that is thin for its span sags too much in use. Comparing the span with the effective depth controls this without working out the deflection itself. The basic ratio depends on the concrete, the amount of tension steel and the support conditions, and is adjusted for the steel provided and for long spans. | K, rho0, ac_ref, rho, rho2, basic, steel_factor, flange_factor, span_factor, allowable_uncapped, allowable | VERIFY |
| deflection.cantilever_long | This cantilever is long enough that comparing span and depth may not control its deflection. The deflection should be calculated. | – | VERIFY |
| detailing.as_max | Too much steel in one section crowds the concrete and makes it hard to place, so the code sets an upper limit. | – | cl. 9.2.1.1 VERIFY |
| detailing.as_prov | The bars chosen must give at least the steel the design asks for: the larger of the steel for the moment and the code's minimum. The minimum rises with the tensile strength of the concrete, so that the bars can take over when the concrete first cracks. | as_min, as_req, bars | VERIFY |
| detailing.corner.as_prov | Where two edges meet, the corner of the slab tries to lift as the slab bends. Holding it down twists the slab there, so bars are needed at the top and at the bottom, in both directions. | corner.torsion, corner.bars, corner.extent | VERIFY |
| detailing.cover_bond | The concrete over a main bar must be thick enough to grip the bar without splitting, with an allowance for bars placed slightly out of position. | – | VERIFY |
| detailing.cover_min | Every bar needs a least thickness of concrete over it, with an allowance for bars placed slightly out of position. | – | VERIFY |
| detailing.crack | Bars too far apart let wide cracks form between them. The harder the steel works under the long-term load, the closer the bars must be. | – | VERIFY |
| detailing.distribution.as_prov | Bars are also needed across the main bars. They share the load between one strip of the slab and the next, and control the cracks that form as the concrete dries and cools. | distribution.as_min, distribution.as_req, distribution.bars | VERIFY |
| detailing.note | The cantilever pulls on the top of the slab behind it. The top bars across the beam are designed for the whole moment of the cantilever, and the slab behind is given no credit for the relief this brings to its own span. | – | engine |
| detailing.shared_top | The slabs on both sides of this beam need top steel over it. One set of bars serves both, so the larger need is provided. | – | engine |
| detailing.spacing_max | Bars too far apart let wide cracks form between them. The limit comes from the thickness of the slab. | – | VERIFY |
| detailing.top.as_prov | The design takes this edge as free to turn, but the beam or wall under it holds it to some extent, so the top of the slab can crack along it. A smaller amount of top steel controls that. | top.as_min, top.as_req, top.bars, top.extent | VERIFY |
| flexure.As | The moment is carried by compression in the concrete on one side and tension in the bars on the other, a lever arm apart. Dividing the moment by the lever arm gives the pull in the bars, and the design strength of the steel turns it into an area. Here a moment of {M} needs {value} of tension steel. | M, fyd, fcd, b, K_prime, K, compression_steel, z_calc, z, x, Mf, neutral_axis, MRf | VERIFY |
| flexure.no_compression_steel | A slab is too thin for bars on its compressed side to be practical, so the engine does not provide them. | – | engine |
| geometry.bar_size | The effective depth depends on the bars, and the bars depend on the effective depth. This check confirms that the bars finally chosen are no larger than the ones the depth was worked out for. | – | engine |
| geometry.d | The effective depth is measured from the compressed face to the centre of the tension bars, not to the edge of the concrete. A larger effective depth needs less steel. Here it is {value}. | – | engine |
| geometry.leff | The design takes the cantilever as starting inside its supporting beam, not at the face of the beam, so its span is a little longer than the part that can be seen. Here it is {value}. | – | VERIFY |
| loads.tip | A load along the free edge, such as a parapet, acts at the full length of the cantilever, so it bends the slab more than the same load placed near the support. Here it is {value}. | – | engine |
| shear.VEd | A slab has no links, so the concrete must carry all of the shear on its own. How much it can carry depends on the tension steel, the depth of the slab and the concrete grade. | k, rho_l, c_rd_c, v_min, v_rd_c | VERIFY |

## Foundation, BS8110

29 paragraphs, 4 with wording to VERIFY.

| Step | Text | Also speaks for | Source |
|---|---|---|---|
| detailing.starters | The bars that start in the footing and carry on into the column must go deep enough for the concrete to grip them. A footing too thin for that has to be made thicker. | – | VERIFY |
| flexure.As | The moment is carried by compression in the concrete on one side and tension in the bars on the other, a lever arm apart. Dividing the moment by the lever arm gives the pull in the bars, and the design strength of the steel turns it into an area. Here a moment of {M} needs {value} of tension steel. | M, fyd, b, K, compression_steel, z_calc, z, x, Mf, neutral_axis, beta_f | checked by reviewer, 2026-12-26 |
| footing.M | The soil pushes up on the part of the footing that stands out beyond the column or wall and bends it like a cantilever turned upside down. This moment sets the bottom bars. Here it is {value}. | – | docs/verification/bs8110-tables.md (cl. 3.11.2.2) |
| footing.as_prov | The bars chosen must give at least the steel the design asks for: the larger of the steel for the moment and the code's minimum, which guards against a sudden failure when the concrete first cracks. | as_min, bars | checked by reviewer, 2026-12-26 |
| footing.d | The effective depth is measured from the compressed face to the centre of the tension bars, not to the edge of the concrete. A larger effective depth needs less steel. Here it is {value}. | lx | engine |
| footing.lc | Where the footing stands out far beyond the column, more of the bars are placed near the column, where the bending is greatest, and fewer outside. Here the bars are {value}. | – | docs/verification/bs8110-tables.md (cl. 3.11.3.2) |
| footing.shear | The shear is checked a little way out from the column or wall. Here that place lies outside the footing, so there is nothing to check. | – | engine |
| footing.top.M | Between the two columns the soil bends the footing the other way, so its top is stretched and needs bars. Here the moment is {value}. | – | engine |
| footing.utilisation | This compares the tension steel the moment needs with the steel provided. | – | engine |
| punching.v | The same cap on the shear stress applies on the line around the column that is used for the next check. | V | VERIFY |
| punching.v_face | The shear stress is highest right at the faces of the column, where the concrete could crush. The code caps it there. | veff_face | docs/verification/bs8110-tables.md (cl. 3.7.7.2, 3.7.6.4) |
| punching.v_vc | The column could push a block of concrete out through the bottom of the footing. The shear is therefore checked on a line drawn around the column, some distance from its faces, where the concrete must carry it without links. A moment in the column makes this shear uneven, and an allowance is made for it. | u, perimeter, veff, rho, depth_factor, fcu_factor, vc | docs/verification/bs8110-tables.md (cl. 3.7.7, 3.7.6) |
| shear.v | The code caps the average shear stress, whatever the reinforcement, so that the concrete does not crush. | V | VERIFY |
| shear.v_vc | A footing has no links, so the concrete must carry all of the shear on its own. This checks a straight cut across the whole footing, a little way from the column or wall. | rho, depth_factor, fcu_factor, vc | docs/verification/bs8110-tables.md (cl. 3.11.3.4) |
| sizing.min_width | A strip is made wider than its wall by a practical least amount on each side, so that it can be built and can spread the load. | – | engine |
| sizing.plan | The engine takes the smallest plan size, in practical steps, that keeps the pressure on the soil within its limits. A size given by the engineer is checked but not changed. | – | engine |
| sizing.q_max | The footing spreads the load of the building over the soil. The largest pressure under it must stay within what the soil can safely carry. The loads here are the real ones, without the safety factors used for the concrete; the moments from the columns keep theirs, which is on the safe side. | moments, w, P | VERIFY |
| sizing.q_min | If one side of the footing lifted off the soil, the rest would have to carry more. The smallest pressure must therefore not fall below zero. | – | engine |
| sizing.resultant | The footing is placed so that its middle lies under the combined force of the two columns, which makes the pressure on the soil as even as it can be. Here that point is {value} from the centre of the first column. | e | engine |
| sizing.soil_note | The allowable pressure comes from the soil investigation. The engine takes it as already allowing for ground water and for settlement, and it does not check settlement. The engineer must confirm both with the geotechnical report. | soil | engine |
| strap.M | Between the two columns the top of the strap is stretched. This moment sets its top bars. Here the largest is {value}. | – | engine |
| strap.R1 | The boundary column stands off the middle of its footing, so the soil under that footing must push up with more than the load of the column. Here it pushes with {value}. | – | engine |
| strap.V | This is the largest shear in the strap, taken from the face of the column. It sets the links. Here it is {value}. | strap_V | engine |
| strap.assumptions | The boundary column stands at the edge of its footing and would tip it over. The strap is a stiff beam that ties it to the footing of the next column and holds it level. The beam itself is taken as not resting on the soil. | geometry | engine |
| strap.bottom_bars | The bottom of the strap is stretched very little, so its bars may be set by something other than that moment: the bars needed to help the concrete in compression, the least steel of the code, or the bars that hold the links. The largest of these is provided. | M_sag | engine |
| strap.gap | The two footings must stand clear of each other. If they come too close, one combined footing is the better choice. | – | engine |
| strap.link_spacing_min | Links set too close together leave no room to place the concrete. | – | engine |
| strap.side_bars | A deep strap can crack along its sides, away from the main bars, so it needs small bars there as well. | – | docs/verification/bs8110-tables.md (cl. 3.12.11.2.6) |
| strap.stiffness | The strap must be stiff enough to make the two footings work together. The engine asks for it to be at least as deep as the boundary footing is thick. | – | engine |

## Foundation, EC2

27 paragraphs, 10 with wording to VERIFY.

| Step | Text | Also speaks for | Source |
|---|---|---|---|
| detailing.starters | The bars that start in the footing and carry on into the column must go deep enough for the concrete to grip them. A footing too thin for that has to be made thicker. | – | VERIFY |
| flexure.As | The moment is carried by compression in the concrete on one side and tension in the bars on the other, a lever arm apart. Dividing the moment by the lever arm gives the pull in the bars, and the design strength of the steel turns it into an area. Here a moment of {M} needs {value} of tension steel. | M, fyd, fcd, b, K_prime, K, compression_steel, z_calc, z, x, Mf, neutral_axis, MRf | VERIFY |
| footing.M | The soil pushes up on the part of the footing that stands out beyond the column or wall and bends it like a cantilever turned upside down. This moment sets the bottom bars. Here it is {value}. | – | VERIFY |
| footing.as_prov | The bars chosen must give at least the steel the design asks for: the larger of the steel for the moment and the code's minimum. The minimum rises with the tensile strength of the concrete, so that the bars can take over when the concrete first cracks. | as_min, bars | VERIFY |
| footing.d | The effective depth is measured from the compressed face to the centre of the tension bars, not to the edge of the concrete. A larger effective depth needs less steel. Here it is {value}. | lx | engine |
| footing.shear | The shear is checked a little way out from the column or wall. Here that place lies outside the footing, so there is nothing to check. | – | engine |
| footing.spacing_max | Bars too far apart let wide cracks form between them. The harder the steel works under the long-term load, the closer the bars must be. | quasi_permanent_ratio | VERIFY |
| footing.top.M | Between the two columns the soil bends the footing the other way, so its top is stretched and needs bars. Here the moment is {value}. | – | engine |
| footing.utilisation | This compares the tension steel the moment needs with the steel provided. | – | engine |
| punching.v_face | The shear stress is highest right at the faces of the column, where the concrete could crush. The code caps it there. | – | VERIFY |
| punching.v_rd | The column could push a block of concrete out through the bottom of the footing. The shear is therefore checked on a line drawn around the column, some distance from its faces, where the concrete must carry it without links. A moment in the column makes this shear uneven, and an allowance is made for it. The engine tries several such lines and prints the worst. | perimeter, v_ed | VERIFY |
| shear.v_ed | A footing has no links, so the concrete must carry all of the shear on its own. This checks a straight cut across the whole footing, a little way from the column or wall. | k, rho_l, c_rd_c, v_min, v_rd_c | VERIFY |
| sizing.min_width | A strip is made wider than its wall by a practical least amount on each side, so that it can be built and can spread the load. | – | engine |
| sizing.plan | The engine takes the smallest plan size, in practical steps, that keeps the pressure on the soil within its limits. A size given by the engineer is checked but not changed. | – | engine |
| sizing.q_max | The footing spreads the load of the building over the soil. The largest pressure under it must stay within what the soil can safely carry. The loads here are the real ones, without the safety factors used for the concrete; the moments from the columns keep theirs, which is on the safe side. | moments, w, P | VERIFY |
| sizing.q_min | If one side of the footing lifted off the soil, the rest would have to carry more. The smallest pressure must therefore not fall below zero. | – | engine |
| sizing.resultant | The footing is placed so that its middle lies under the combined force of the two columns, which makes the pressure on the soil as even as it can be. Here that point is {value} from the centre of the first column. | e | engine |
| sizing.soil_note | The allowable pressure comes from the soil investigation. The engine takes it as already allowing for ground water and for settlement, and it does not check settlement. The engineer must confirm both with the geotechnical report. | soil | engine |
| strap.M | Between the two columns the top of the strap is stretched. This moment sets its top bars. Here the largest is {value}. | – | engine |
| strap.R1 | The boundary column stands off the middle of its footing, so the soil under that footing must push up with more than the load of the column. Here it pushes with {value}. | – | engine |
| strap.V | This is the largest shear in the strap, taken from the face of the column. It sets the links. Here it is {value}. | strap_V | engine |
| strap.assumptions | The boundary column stands at the edge of its footing and would tip it over. The strap is a stiff beam that ties it to the footing of the next column and holds it level. The beam itself is taken as not resting on the soil. | geometry | engine |
| strap.bottom_bars | The bottom of the strap is stretched very little, so its bars may be set by something other than that moment: the bars needed to help the concrete in compression, the least steel of the code, or the bars that hold the links. The largest of these is provided. | M_sag | engine |
| strap.gap | The two footings must stand clear of each other. If they come too close, one combined footing is the better choice. | – | engine |
| strap.link_spacing_min | Links set too close together leave no room to place the concrete. | – | engine |
| strap.side_bars | A deep strap can crack along its sides, away from the main bars, so it needs small bars there as well. | – | VERIFY |
| strap.stiffness | The strap must be stiff enough to make the two footings work together. The engine asks for it to be at least as deep as the boundary footing is thick. | – | engine |

## Steps without a paragraph (their own text says it)

- `geometry.smaller_section`: which of two beam sizes the support is designed for
- `detailing.top_bars_not_used`: the engineer's top bars have no hogging to resist
- `detailing.x_not_used`: whose bar choice was used where two beams meet
- `detailing.corners`: corners of a simply supported panel are assumed free to lift
- `sizing.governing`: which wall's load governs a strip under several walls
- `sizing.refused`: why a footing could not be designed (its title is the reason)

## Not explained yet

- Columns and the column take-down (24d-3).
