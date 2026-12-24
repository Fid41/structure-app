import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { StatusBadge } from "./StatusBadge";
import { ELEMENT_STATUSES, type ElementStatus } from "./status";

// ui-context.md §2: colour + glyph + label, readable in greyscale.
const EXPECTED: Record<ElementStatus, { glyph: string; label: string; colour: string }> = {
  pass: { glyph: "✓", label: "Pass", colour: "text-status-ok-text" },
  fail: { glyph: "✗", label: "Fail", colour: "text-status-fail-text" },
  out_of_date: { glyph: "⟳", label: "Out of date", colour: "text-status-warn-text" },
  not_designed: { glyph: "–", label: "Not designed", colour: "text-status-not-designed" },
  override_fail: { glyph: "✗", label: "Override fail", colour: "text-status-fail-text" },
};

describe("StatusBadge", () => {
  it("covers exactly the five element statuses", () => {
    expect([...ELEMENT_STATUSES].sort()).toEqual(Object.keys(EXPECTED).sort());
  });

  it.each(ELEMENT_STATUSES)("%s shows glyph, label and colour", (status) => {
    const { glyph, label, colour } = EXPECTED[status];
    const { container } = render(<StatusBadge status={status} />);
    const badge = container.querySelector(`[data-status="${status}"]`);

    expect(badge).not.toBeNull();
    expect(badge).toHaveTextContent(`${glyph}${label}`);
    expect(badge).toHaveClass(colour);
    expect(screen.getByText(glyph)).toHaveAttribute("aria-hidden", "true");
    expect(screen.getByText(label)).toBeVisible();
  });

  it("hatches only the override fail badge, as a left edge strip behind no text", () => {
    const { container } = render(
      <>
        {ELEMENT_STATUSES.map((s) => (
          <StatusBadge key={s} status={s} />
        ))}
      </>,
    );
    const strips = [...container.querySelectorAll(".hatch-status-fail")];
    const hatched = strips.map((el) => el.closest("[data-status]")?.getAttribute("data-status"));

    expect(hatched).toEqual(["override_fail"]);
    const strip = strips[0];
    expect(strip).toHaveAttribute("aria-hidden", "true");
    expect(strip).toBeEmptyDOMElement();
    // The strip is the badge's first child, so it sits on the left edge, not behind the label.
    expect(strip?.parentElement?.firstElementChild).toBe(strip);
    expect(strip?.parentElement).toHaveClass("bg-surface");
    expect(strip?.parentElement).not.toHaveClass("hatch-status-fail");
  });
});
