import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import { BeamDiagrams } from "./BeamDiagrams";
import { CalcPanel } from "./CalcPanel";
import { SAMPLE_ANALYSIS } from "./sampleAnalysis";
import { SAMPLE_RESULT } from "./sampleResult";

function diagram(name: RegExp): SVGSVGElement {
  const svg = screen.getByRole("img", { name });
  if (!(svg instanceof SVGSVGElement)) throw new Error("not an svg");
  return svg;
}

function baseline(svg: SVGSVGElement): number {
  return Number(svg.getAttribute("data-baseline"));
}

/** Polygon points as [x, y] pairs; the first and last are on the beam line. */
function points(polygon: Element): [number, number][] {
  return (polygon.getAttribute("points") ?? "")
    .split(" ")
    .map((pair) => pair.split(",").map(Number) as [number, number]);
}

function labelY(svg: SVGSVGElement, text: string): number {
  const label = svg.querySelector(`text[data-label="${text}"]`);
  if (!label) throw new Error(`label ${text} missing`);
  return Number(label.getAttribute("y"));
}

describe("BeamDiagrams", () => {
  it("labels every peak with the engine's text, exactly", () => {
    render(<BeamDiagrams analysis={SAMPLE_ANALYSIS} />);
    const bmd = diagram(/^Bending moment/);
    const sfd = diagram(/^Shear force/);
    const shown = (svg: SVGSVGElement) =>
      [...svg.querySelectorAll("text[data-label]")].map((t) => t.getAttribute("data-label"));
    expect(shown(bmd)).toEqual(["42.2 kN·m @ 1.50 m", "42.2 kN·m @ 6.50 m", "-60.0 kN·m @ 4.00 m"]);
    expect(shown(sfd)).toEqual(["45.0 kN @ 0.00 m", "-75.0 kN @ 4.00 m", "-45.0 kN @ 8.00 m"]);
    expect(bmd).toHaveAccessibleName(
      "Bending moment envelope (kN·m), sagging below: 42.2 kN·m @ 1.50 m; 42.2 kN·m @ 6.50 m; -60.0 kN·m @ 4.00 m",
    );
    expect(within(bmd as unknown as HTMLElement).getByText("@ 1.50 m")).toBeInTheDocument();
  });

  it("draws sagging below the beam line and hogging above (tension side)", () => {
    render(<BeamDiagrams analysis={SAMPLE_ANALYSIS} />);
    const bmd = diagram(/^Bending moment/);
    const base = baseline(bmd);
    const [maxSpan1, minSpan1] = bmd.querySelectorAll("polygon");
    if (!maxSpan1 || !minSpan1) throw new Error("polygons missing");
    expect(maxSpan1).toHaveAttribute("data-series", "max");
    // Span 1 max: 0, 35, 42.2, 40, 15, -40 kN·m (plus the two beam-line corners).
    const ys = points(maxSpan1).map(([, y]) => y);
    expect(ys).toHaveLength(6 + 2); // span 1 moment_plot has 6 points
    expect(ys[3]).toBeGreaterThan(base); // 42.2 sagging → below
    expect(ys[6]).toBeLessThan(base); // -40 hogging → above
    expect(labelY(bmd, "42.2 kN·m @ 1.50 m")).toBeGreaterThan(base);
    expect(labelY(bmd, "-60.0 kN·m @ 4.00 m")).toBeLessThan(base);
    // The largest value reaches the full amplitude: -60 sits furthest from the line.
    const minYs = points(minSpan1).map(([, y]) => y);
    expect(Math.min(...minYs)).toBeLessThan(Math.min(...ys));
  });

  it("draws positive shear above the line and negative below", () => {
    render(<BeamDiagrams analysis={SAMPLE_ANALYSIS} />);
    const sfd = diagram(/^Shear force/);
    const base = baseline(sfd);
    const maxSpan1 = sfd.querySelector('polygon[data-series="max"]');
    if (!maxSpan1) throw new Error("polygon missing");
    const ys = points(maxSpan1).map(([, y]) => y);
    expect(ys[1]).toBeLessThan(base); // +45 kN at A → above
    expect(ys[5]).toBeGreaterThan(base); // -55 kN at B → below
    expect(labelY(sfd, "45.0 kN @ 0.00 m")).toBeLessThan(base);
    expect(labelY(sfd, "-75.0 kN @ 4.00 m")).toBeGreaterThan(base);
  });

  it("marks the supports and breaks the curve at each one", () => {
    render(<BeamDiagrams analysis={SAMPLE_ANALYSIS} />);
    const bmd = diagram(/^Bending moment/);
    const supports = [...bmd.querySelectorAll("[data-support]")].map((s) =>
      Number(s.getAttribute("data-support")),
    );
    expect(supports).toEqual([0, 4, 8]);
    expect(bmd.querySelectorAll("polygon")).toHaveLength(4); // 2 spans × (max, min)
  });

  it("appears in the calc panel only when analysis is given", () => {
    const { rerender } = render(
      <CalcPanel elementId="B1" codeLabel="BS 8110" result={SAMPLE_RESULT} />,
      { wrapper: AppProviders },
    );
    expect(screen.queryByRole("region", { name: "Diagrams" })).not.toBeInTheDocument();
    rerender(
      <CalcPanel
        elementId="B1"
        codeLabel="BS 8110"
        result={SAMPLE_RESULT}
        analysis={SAMPLE_ANALYSIS}
      />,
    );
    const diagrams = screen.getByRole("region", { name: "Diagrams" });
    const failures = screen.getByRole("region", { name: "Failures" });
    const firstGroup = screen.getByRole("region", { name: "Geometry" });
    // Above the groups.
    expect(
      diagrams.compareDocumentPosition(firstGroup) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(failures).toBeInTheDocument();
  });
});
