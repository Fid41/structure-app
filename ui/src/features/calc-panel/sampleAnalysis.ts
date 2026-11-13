// Sample AnalysisSummary for component tests and the dev page: two 4 m spans (symmetric),
// shaped like the engine's quick beam output. Display data only; not used for engineering.
import type { AnalysisSummary } from "./types";

type Span = AnalysisSummary["spans"][number];

const CASES = { moment_max_case: "all spans", moment_min_case: "alternate" };

const SPAN_1: Span = {
  span_index: 0,
  length_m: 4,
  x_start_m: 0,
  x_m: [0, 1, 2, 3, 4],
  moment_max_kNm: [0, 35, 40, 15, -40],
  moment_min_kNm: [0, 25, 20, -5, -60],
  shear_max_kN: [45, 25, 5, -15, -55],
  shear_min_kN: [35, 15, -5, -35, -75],
  critical_points: [{ x_m: 1.5, moment_max_kNm: 42.2, moment_min_kNm: 24, ...CASES }],
  moment_plot: [
    { x_m: 0, moment_max_kNm: 0, moment_min_kNm: 0 },
    { x_m: 1, moment_max_kNm: 35, moment_min_kNm: 25 },
    { x_m: 1.5, moment_max_kNm: 42.2, moment_min_kNm: 24 },
    { x_m: 2, moment_max_kNm: 40, moment_min_kNm: 20 },
    { x_m: 3, moment_max_kNm: 15, moment_min_kNm: -5 },
    { x_m: 4, moment_max_kNm: -40, moment_min_kNm: -60 },
  ],
  shear_plot: [
    { x_m: 0, shear_max_kN: 45, shear_min_kN: 35 },
    { x_m: 1, shear_max_kN: 25, shear_min_kN: 15 },
    { x_m: 2, shear_max_kN: 5, shear_min_kN: -5 },
    { x_m: 3, shear_max_kN: -15, shear_min_kN: -35 },
    { x_m: 4, shear_max_kN: -55, shear_min_kN: -75 },
  ],
};

const SPAN_2: Span = {
  span_index: 1,
  length_m: 4,
  x_start_m: 4,
  x_m: [0, 1, 2, 3, 4],
  moment_max_kNm: [-40, 15, 40, 35, 0],
  moment_min_kNm: [-60, -5, 20, 25, 0],
  shear_max_kN: [75, 35, 5, -15, -35],
  shear_min_kN: [55, 15, -5, -25, -45],
  critical_points: [{ x_m: 2.5, moment_max_kNm: 42.2, moment_min_kNm: 24, ...CASES }],
  moment_plot: [
    { x_m: 4, moment_max_kNm: -40, moment_min_kNm: -60 },
    { x_m: 5, moment_max_kNm: 15, moment_min_kNm: -5 },
    { x_m: 6, moment_max_kNm: 40, moment_min_kNm: 20 },
    { x_m: 6.5, moment_max_kNm: 42.2, moment_min_kNm: 24 },
    { x_m: 7, moment_max_kNm: 35, moment_min_kNm: 25 },
    { x_m: 8, moment_max_kNm: 0, moment_min_kNm: 0 },
  ],
  shear_plot: [
    { x_m: 4, shear_max_kN: 75, shear_min_kN: 55 },
    { x_m: 5, shear_max_kN: 35, shear_min_kN: 15 },
    { x_m: 6, shear_max_kN: 5, shear_min_kN: -5 },
    { x_m: 7, shear_max_kN: -15, shear_min_kN: -25 },
    { x_m: 8, shear_max_kN: -35, shear_min_kN: -45 },
  ],
};

const REACTION_CASES = { force_max_case: "all spans", force_min_case: "alternate" };

export const SAMPLE_ANALYSIS: AnalysisSummary = {
  arrangements: ["all spans", "alternate"],
  spans: [SPAN_1, SPAN_2],
  reactions: [
    { support: "A", force_max_kN: 45, force_min_kN: 35, ...REACTION_CASES },
    { support: "B", force_max_kN: 150, force_min_kN: 110, ...REACTION_CASES },
    { support: "C", force_max_kN: 45, force_min_kN: 35, ...REACTION_CASES },
  ],
  peaks: [
    {
      kind: "moment",
      location: "span1",
      x_m: 1.5,
      value: 42.2,
      unit: "kN·m",
      label: "42.2 kN·m @ 1.50 m",
    },
    {
      kind: "moment",
      location: "span2",
      x_m: 6.5,
      value: 42.2,
      unit: "kN·m",
      label: "42.2 kN·m @ 6.50 m",
    },
    {
      kind: "moment",
      location: "supportB",
      x_m: 4,
      value: -60,
      unit: "kN·m",
      label: "-60.0 kN·m @ 4.00 m",
    },
    {
      kind: "shear",
      location: "supportA",
      x_m: 0,
      value: 45,
      unit: "kN",
      label: "45.0 kN @ 0.00 m",
    },
    {
      kind: "shear",
      location: "supportB",
      x_m: 4,
      value: -75,
      unit: "kN",
      label: "-75.0 kN @ 4.00 m",
    },
    {
      kind: "shear",
      location: "supportC",
      x_m: 8,
      value: -45,
      unit: "kN",
      label: "-45.0 kN @ 8.00 m",
    },
  ],
};
