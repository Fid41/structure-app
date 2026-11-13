import { describe, expect, it } from "vitest";
import { groupSteps, stepLocation } from "./grouping";
import { checkText, resultText, stepText } from "./plainText";
import { SAMPLE_RESULT, SAMPLE_STEPS } from "./sampleResult";
import type { CalcStep } from "./types";

function byId(id: string): CalcStep {
  const found = SAMPLE_STEPS.find((s) => s.id === id);
  if (!found) throw new Error(id);
  return found;
}

describe("stepText", () => {
  it("writes a checked step as hand-calc lines from the engine's display strings", () => {
    expect(stepText(byId("beam.B1.flexure.span1.K"))).toBe(
      [
        "Section capacity factor K (BS 8110-1:1997 + Amd 3 (2007) cl. 3.4.4.4)",
        "  K = M / (b d² fcu)",
        "  K = 185 × 10⁶ / (300 × 540² × 30)",
        "  = 0.070   0.070 ≤ 0.156 ✓",
      ].join("\n"),
    );
  });

  it("shows the unit text and N/mm² as sent, not the raw value", () => {
    const text = stepText(byId("beam.B1.shear.span1-left.v"));
    expect(text).toContain("= 0.93 N/mm²   0.93 ≤ 4.38 N/mm² ✓");
    expect(text).not.toContain("0.9259");
  });

  it("shows a failure with the relation that holds and leaves out empty lines", () => {
    expect(checkText(byId("beam.B1.deflection.span1.actual"))).toBe("21.57 > 21.52 ✗");
    expect(stepText(byId("beam.B1.detailing.span1.bars"))).toBe(
      "Tension bars (BS 8110-1:1997 + Amd 3 (2007) cl. 3.12.11.1)\n  one layer, one size\n  = 3Y20",
    );
  });

  it("has no check text for an info step", () => {
    expect(checkText(byId("beam.B1.analysis.assumption.method"))).toBe("");
  });
});

describe("resultText", () => {
  it("starts with the header and lists every step under its group in panel order", () => {
    const text = resultText("B1", "BS 8110", SAMPLE_RESULT);
    expect(text.startsWith("B1 · BS 8110 · ✗ Fail")).toBe(true);
    const headings = [...text.matchAll(/^== (\w+) ==$/gm)].map((m) => m[1]);
    expect(headings).toEqual([
      "Geometry",
      "Analysis",
      "Flexure",
      "Shear",
      "Deflection",
      "Detailing",
    ]);
    for (const step of SAMPLE_STEPS) expect(text).toContain(step.title);
  });
});

describe("grouping", () => {
  it("orders Geometry, Analysis, Flexure, Shear, Deflection, Detailing", () => {
    expect(groupSteps(SAMPLE_STEPS).map((g) => g.name)).toEqual([
      "geometry",
      "analysis",
      "flexure",
      "shear",
      "deflection",
      "detailing",
    ]);
  });

  it("reads the section from the step id", () => {
    expect(stepLocation(byId("beam.B1.flexure.span1.K"))).toBe("Span 1");
    expect(stepLocation(byId("beam.B1.flexure.supportB.K"))).toBe("Support B");
    expect(stepLocation(byId("beam.B1.shear.span1-left.v"))).toBe("Span 1, left end");
    expect(stepLocation(byId("beam.B1.analysis.assumption.method"))).toBe("Assumptions");
  });
});
