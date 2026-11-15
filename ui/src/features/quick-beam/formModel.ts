import type { components } from "../../api/generated/schema";

export type QuickBeamRequest = components["schemas"]["QuickBeamRequest"];
export type QuickBeamResponse = components["schemas"]["QuickBeamResponse"];
export type SupportType = components["schemas"]["SupportType"];
export type DesignCode = QuickBeamRequest["code"];
export type BsEdition = components["schemas"]["BS8110Edition"];
export type NationalAnnex = components["schemas"]["EC2NationalAnnex"];
/** BS 8110 edition or EC2 National Annex, by design code. */
export type Edition = BsEdition | NationalAnnex;
export type CombinationRule = components["schemas"]["CombinationRule"];
export type Exposure = NonNullable<QuickBeamRequest["exposure"]>;
export type BarMark = QuickBeamRequest["bar_mark"];
type Suggestion = components["schemas"]["SuggestionModel"];

/** A number field: null while empty. Values are sent to the engine exactly as entered. */
type Num = number | null;

export interface SpanRow {
  length_m: Num;
  dead_kN_per_m: Num;
  imposed_kN_per_m: Num;
}

export interface PointLoadRow {
  /** 0-based span index. */
  span_index: number;
  position_m: Num;
  dead_kN: Num;
  imposed_kN: Num;
}

/** Form fields that hold one number. */
export const NUMBER_FIELDS = [
  "b_mm",
  "h_mm",
  "bf_mm",
  "hf_mm",
  "fcu_MPa",
  "fy_MPa",
  "fyv_MPa",
  "fck_MPa",
  "fyk_MPa",
  "fywk_MPa",
  "delta_c_dev_mm",
  "cover_mm",
  "link_diameter_mm",
  "link_legs",
  "aggregate_mm",
  "main_bar_diameter_mm",
  "min_main_bar_mm",
  "unit_weight_kN_per_m3",
] as const;
export type NumberField = (typeof NUMBER_FIELDS)[number];

export interface QuickBeamFormValues extends Record<NumberField, Num> {
  element_id: string;
  code: DesignCode;
  edition: Edition;
  /** EC2 only. */
  combination_rule: CombinationRule;
  /** BS 8110 only. */
  exposure: Exposure;
  /** EC2 only: the beam supports partitions liable to be damaged (span/depth 7/L). */
  supports_brittle_partitions: boolean;
  bar_mark: BarMark;
  spans: SpanRow[];
  /** One more than spans. */
  supports: SupportType[];
  flanged: boolean;
  flange_kind: "T" | "L";
  point_loads: PointLoadRow[];
  include_self_weight: boolean;
  /** Engineer's tension bars per section ("span1" → "3Y25"); a missing or empty entry is Auto. */
  tension_bars: Record<string, string>;
}

export const DESIGN_CODES: readonly { value: DesignCode; label: string }[] = [
  { value: "BS8110", label: "BS 8110" },
  { value: "EC2", label: "EC2 (EN 1992-1-1)" },
];
/** Edition (BS 8110) or National Annex (EC2) choices; the first is the code's default. */
export const EDITIONS: Readonly<Record<DesignCode, readonly Edition[]>> = {
  BS8110: ["1997 + Amd 3 (2007)", "1997 original"],
  EC2: ["UK NA", "Recommended (CEN)"],
};
export const COMBINATION_RULES: readonly CombinationRule[] = ["6.10", "6.10a/b"];
export const BAR_MARKS: readonly BarMark[] = ["Y", "H", "T"];
export const EXPOSURES: readonly Exposure[] = [
  "mild",
  "moderate",
  "severe",
  "very_severe",
  "most_severe",
];
export const SUPPORT_TYPES: readonly SupportType[] = ["pinned", "fixed", "free"];

