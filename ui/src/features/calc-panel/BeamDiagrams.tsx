import { EnvelopeDiagram } from "./EnvelopeDiagram";
import type { AnalysisSummary, Peak } from "./types";

function labels(peaks: Peak[], kind: Peak["kind"]) {
  return peaks
    .filter((p) => p.kind === kind)
    .map((p) => ({ x_m: p.x_m, value: p.value, text: p.label }));
}

/** BMD and SFD envelopes from the engine (founder: sagging below the line, positive V above). */
export function BeamDiagrams({ analysis }: { analysis: AnalysisSummary }) {
  const moments = analysis.spans.map((span) =>
    span.moment_plot.map((p) => ({ x_m: p.x_m, max: p.moment_max_kNm, min: p.moment_min_kNm })),
  );
  const shears = analysis.spans.map((span) =>
    span.shear_plot.map((p) => ({ x_m: p.x_m, max: p.shear_max_kN, min: p.shear_min_kN })),
  );
  return (
    <section aria-label="Diagrams" className="flex flex-col gap-2">
      <EnvelopeDiagram
        title="Bending moment envelope (kN·m), sagging below"
        segments={moments}
        labels={labels(analysis.peaks, "moment")}
        positiveDown
      />
      <EnvelopeDiagram
        title="Shear force envelope (kN), positive above"
        segments={shears}
        labels={labels(analysis.peaks, "shear")}
        positiveDown={false}
      />
    </section>
  );
}
