import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { StatusBadge } from "./StatusBadge";
import { ELEMENT_STATUSES, type ElementStatus } from "./status";

// ui-context.md §2: colour + glyph + label, readable in greyscale.
const EXPECTED: Record<ElementStatus, { glyph: string; label: string; colour: string }> = {
  pass: { glyph: "✓", label: "Pass", colour: "text-status-pass" },
  fail: { glyph: "✗", label: "Fail", colour: "text-status-fail" },
  out_of_date: { glyph: "⟳", label: "Out of date", colour: "text-status-out-of-date" },
  not_designed: { glyph: "–", label: "Not designed", colour: "text-status-not-designed" },
  override_fail: { glyph: "✗", label: "Override fail", colour: "text-status-fail" },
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

  it("hatches only the override fail badge", () => {
    const { container } = render(
      <>
        {ELEMENT_STATUSES.map((s) => (
          <StatusBadge key={s} status={s} />
        ))}
      </>,
    );
    const hatched = [...container.querySelectorAll(".hatch-status-fail")].map((el) =>
      el.getAttribute("data-status"),
    );

    expect(hatched).toEqual(["override_fail"]);
  });
});