const MATERIAL_DEFAULTS = {
  code: "BS8110",
  edition: "1997 + Amd 3 (2007)",
  combination_rule: "6.10",
  exposure: "mild",
  supports_brittle_partitions: true,
  bar_mark: "Y",
  fcu_MPa: 30,
  fy_MPa: 460,
  fyv_MPa: 460,
  fck_MPa: 30,
  fyk_MPa: 500,
  fywk_MPa: 500,
  delta_c_dev_mm: 10,
  cover_mm: 30,
  link_diameter_mm: 10,
  link_legs: 2,
  aggregate_mm: 20,
  main_bar_diameter_mm: 20,
  min_main_bar_mm: 12,
} as const;

/** Starting form: one empty span, typical material inputs, self-weight on. */
export function initialValues(): QuickBeamFormValues {
  return {
    ...MATERIAL_DEFAULTS,
    element_id: "B1",
    spans: [{ length_m: null, dead_kN_per_m: null, imposed_kN_per_m: null }],
    supports: ["pinned", "pinned"],
    b_mm: null,
    h_mm: null,
    flanged: false,
    flange_kind: "T",
    bf_mm: null,
    hf_mm: null,
    point_loads: [],
    include_self_weight: true,
    unit_weight_kN_per_m3: null,
    tension_bars: {},
  };
}

/** Switch the design code; the edition goes to the new code's default. Material values of
 * both codes are kept, so switching back restores them. */
export function withCode(values: QuickBeamFormValues, code: DesignCode): QuickBeamFormValues {
  if (code === values.code) return values;
  return { ...values, code, edition: EDITIONS[code][0] ?? values.edition };
}

/** "Load example": the founder's three-moment reference beam (spans 6/4/6 m, pinned,
 * gk 25, qk 10 kN/m on every span, self-weight off) in `code` (default edition). */
export function exampleValues(code: DesignCode = "BS8110"): QuickBeamFormValues {
  const span = (length_m: number): SpanRow => ({
    length_m,
    dead_kN_per_m: 25,
    imposed_kN_per_m: 10,
  });
  return {
    ...withCode(initialValues(), code),
    spans: [span(6), span(4), span(6)],
    supports: ["pinned", "pinned", "pinned", "pinned"],
    b_mm: 300,
    h_mm: 600,
    include_self_weight: false,
  };
}

/** Add a span on the right, with a pinned support at its far end. */
export function addSpan(values: QuickBeamFormValues): QuickBeamFormValues {
  return {
    ...values,
    spans: [...values.spans, { length_m: null, dead_kN_per_m: null, imposed_kN_per_m: null }],
    supports: [...values.supports, "pinned"],
  };
}

/** Remove span `index` and the support at its right end; point loads on it go too. */
export function removeSpan(values: QuickBeamFormValues, index: number): QuickBeamFormValues {
  if (values.spans.length <= 1) return values;
  return {
    ...values,
    spans: values.spans.filter((_, i) => i !== index),
    supports: values.supports.filter((_, i) => i !== index + 1),
    point_loads: values.point_loads
      .filter((p) => p.span_index !== index)
      .map((p) => (p.span_index > index ? { ...p, span_index: p.span_index - 1 } : p)),
  };
}

export type RequestResult =
  { ok: true; request: QuickBeamRequest } | { ok: false; missing: string[] };

/** Build the engine request. Only checks that required numbers are filled in; the engine
 * validates everything else and reports it. No unit conversion here: the request takes the
 * same units as the form. */
