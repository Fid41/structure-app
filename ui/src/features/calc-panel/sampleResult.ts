// Sample DesignResult for component tests and the dev page. Shaped like the engine's output
// (spec 05 step 1); the numbers are display strings only and are not used for engineering.
import type { CalcStep, DesignResult, SectionSummary } from "./types";

type StepInput = Omit<CalcStep, "decimals" | "check"> & {
  decimals?: number | null;
  check?: CalcStep["check"];
};

function step(input: StepInput): CalcStep {
  return { decimals: null, check: null, ...input };
}

const CLAUSE = "BS 8110-1:1997 + Amd 3 (2007)";

export const SAMPLE_STEPS: CalcStep[] = [
  step({
    id: "beam.B1.deflection.span1.actual",
    group: "deflection",
    title: "Actual span/effective depth",
    clause: `${CLAUSE} cl. 3.4.6.3`,
    formula: "L / d ≤ allowable",
    substituted: "11650 / 540",
    value: 21.574,
    unit: "-",
    decimals: 1,
    value_text: "21.57",
    unit_text: "",
    check: {
      limit: 21.52,
      comparator: "<=",
      status: "fail",
      limit_text: "21.52",
      relation_text: "21.57 > 21.52",
      utilisation: 1.0024,
      strength: true,
    },
  }),
  step({
    id: "beam.B1.analysis.assumption.method",
    group: "analysis",
    title: "Analysis method",
    clause: `${CLAUSE} cl. 3.2.1.2`,
    formula: "Linear elastic analysis, no moment redistribution",
    substituted: "",
    value: "linear elastic",
    unit: "-",
    value_text: "linear elastic",
    unit_text: "",
  }),
  step({
    id: "beam.B1.flexure.span1.K",
    group: "flexure",
    title: "Section capacity factor K",
    clause: `${CLAUSE} cl. 3.4.4.4`,
    formula: "K = M / (b d² fcu)",
    substituted: "K = 185 × 10⁶ / (300 × 540² × 30)",
    value: 0.07049,
    unit: "-",
    value_text: "0.070",
    unit_text: "",
    check: {
      limit: 0.156,
      comparator: "<=",
      status: "pass",
      limit_text: "0.156",
      relation_text: "0.070 ≤ 0.156",
      utilisation: 0.4519,
      strength: true,
    },
  }),
  step({
    id: "beam.B1.flexure.span1.z",
    group: "flexure",
    title: "Lever arm",
    clause: `${CLAUSE} cl. 3.4.4.4`,
    formula: "z = min(z, 0.95d)",
    substituted: "z = min(495.7, 0.95 × 540)",
    value: 495.66,
    unit: "mm",
    decimals: 1,
    value_text: "495.7",
    unit_text: "mm",
  }),
  step({
    id: "beam.B1.flexure.supportB.K",
    group: "flexure",
    title: "Section capacity factor K",
    clause: `${CLAUSE} cl. 3.4.4.4`,
    formula: "K = M / (b d² fcu)",
    substituted: "K = 148.8 × 10⁶ / (300 × 540² × 30)",
    value: 0.0567,
    unit: "-",
    value_text: "0.057",
    unit_text: "",
    check: {
      limit: 0.156,
      comparator: "<=",
      status: "pass",
      limit_text: "0.156",
      relation_text: "0.057 ≤ 0.156",
      utilisation: 0.3635,
      strength: true,
    },
  }),
  step({
    id: "beam.B1.shear.span1-left.v",
    group: "shear",
    title: "Design shear stress",
    clause: `${CLAUSE} cl. 3.4.5.2`,
    formula: "v = V / (bv d)",
    substituted: "v = 150 × 10³ / (300 × 540)",
    value: 0.9259,
    unit: "MPa",
    value_text: "0.93",
    unit_text: "N/mm²",
    check: {
      limit: 4.3818,
      comparator: "<=",
      status: "pass",
      limit_text: "4.38",
      relation_text: "0.93 ≤ 4.38 N/mm²",
      utilisation: 0.2113,
      strength: true,
    },
  }),
  step({
    id: "beam.B1.detailing.span1.bars",
    group: "detailing",
    title: "Tension bars",
    clause: `${CLAUSE} cl. 3.12.11.1`,
    formula: "one layer, one size",
    substituted: "",
    value: "3Y20",
    unit: "-",
    value_text: "3Y20",
    unit_text: "",
  }),
  step({
    id: "beam.B1.geometry.span1.d",
    group: "geometry",
    title: "Effective depth",
    clause: "Section geometry (definition of d and d')",
    formula: "d = h - c - φlink - φ/2",
    substituted: "d = 600 - 30 - 10 - 20 / 2",
    value: 550,
    unit: "mm",
    value_text: "550",
    unit_text: "mm",
  }),
];

export const SAMPLE_RESULT: DesignResult = {
  status: "fail",
  steps: SAMPLE_STEPS,
  suggestions: [
    {
      message: "Increase h to 625 mm (re-analysed with self-weight: M 190.2 kN·m)",
      field: "h_mm",
      proposed_value: 625,
      check_ids: ["beam.B1.deflection.span1.actual"],
    },
    {
      message: "Use 3Y25 tension bars",
      field: "tension_bars",
      proposed_value: "3Y25",
      check_ids: ["beam.B1.deflection.span1.actual"],
    },
  ],
  reinforcement: {},
  max_utilisation: 1.0024,
  max_utilisation_text: "1.00",
  governing_step_id: "beam.B1.deflection.span1.actual",
};

export const SAMPLE_PASSING_RESULT: DesignResult = {
  status: "pass",
  steps: SAMPLE_STEPS.filter((s) => s.check?.status !== "fail"),
  suggestions: [],
  reinforcement: {},
  max_utilisation: 0.4519,
  max_utilisation_text: "0.45",
  governing_step_id: "beam.B1.flexure.span1.K",
};

export const SAMPLE_SECTIONS: SectionSummary[] = [
  {
    location: "span1",
    kind: "sagging",
    design_value: 168.5,
    unit: "kN·m",
    d_mm: 540,
    reinforcement: "3Y20",
    status: "fail",
  },
  {
    location: "span2",
    kind: "sagging",
    design_value: 11.8,
    unit: "kN·m",
    d_mm: 542,
    reinforcement: "2Y16",
    status: "pass",
  },
  {
    location: "supportB",
    kind: "hogging",
    design_value: 148.8,
    unit: "kN·m",
    d_mm: 540,
    reinforcement: "3Y20",
    status: "pass",
  },
  {
    location: "span1-left",
    kind: "shear",
    design_value: 150,
    unit: "kN",
    d_mm: 540,
    reinforcement: "φ10 2 legs @ 300",
    status: "pass",
  },
  {
    location: "span1-right",
    kind: "shear",
    design_value: 210,
    unit: "kN",
    d_mm: 540,
    reinforcement: "",
    status: "fail",
  },
];
