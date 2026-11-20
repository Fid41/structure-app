import { fireEvent, render, screen } from "@testing-library/react";
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { recorded, UNDERLAY_STEPS } from "../../test/fakeGridsEngine";
import { prepareGeometry, type Geometry, type PreparedGeometry } from "./geometry";
import { fitBounds, toScreen } from "./previewRender";
import { SNAP_RADIUS_px, UnderlayPreview, type BasePoint } from "./UnderlayPreview";

// The sample plan (stored units): outline 0..120 000 × 0..90 000, a line at x = 10 000.
const GEOMETRY = recorded("inspect-geometry", UNDERLAY_STEPS).response as Geometry;
const SIZE = { width: 400, height: 256 };
const FIT_MARGIN_px = 16; // as the preview

class FakePath {
  moveTo() {}
  lineTo() {}
  closePath() {}
}
const prepare = (): PreparedGeometry =>
  prepareGeometry(GEOMETRY, () => new FakePath() as unknown as Path2D);

const saved = {
  width: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientWidth"),
  height: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientHeight"),
  context: Object.getOwnPropertyDescriptor(HTMLCanvasElement.prototype, "getContext"),
};
beforeAll(() => {
  Object.defineProperty(HTMLElement.prototype, "clientWidth", {
    configurable: true,
    get: () => SIZE.width,
  });
  Object.defineProperty(HTMLElement.prototype, "clientHeight", {
    configurable: true,
    get: () => SIZE.height,
  });
  // jsdom cannot draw; the drawing itself is tested in previewRender.test.ts.
  Object.defineProperty(HTMLCanvasElement.prototype, "getContext", {
    configurable: true,
    value: () => null,
  });
});
afterAll(() => {
  for (const [name, d] of [
    ["clientWidth", saved.width],
    ["clientHeight", saved.height],
  ] as const)
    if (d) Object.defineProperty(HTMLElement.prototype, name, d);
  if (saved.context)
    Object.defineProperty(HTMLCanvasElement.prototype, "getContext", saved.context);
});

const fitted = fitBounds({ minX: 0, minY: 0, maxX: 120000, maxY: 90000 }, SIZE, FIT_MARGIN_px);
const canvas = () => screen.getByLabelText(/Drawing preview/);
const click = (x: number, y: number, altKey = false) => {
  fireEvent.pointerDown(canvas(), { clientX: x, clientY: y, altKey });
  fireEvent.pointerUp(canvas(), { clientX: x, clientY: y, altKey });
};
const markerAt = () => {
  const marker = screen.getByRole("img", { name: /Base point/ });
  return { x: parseFloat(marker.style.left), y: parseFloat(marker.style.top) };
};

let onPick: ReturnType<typeof vi.fn<(base: BasePoint) => void>>;
beforeEach(() => {
  onPick = vi.fn<(base: BasePoint) => void>();
});

describe("underlay preview", () => {
  it("a click near a vertex picks the vertex itself, as stored (snapped)", () => {
    render(
      <UnderlayPreview
        prepared={prepare()}
        visible={new Set([1, 2])}
        base={null}
        onPick={onPick}
      />,
    );
    const vertex = toScreen(fitted, 10000, 0);
    click(vertex.x + SNAP_RADIUS_px / 2, vertex.y - 2);
    expect(onPick).toHaveBeenCalledWith({ point: { x: 10000, y: 0 }, snapped: true });
  });

  it("Alt, or nothing near, gives a free point", () => {
    render(
      <UnderlayPreview
        prepared={prepare()}
        visible={new Set([1, 2])}
        base={null}
        onPick={onPick}
      />,
    );
    const vertex = toScreen(fitted, 10000, 0);
    click(vertex.x + 3, vertex.y, true);
    expect(onPick.mock.calls[0]?.[0].snapped).toBe(false);
    click(200, 128); // the middle of the drawing, far from every vertex
    expect(onPick.mock.calls[1]?.[0]).toMatchObject({ snapped: false });
    expect(onPick.mock.calls[1]?.[0].point.x).toBeCloseTo((200 - fitted.tx) / fitted.scale, 6);
  });

  it("a drag pans without picking", () => {
    const base = { point: { x: 10000, y: 0 }, snapped: true };
    render(
      <UnderlayPreview prepared={prepare()} visible={new Set([1])} base={base} onPick={onPick} />,
    );
    const before = markerAt();
    fireEvent.pointerDown(canvas(), { clientX: 100, clientY: 100 });
    fireEvent.pointerMove(canvas(), { clientX: 130, clientY: 90 });
    fireEvent.pointerUp(canvas(), { clientX: 130, clientY: 90 });
    expect(onPick).not.toHaveBeenCalled();
    expect(markerAt().x).toBeCloseTo(before.x + 30, 2);
    expect(markerAt().y).toBeCloseTo(before.y - 10, 2);
  });

  it("the marker shows snapped (filled) or free (hollow)", () => {
    const { rerender } = render(
      <UnderlayPreview
        prepared={prepare()}
        visible={new Set([1])}
        base={{ point: { x: 0, y: 0 }, snapped: true }}
        onPick={onPick}
      />,
    );
    expect(
      screen.getByRole("img", { name: "Base point (snapped to a vertex)" }).className,
    ).toContain("bg-accent");
    rerender(
      <UnderlayPreview
        prepared={prepare()}
        visible={new Set([1])}
        base={{ point: { x: 0, y: 0 }, snapped: false }}
        onPick={onPick}
      />,
    );
    expect(screen.getByRole("img", { name: "Base point (free)" }).className).toContain(
      "bg-transparent",
    );
  });

  it("a zoom stays with its drawing; a new drawing shows fitted again", () => {
    const base = { point: { x: 10000, y: 0 }, snapped: true };
    const first = prepare();
    const { rerender } = render(
      <UnderlayPreview prepared={first} visible={new Set([1])} base={base} onPick={onPick} />,
    );
    const fittedAt = toScreen(fitted, 10000, 0);
    expect(markerAt().x).toBeCloseTo(fittedAt.x, 2);
    fireEvent.wheel(canvas(), { clientX: 50, clientY: 50, deltaY: -100 });
    expect(markerAt().x).not.toBeCloseTo(fittedAt.x, 3);
    // Same drawing, another render: the zoom is kept.
    const zoomed = markerAt();
    rerender(
      <UnderlayPreview prepared={first} visible={new Set([1, 2])} base={base} onPick={onPick} />,
    );
    expect(markerAt()).toEqual(zoomed);
    // Another drawing: fitted again, without an effect resetting the view.
    rerender(
      <UnderlayPreview prepared={prepare()} visible={new Set([1])} base={base} onPick={onPick} />,
    );
    expect(markerAt().x).toBeCloseTo(fittedAt.x, 2);
    expect(markerAt().y).toBeCloseTo(fittedAt.y, 2);
  });
});
