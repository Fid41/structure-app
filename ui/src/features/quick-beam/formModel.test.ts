import { describe, expect, it } from "vitest";
import ec2Reference from "../../api/generated/fixtures/quick-beam-ec2-reference.json";
import {
  addSpan,
  applySuggestion,
  exampleValues,
  initialValues,
  removeSpan,
  suggestionField,
  toRequest,
  withCode,
  type QuickBeamFormValues,
} from "./formModel";

const suggestion = (field: string, proposed_value: number | string) => ({
  field,
  proposed_value,
  message: "m",
  check_ids: [],
});

describe("toRequest", () => {
  it("builds the reference beam request from Load example, units as entered", () => {
    const built = toRequest(exampleValues());
    expect(built).toEqual({
      ok: true,
      request: {
        element_id: "B1",
        code: "BS8110",
        edition: "1997 + Amd 3 (2007)",
        bar_mark: "Y",
        spans_m: [6, 4, 6],
        supports: ["pinned", "pinned", "pinned", "pinned"],
        b_mm: 300,
        h_mm: 600,
        flange: null,
        fcu_MPa: 30,
        fy_MPa: 460,
        fyv_MPa: 460,
        cover_mm: 30,
        link_diameter_mm: 10,
        link_legs: 2,
        aggregate_mm: 20,
        exposure: "mild",
        main_bar_diameter_mm: 20,
        min_main_bar_mm: 12,
        dead_udl_kN_per_m: [25, 25, 25],
        imposed_udl_kN_per_m: [10, 10, 10],
        point_loads: [],
        include_self_weight: false,
        concrete_unit_weight_kN_per_m3: null,
        tension_bars: {},
      },
    });
  });

  it("lists every empty required field and sends nothing", () => {
    const built = toRequest(initialValues());
    expect(built).toEqual({ ok: false, missing: ["Span 1 length", "b", "h"] });
  });

  it("treats an empty UDL as zero but an empty point load position as missing", () => {
    const values: QuickBeamFormValues = {
      ...exampleValues(),
      spans: [{ length_m: 5, dead_kN_per_m: null, imposed_kN_per_m: null }],
      supports: ["pinned", "pinned"],
      point_loads: [{ span_index: 0, position_m: null, dead_kN: 10, imposed_kN: null }],
    };
    expect(toRequest(values)).toEqual({ ok: false, missing: ["Point load 1 position"] });
    const placed = {
      ...values,
      point_loads: [{ span_index: 0, position_m: 2.5, dead_kN: 10, imposed_kN: null }],
    };
    const built = toRequest(placed);
    if (!built.ok) throw new Error("expected a request");
    expect(built.request.dead_udl_kN_per_m).toEqual([0]);
    expect(built.request.point_loads).toEqual([
      { span_index: 0, position_m: 2.5, dead_kN: 10, imposed_kN: 0 },
    ]);
  });

  it("sends the flange, the unit weight only with self-weight on, and non-empty bars", () => {
    const values: QuickBeamFormValues = {
      ...exampleValues(),
      flanged: true,
      bf_mm: 1200,
      hf_mm: 150,
      flange_kind: "L",
      include_self_weight: true,
      unit_weight_kN_per_m3: 25,
      tension_bars: { span1: " 3Y25 ", span2: "", supportB: "4Y16" },
    };
    const built = toRequest(values);
    if (!built.ok) throw new Error("expected a request");
    expect(built.request.flange).toEqual({ bf_mm: 1200, hf_mm: 150, kind: "L" });
    expect(built.request.concrete_unit_weight_kN_per_m3).toBe(25);
    expect(built.request.tension_bars).toEqual({ span1: "3Y25", supportB: "4Y16" });
    const off = toRequest({ ...values, include_self_weight: false });
    if (!off.ok) throw new Error("expected a request");
    expect(off.request.concrete_unit_weight_kN_per_m3).toBeNull();
  });
});

describe("spans", () => {
  it("adds a span with a pinned support at its far end", () => {
    const values = addSpan(initialValues());
    expect(values.spans).toHaveLength(2);
    expect(values.supports).toEqual(["pinned", "pinned", "pinned"]);
  });

  it("removes a span, its right support and its point loads; later loads shift left", () => {
    const values: QuickBeamFormValues = {
      ...exampleValues(),
      supports: ["fixed", "pinned", "free", "pinned"],
      point_loads: [
        { span_index: 1, position_m: 1, dead_kN: 1, imposed_kN: 0 },
        { span_index: 2, position_m: 2, dead_kN: 2, imposed_kN: 0 },
      ],
    };
    const removed = removeSpan(values, 1);
    expect(removed.spans.map((s) => s.length_m)).toEqual([6, 6]);
    expect(removed.supports).toEqual(["fixed", "pinned", "pinned"]);
    expect(removed.point_loads).toEqual([
      { span_index: 1, position_m: 2, dead_kN: 2, imposed_kN: 0 },
    ]);
  });

  it("keeps the last span", () => {
    const values = initialValues();
    expect(removeSpan(values, 0)).toBe(values);
  });
});