export function toRequest(values: QuickBeamFormValues): RequestResult {
  const missing: string[] = [];
  const need = (value: Num, label: string): number => {
    if (value === null) missing.push(label);
    return value ?? 0;
  };
  const optional = (value: Num): number => value ?? 0;

  const spans = values.spans.map((s, i) => ({
    length: need(s.length_m, `Span ${i + 1} length`),
    dead: optional(s.dead_kN_per_m),
    imposed: optional(s.imposed_kN_per_m),
  }));
  const materials: Partial<QuickBeamRequest> =
    values.code === "EC2"
      ? {
          combination_rule: values.combination_rule,
          fck_MPa: need(values.fck_MPa, "fck"),
          fyk_MPa: need(values.fyk_MPa, "fyk"),
          fywk_MPa: need(values.fywk_MPa, "fywk"),
          delta_c_dev_mm: need(values.delta_c_dev_mm, "Δcdev"),
          supports_brittle_partitions: values.supports_brittle_partitions,
        }
      : {
          fcu_MPa: need(values.fcu_MPa, "fcu"),
          fy_MPa: need(values.fy_MPa, "fy"),
          fyv_MPa: need(values.fyv_MPa, "fyv"),
          exposure: values.exposure,
        };
  const request: QuickBeamRequest = {
    element_id: values.element_id,
    code: values.code,
    edition: values.edition,
    bar_mark: values.bar_mark,
    ...materials,
    spans_m: spans.map((s) => s.length),
    supports: values.supports,
    b_mm: need(values.b_mm, "b"),
    h_mm: need(values.h_mm, "h"),
    flange: values.flanged
      ? {
          bf_mm: need(values.bf_mm, "Flange bf"),
          hf_mm: need(values.hf_mm, "Flange hf"),
          kind: values.flange_kind,
        }
      : null,
    cover_mm: need(values.cover_mm, "Cover"),
    link_diameter_mm: need(values.link_diameter_mm, "Link diameter"),
    link_legs: need(values.link_legs, "Link legs"),
    aggregate_mm: need(values.aggregate_mm, "Aggregate size"),
    main_bar_diameter_mm: need(values.main_bar_diameter_mm, "Assumed main bar"),
    min_main_bar_mm: need(values.min_main_bar_mm, "Smallest main bar"),
    dead_udl_kN_per_m: spans.map((s) => s.dead),
    imposed_udl_kN_per_m: spans.map((s) => s.imposed),
    point_loads: values.point_loads.map((p, i) => ({
      span_index: p.span_index,
      position_m: need(p.position_m, `Point load ${i + 1} position`),
      dead_kN: optional(p.dead_kN),
      imposed_kN: optional(p.imposed_kN),
    })),
    include_self_weight: values.include_self_weight,
    concrete_unit_weight_kN_per_m3: values.include_self_weight
      ? values.unit_weight_kN_per_m3
      : null,
    tension_bars: Object.fromEntries(
      Object.entries(values.tension_bars)
        .map(([location, label]) => [location, label.trim()])
        .filter(([, label]) => label !== ""),
    ),
  };
  return missing.length > 0 ? { ok: false, missing } : { ok: true, request };
}

const TENSION_BARS_PREFIX = "tension_bars.";

/** Number fields whose name is also the request field name (the engine names suggestion
 * fields after the request). */
const SUGGESTIBLE_FIELDS: readonly NumberField[] = NUMBER_FIELDS.filter(
  (f) => f !== "bf_mm" && f !== "hf_mm" && f !== "unit_weight_kN_per_m3" && f !== "delta_c_dev_mm",
);

/** The form field a suggestion fills, or null when the form has no such field. */
export function suggestionField(suggestion: Suggestion): string | null {
  const { field } = suggestion;
  if (field.startsWith(TENSION_BARS_PREFIX) && field.length > TENSION_BARS_PREFIX.length) {
    return field;
  }
  return (SUGGESTIBLE_FIELDS as readonly string[]).includes(field) ? field : null;
}

/** Fill the suggestion's field with its proposed value. Returns null when the form has no
 * field for it or the value has the wrong type. Never runs the design. */
export function applySuggestion(
  values: QuickBeamFormValues,
  suggestion: Suggestion,
): QuickBeamFormValues | null {
  const field = suggestionField(suggestion);
  const value = suggestion.proposed_value;
  if (field === null) return null;
  if (field.startsWith(TENSION_BARS_PREFIX)) {
    const location = field.slice(TENSION_BARS_PREFIX.length);
    return { ...values, tension_bars: { ...values.tension_bars, [location]: String(value) } };
  }
  if (typeof value !== "number") return null;
  return { ...values, [field]: value };
}
