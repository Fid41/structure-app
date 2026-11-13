import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import structuralguide from "../../api/generated/fixtures/quick-beam-structuralguide.json";
import wideFailing from "../../api/generated/fixtures/quick-beam-wide-failing.json";
import { AppProviders } from "../../test/AppProviders";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import { resetQuickBeamStore } from "./quickBeamStore";

// Recorded engine responses (engine/tests/api/test_ui_fixtures.py keeps them current).
const QUICK_BEAM_URL = "http://127.0.0.1:50123/api/v1/quick/beam";

let fetchMock: ReturnType<typeof vi.fn<typeof fetch>>;

function respondWith(body: unknown, status = 200): void {
  fetchMock.mockImplementation((input) =>
    Promise.resolve(
      String(input) === QUICK_BEAM_URL
        ? new Response(JSON.stringify(body), { status })
        : new Response(JSON.stringify({ status: "ok", version: "test" }), { status: 200 }),
    ),
  );
}

function quickBeamCalls(): RequestInit[] {
  return fetchMock.mock.calls
    .filter(([input]) => String(input) === QUICK_BEAM_URL)
    .map(([, init]) => init ?? {});
}

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  resetQuickBeamStore();
  window.localStorage.clear();
  window.engine = { getConnection: () => Promise.resolve({ port: 50123, token: "abc" }) };
  fetchMock = vi.fn<typeof fetch>();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  delete window.engine;
  vi.unstubAllGlobals();
});

function openForm(): void {
  render(<AppShell />, { wrapper: AppProviders });
  fireEvent.click(screen.getByRole("button", { name: "Beam" }));
}

