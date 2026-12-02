import type { components } from "../../api/generated/schema";

/** Engine calc trace records (generated from the engine OpenAPI schema). */
export type DesignResult = components["schemas"]["DesignResultModel"];
export type CalcStep = components["schemas"]["CalcStepModel"];
export type Suggestion = components["schemas"]["SuggestionModel"];
/** One designed section of a quick beam: bars (sagging/hogging) or links (shear). */
export type SectionSummary = components["schemas"]["SectionOut"];
/** Quick beam analysis: envelopes, plot series and peak labels (BMD/SFD). */
export type AnalysisSummary = components["schemas"]["AnalysisSummary"];
export type Peak = components["schemas"]["PeakOut"];
/** What the BMD/SFD draw: the quick beam's analysis or a building beam's stored diagram. */
export interface DiagramData {
  spans: Pick<AnalysisSummary["spans"][number], "moment_plot" | "shear_plot">[];
  peaks: Peak[];
}
