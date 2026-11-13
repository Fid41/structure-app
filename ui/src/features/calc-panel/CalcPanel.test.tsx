import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import { CalcPanel } from "./CalcPanel";
import { stepText } from "./plainText";
import { SAMPLE_PASSING_RESULT, SAMPLE_RESULT, SAMPLE_STEPS } from "./sampleResult";
import type { DesignResult, Suggestion } from "./types";

const writeText = vi.fn<(text: string) => Promise<void>>();

beforeEach(() => {
  writeText.mockReset();
  writeText.mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
});

afterEach(() => {
  Reflect.deleteProperty(navigator, "clipboard");
});

function renderPanel(result: DesignResult = SAMPLE_RESULT, onSuggestion?: (s: Suggestion) => void) {
  return render(
    <CalcPanel elementId="B1" codeLabel="BS 8110" result={result} onSuggestion={onSuggestion} />,
    { wrapper: AppProviders },
  );
}

function group(name: string): HTMLElement {
  return screen.getByRole("region", { name });
}

function expand(name: string): HTMLElement {
  fireEvent.click(within(group(name)).getByRole("button", { name: new RegExp(`^${name}`) }));
  return group(name);
}

describe("CalcPanel", () => {
  it("shows element id, code badge and overall status with a label", () => {
    renderPanel();
    expect(screen.getByRole("heading", { name: "B1" })).toBeInTheDocument();
    expect(screen.getByText("BS 8110")).toBeInTheDocument();
    expect(screen.getByText("Fail").closest("[data-status]")).toHaveAttribute(
      "data-status",
      "fail",
    );
  });

  it("lists failures first, in red with ✗, clause and their suggestions", () => {
    const { container } = renderPanel();
    const failures = screen.getByRole("region", { name: "Failures" });
    const firstSection = container.querySelector("section");
    expect(firstSection).toBe(failures);

    const row = within(failures).getByText("Actual span/effective depth").closest("li");
    expect(row).toHaveAttribute("data-check", "fail");
    expect(row).toHaveClass("border-status-fail");
    expect(within(failures).getByText(/cl\. 3\.4\.6\.3/)).toBeInTheDocument();
    expect(within(failures).getByText("Fails:")).toBeInTheDocument();
    expect(within(failures).getByText(/21\.57 ≤ 21\.52/)).toHaveClass("text-status-fail");
    expect(
      within(failures).getByRole("button", { name: /Increase h to 625 mm/ }),
    ).toBeInTheDocument();
    expect(
      within(failures).getByRole("button", { name: "Use 3Y25 tension bars" }),
    ).toBeInTheDocument();
    // Passing steps are not in the failures list.
    expect(within(failures).queryByText("Section capacity factor K")).not.toBeInTheDocument();
  });

  it("passes the suggestion to the caller and applies nothing itself", () => {
    const onSuggestion = vi.fn();
    renderPanel(SAMPLE_RESULT, onSuggestion);
    fireEvent.click(screen.getByRole("button", { name: /Increase h to 625 mm/ }));
    expect(onSuggestion).toHaveBeenCalledTimes(1);
    expect(onSuggestion).toHaveBeenCalledWith(SAMPLE_RESULT.suggestions[0]);
    // The result shown is unchanged until the caller re-runs the design.
    expect(screen.getByText("Fail")).toBeInTheDocument();
  });

  it("disables suggestion buttons when no handler is given", () => {
    renderPanel();
    expect(screen.getByRole("button", { name: "Use 3Y25 tension bars" })).toBeDisabled();
  });

  it("shows suggestions that name no failing step under the failures", () => {
    const extra: Suggestion = {
      message: "Use C35",
      field: "fcu_MPa",
      proposed_value: 35,
      check_ids: [],
    };
    renderPanel({ ...SAMPLE_RESULT, suggestions: [...SAMPLE_RESULT.suggestions, extra] });
    expect(
      within(screen.getByRole("region", { name: "Failures" })).getByRole("button", {
        name: "Use C35",
      }),
    ).toBeInTheDocument();
  });

  it("says all checks pass when nothing fails", () => {
    renderPanel(SAMPLE_PASSING_RESULT);
    expect(screen.queryByRole("region", { name: "Failures" })).not.toBeInTheDocument();
    expect(screen.getByText("All checks pass")).toBeInTheDocument();
    expect(screen.getByText("Pass").closest("[data-status]")).toHaveAttribute(
      "data-status",
      "pass",
    );
  });

  it("orders groups Analysis, Flexure, Shear, Deflection, Detailing, then others, collapsed", () => {
    renderPanel();
    const names = screen
      .getAllByRole("button", { expanded: false })
      .map((b) => b.textContent?.replace(/\s*\(.*$/, ""));
    expect(names).toEqual(["Analysis", "Flexure", "Shear", "Deflection", "Detailing", "Geometry"]);
    expect(within(group("Deflection")).getByText("✗ 1 failing")).toBeInTheDocument();
    expect(within(group("Flexure")).queryByText("Lever arm")).not.toBeInTheDocument();
  });

  it("expands a group into steps with clause, mono formula and engine display text", () => {
    renderPanel();
    const flexure = expand("Flexure");
    expect(within(flexure).getByRole("button", { name: /^Flexure/ })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    const k = within(flexure).getAllByText("Section capacity factor K")[0]?.closest("li");
    if (!k) throw new Error("K step missing");
    const formula = within(k).getByText("K = M / (b d² fcu)");
    expect(formula.parentElement).toHaveClass("font-mono");
    expect(within(k).getByText("K = 185 × 10⁶ / (300 × 540² × 30)")).toBeInTheDocument();
    // value_text "0.070", never the raw 0.07049.
    expect(within(k).getByText("= 0.070")).toBeInTheDocument();
    expect(k.textContent).not.toContain("0.07049");
    expect(within(k).getByText("Passes:")).toBeInTheDocument();
    expect(within(k).getByText(/0\.070 ≤ 0\.156/)).toHaveClass("text-status-pass");
    expect(within(flexure).getByText("= 495.7 mm")).toBeInTheDocument();
    expect(within(flexure).getByText("Span 1")).toBeInTheDocument();
    expect(within(flexure).getByText("Support B")).toBeInTheDocument();
  });

  it("shows unit text such as N/mm² and no ✓/✗ for an info step", () => {
    renderPanel();
    expect(within(expand("Shear")).getByText("= 0.93 N/mm²")).toBeInTheDocument();
    const analysis = expand("Analysis");
    const info = within(analysis).getByText("Analysis method").closest("li");
    expect(info).toHaveAttribute("data-check", "none");
    expect(info?.textContent).not.toMatch(/[✓✗]/);
  });

  it("copies one step as plain text", async () => {
    renderPanel();
    const flexure = expand("Flexure");
    fireEvent.click(within(flexure).getByRole("button", { name: "Copy step: Lever arm" }));
    const lever = SAMPLE_STEPS.find((s) => s.id === "beam.B1.flexure.span1.z");
    if (!lever) throw new Error("z step missing");
    expect(writeText).toHaveBeenCalledWith(stepText(lever));
    expect(await screen.findByText("Copied step")).toBeInTheDocument();
  });

  it("copies all steps with the header", async () => {
    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: "Copy all" }));
    const text = writeText.mock.calls[0]?.[0] ?? "";
    expect(text.startsWith("B1 · BS 8110 · ✗ Fail")).toBe(true);
    for (const step of SAMPLE_STEPS) expect(text).toContain(step.title);
    expect(await screen.findByText("Copied all steps")).toBeInTheDocument();
  });

  it("reports a failed copy with an error toast", async () => {
    writeText.mockRejectedValue(new Error("denied"));
    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: "Copy all" }));
    await waitFor(() => expect(screen.getByText("Could not copy all steps")).toBeInTheDocument());
  });
});
