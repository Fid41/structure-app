// The hover text (plan-label cleanup, founder 2026-12-24): over an element whose label is
// shortened or hidden, its full label beside the cursor; nothing over one shown in full.
import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import plan from "../../api/generated/fixtures/plan-views.json";
import type { ModelView } from "../grids-storeys/gridsStoreysStore";
import { LabelHover } from "./LabelHover";
import { storeyPlans } from "./placement";
import type { CanvasColours } from "./useCanvasColours";

const L1 = storeyPlans(plan.sample as ModelView, "L1");
const T = { scale: 0.05, tx: 100, ty: 600 };
const tones = { pass: "g", fail: "r", out_of_date: "a", not_designed: "n" };
const COLOURS: CanvasColours = {
  theme: "light",
  grid: "#999",
  text: "#111",
  background: "#fff",
  accent: "#0aa",
  status: tones,
  accentText: "#088",
  statusText: tones,
};

describe("label hover", () => {
  it("shows the full label of a shortened or hidden element under the cursor", () => {
    const short = new Map([["B1", "B1 ✗ 300×600"]]);
    const { container, rerender } = render(
      <LabelHover
        at={{ x_mm: 3000, y_mm: 0 }}
        plans={L1}
        short={short}
        transform={T}
        colours={COLOURS}
      />,
    );
    const text = container.querySelector('[data-name="label-hover"]');
    expect(text?.textContent).toBe("B1 ✗ 300×600");
    // beside the cursor: (3000, 0) mm → (250, 600) px, 14 px right and below
    expect([text?.getAttribute("data-x"), text?.getAttribute("data-y")]).toEqual(["267", "617"]);
    rerender(
      <LabelHover
        at={{ x_mm: 3000, y_mm: 0 }}
        plans={L1}
        short={new Map()}
        transform={T}
        colours={COLOURS}
      />,
    );
    expect(container.querySelector('[data-name="label-hover"]')).toBeNull();
    rerender(<LabelHover at={null} plans={L1} short={short} transform={T} colours={COLOURS} />);
    expect(container.querySelector('[data-name="label-hover"]')).toBeNull();
  });
});