describe("suggestions", () => {
  it("fill the request-named number fields", () => {
    const values = exampleValues();
    expect(applySuggestion(values, suggestion("h_mm", 675))?.h_mm).toBe(675);
    expect(applySuggestion(values, suggestion("b_mm", 350))?.b_mm).toBe(350);
    expect(applySuggestion(values, suggestion("fcu_MPa", 40))?.fcu_MPa).toBe(40);
    expect(applySuggestion(values, suggestion("link_legs", 3))?.link_legs).toBe(3);
  });

  it("fill the tension bars of the named section", () => {
    const values = { ...exampleValues(), tension_bars: { supportB: "4Y16" } };
    const filled = applySuggestion(values, suggestion("tension_bars.span1", "3Y20"));
    expect(filled?.tension_bars).toEqual({ supportB: "4Y16", span1: "3Y20" });
    expect(suggestionField(suggestion("tension_bars.span1", "3Y20"))).toBe("tension_bars.span1");
  });

  it("return null for a field the form does not have or a value of the wrong type", () => {
    const values = exampleValues();
    expect(applySuggestion(values, suggestion("links.legs", 3))).toBeNull();
    expect(applySuggestion(values, suggestion("tension_bars", "3Y20"))).toBeNull();
    expect(applySuggestion(values, suggestion("unit_weight_kN_per_m3", 25))).toBeNull();
    expect(applySuggestion(values, suggestion("h_mm", "675"))).toBeNull();
  });
});

describe("design code", () => {
  it("EC2 Load example sends the EC2 reference request (recorded engine fixture)", () => {
    expect(toRequest(exampleValues("EC2"))).toEqual({ ok: true, request: ec2Reference.request });
  });

  it("sends only the fields of the chosen code", () => {
    const bs = toRequest(exampleValues());
    const ec2 = toRequest(exampleValues("EC2"));
    if (!bs.ok || !ec2.ok) throw new Error("request not built");
    for (const name of ["fck_MPa", "fyk_MPa", "fywk_MPa", "delta_c_dev_mm", "combination_rule"]) {
      expect(bs.request).not.toHaveProperty(name);
      expect(ec2.request).toHaveProperty(name);
    }
    for (const name of ["fcu_MPa", "fy_MPa", "fyv_MPa", "exposure"]) {
      expect(ec2.request).not.toHaveProperty(name);
      expect(bs.request).toHaveProperty(name);
    }
  });

  it("switching code sets that code's default edition and keeps both codes' values", () => {
    const bs = { ...exampleValues(), fcu_MPa: 35, edition: "1997 original" as const };
    const ec2 = withCode(bs, "EC2");
    expect(ec2.code).toBe("EC2");
    expect(ec2.edition).toBe("UK NA");
    const back = withCode({ ...ec2, fck_MPa: 40 }, "BS8110");
    expect(back.edition).toBe("1997 + Amd 3 (2007)");
    expect(back.fcu_MPa).toBe(35);
    expect(back.fck_MPa).toBe(40);
    expect(withCode(bs, "BS8110")).toBe(bs);
  });

  it("lists the empty EC2 material fields", () => {
    const values = { ...exampleValues("EC2"), fck_MPa: null, delta_c_dev_mm: null };
    expect(toRequest(values)).toEqual({ ok: false, missing: ["fck", "Δcdev"] });
  });

  it("sends the bar mark, combination rule and partitions setting", () => {
    const values = {
      ...exampleValues("EC2"),
      bar_mark: "H" as const,
      combination_rule: "6.10a/b" as const,
      supports_brittle_partitions: false,
    };
    const built = toRequest(values);
    expect(built.ok && built.request).toMatchObject({
      bar_mark: "H",
      combination_rule: "6.10a/b",
      supports_brittle_partitions: false,
    });
  });

  it("EC2 grade suggestions fill fck; Δcdev is never a suggestion field", () => {
    const values = exampleValues("EC2");
    expect(applySuggestion(values, suggestion("fck_MPa", 35))?.fck_MPa).toBe(35);
    expect(applySuggestion(values, suggestion("delta_c_dev_mm", 15))).toBeNull();
  });
});
