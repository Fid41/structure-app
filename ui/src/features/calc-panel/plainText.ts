// Plain-text form of calc steps for the copy buttons. Uses only the engine's display strings
// (value_text, unit_text, limit_text): nothing is rounded or calculated here.
import { groupLabel, groupSteps } from "./grouping";
import type { CalcStep, Comparator, DesignResult } from "./types";

const COMPARATOR_TEXT: Record<Comparator, string> = {
  "<=": "≤",
  ">=": "≥",
  "<": "<",
  ">": ">",
  "==": "=",
};

export function comparatorText(comparator: Comparator): string {
  return COMPARATOR_TEXT[comparator];
}

/** "0.147" or "437.0 mm": the engine's value text with its unit. */
export function withUnit(text: string, unitText: string): string {
  return unitText ? `${text} ${unitText}` : text;
}

/** "✓ 0.147 ≤ 0.156", "✗ 21.63 ≤ 21.58", or "" for a step without a pass/fail check. */
export function checkText(step: CalcStep): string {
  const check = step.check;
  if (!check || check.status === "info") return "";
  const glyph = check.status === "pass" ? "✓" : "✗";
  const limit = withUnit(check.limit_text, step.unit_text);
  return `${glyph} ${step.value_text} ${comparatorText(check.comparator)} ${limit}`;
}

/** One step as hand-calc lines: title (clause), formula, substituted, result and check. */
export function stepText(step: CalcStep): string {
  const lines = [`${step.title} (${step.clause})`];
  if (step.formula) lines.push(`  ${step.formula}`);
  if (step.substituted) lines.push(`  ${step.substituted}`);
  const result = `  = ${withUnit(step.value_text, step.unit_text)}`;
  const check = checkText(step);
  lines.push(check ? `${result}   ${check}` : result);
  return lines.join("\n");
}

/** The whole result: header, then every group in panel order. */
export function resultText(elementId: string, codeLabel: string, result: DesignResult): string {
  const blocks = [
    `${elementId} · ${codeLabel} · ${result.status === "pass" ? "✓ Pass" : "✗ Fail"}`,
  ];
  for (const group of groupSteps(result.steps)) {
    blocks.push(`== ${groupLabel(group.name)} ==`);
    blocks.push(...group.steps.map(stepText));
  }
  return blocks.join("\n\n");
}