function type(label: string, value: string): void {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

function submit(): void {
  fireEvent.click(screen.getByRole("button", { name: "Submit" }));
}

function first(elements: HTMLElement[]): HTMLElement {
  const [element] = elements;
  if (!element) throw new Error("no element");
  return element;
}

function calcPanel(): HTMLElement {
  return screen.getByRole("complementary", { name: "Calc panel" });
}

describe("Quick beam form", () => {
  it("opens from Sidebar → Quick Design → Beam in place of the canvas", () => {
    render(<AppShell />, { wrapper: AppProviders });
    expect(screen.getByRole("region", { name: "Canvas" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Beam" }));
    expect(screen.getByRole("region", { name: "Quick beam" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Canvas" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Beam" })).toHaveAttribute("aria-current", "page");
    fireEvent.click(screen.getByRole("button", { name: "Project" }));
    expect(screen.getByRole("region", { name: "Canvas" })).toBeInTheDocument();
  });

  it("textbook beam: sends the inputs as entered and shows the textbook numbers", async () => {
    // structuralguide.com "Beam Design to BS 8110": published K 0.147, z 437.0;
    // As 1430 mm² (Amd 3) from the founder's hand calc (unit 2.3).
    respondWith(structuralguide.response);
    openForm();
    type("Span 1 length", "8");
    type("Span 1 dead gk", "12.5");
    type("Span 1 imposed qk", "8.59375");
    type("b (web width)", "225");
    type("h (overall depth)", "597.5");
    type("fcu", "25");
    type("Cover to links", "25");
    type("Assumed main bar", "25");
    fireEvent.click(screen.getByLabelText("Add beam self-weight to the dead load"));
    submit();

    await waitFor(() => expect(within(calcPanel()).getByText("B1")).toBeInTheDocument());
    const [init] = quickBeamCalls();
    expect(init?.method).toBe("POST");
    expect(JSON.parse(String(init?.body))).toEqual(structuralguide.request);

    const flexure = within(calcPanel()).getByRole("region", { name: "Flexure" });
    fireEvent.click(within(flexure).getByRole("button", { name: /^Flexure/ }));
    expect(within(flexure).getByText("= 0.147")).toBeInTheDocument(); // K
    expect(within(flexure).getAllByText("= 437.0 mm")).toHaveLength(2); // z calc, z
    expect(within(flexure).getByText("= 1430 mm²")).toBeInTheDocument(); // As

    const diagrams = within(calcPanel()).getByRole("region", { name: "Diagrams" });
    for (const { label } of structuralguide.response.analysis.peaks) {
      expect(diagrams.querySelector(`text[data-label="${label}"]`)).not.toBeNull();
    }
  });

  it("Load example fills the three-span reference beam", async () => {
    respondWith(structuralguide.response);
    openForm();
    fireEvent.click(screen.getByRole("button", { name: "Load example" }));
    expect(screen.getByLabelText("Span 2 length")).toHaveValue("4");
    expect(screen.getByLabelText("Support D")).toHaveValue("pinned");
    submit();
    await waitFor(() => expect(quickBeamCalls()).toHaveLength(1));
    const body: unknown = JSON.parse(String(quickBeamCalls()[0]?.body));
    expect(body).toMatchObject({
      spans_m: [6, 4, 6],
      supports: ["pinned", "pinned", "pinned", "pinned"],
      b_mm: 300,
      h_mm: 600,
      fcu_MPa: 30,
      fy_MPa: 460,
      fyv_MPa: 460,
      cover_mm: 30,
      link_diameter_mm: 10,
      link_legs: 2,
      dead_udl_kN_per_m: [25, 25, 25],
      imposed_udl_kN_per_m: [10, 10, 10],
      include_self_weight: false,
      edition: "1997 + Amd 3 (2007)",
    });
  });

  it("failures show at the top; suggestions fill and highlight fields without re-running", async () => {
    respondWith(wideFailing.response);
    openForm();
    fireEvent.click(screen.getByRole("button", { name: "Load example" }));
    submit();
    const failures = await within(calcPanel()).findByRole("region", { name: "Failures" });
    expect(quickBeamCalls()).toHaveLength(1);

    fireEvent.click(
      first(within(failures).getAllByRole("button", { name: "Use 3-leg links (from 2)" })),
    );
    expect(screen.getByLabelText("Link legs")).toHaveValue("3");
    expect(screen.getByLabelText("Link legs").closest("[data-suggested]")).not.toBeNull();

    fireEvent.click(
      first(within(failures).getAllByRole("button", { name: /^Use 8Y10 tension bars/ })),
    );
    expect(screen.getByLabelText("Span 1 tension bars")).toHaveValue("8Y10");

    fireEvent.click(
      first(within(failures).getAllByRole("button", { name: /^Increase h from 500/ })),
    );
    expect(screen.getByLabelText("h (overall depth)")).toHaveValue("900");

    expect(quickBeamCalls()).toHaveLength(1);
    expect(within(calcPanel()).getByText(/Out of date: inputs changed/)).toBeInTheDocument();

    type("h (overall depth)", "850");
    expect(screen.getByLabelText("h (overall depth)").closest("[data-suggested]")).toBeNull();
    expect(screen.getByLabelText("Link legs").closest("[data-suggested]")).not.toBeNull();

    submit();
    await waitFor(() => expect(quickBeamCalls()).toHaveLength(2));
    expect(JSON.parse(String(quickBeamCalls()[1]?.body))).toMatchObject({
      h_mm: 850,
      link_legs: 3,
      tension_bars: { span1: "8Y10" },
    });
  });

  it("lists empty required fields and does not call the engine", () => {
    respondWith(structuralguide.response);
    openForm();
    submit();
    expect(screen.getByRole("alert")).toHaveTextContent("Fill in: Span 1 length, b, h");
    expect(quickBeamCalls()).toHaveLength(0);
  });

  it("shows the engine's 422 message", async () => {
    respondWith({ detail: "tension_bars given for sections that are not designed: span9" }, 422);
    openForm();
    fireEvent.click(screen.getByRole("button", { name: "Load example" }));
    submit();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Engine: tension_bars given for sections that are not designed: span9",
    );
  });
});
