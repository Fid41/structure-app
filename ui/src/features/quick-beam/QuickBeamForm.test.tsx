import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { openTab } from "../../test/tabs";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import structuralguide from "../../api/generated/fixtures/quick-beam-structuralguide.json";
import wideFailing from "../../api/generated/fixtures/quick-beam-wide-failing.json";
import ec2Crushing from "../../api/generated/fixtures/quick-beam-ec2-crushing.json";
import ec2Reference from "../../api/generated/fixtures/quick-beam-ec2-reference.json";
import { AppProviders } from "../../test/AppProviders";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import { resetErrorStore } from "../errors/errorStore";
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
  resetErrorStore();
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
  fireEvent.click(screen.getByRole("button", { name: "Quick Design: Beam" }));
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
  it("opens from the tab bar's Quick Design: Beam in place of the main view (no project needed)", () => {
    render(<AppShell />, { wrapper: AppProviders });
    expect(screen.getByRole("region", { name: "Start" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Quick Design: Beam" }));
    expect(screen.getByRole("region", { name: "Quick beam" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Start" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Quick Design: Beam" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    openTab("Project");
    expect(screen.getByRole("region", { name: "Start" })).toBeInTheDocument();
  });

  it("textbook beam: sends the inputs as entered and shows the textbook numbers", async () => {
    // structuralguide.com "Beam Design to BS 8110": published K 0.147, z 437.0;
    // As 1430 mm² (Amd 3) from the founder's hand calc (unit 2.3). The published d 550 is
    // for φ25, so 3Y25 is entered after the first run (the 1.2 bar rule alone picks 2Y32).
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
    type("Span 1 tension bars", "3Y25");
    submit();

    await waitFor(() => expect(quickBeamCalls()).toHaveLength(2));
    const [first, init] = quickBeamCalls();
    expect(JSON.parse(String(first?.body))).toEqual({
      ...structuralguide.request,
      tension_bars: {},
    });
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
      first(within(failures).getAllByRole("button", { name: /^Use 6Y12 tension bars/ })),
    );
    expect(screen.getByLabelText("Span 1 tension bars")).toHaveValue("6Y12");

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
      tension_bars: { span1: "6Y12" },
    });
  });

  it("lists empty required fields and does not call the engine", () => {
    respondWith(structuralguide.response);
    openForm();
    submit();
    expect(screen.getByRole("alert")).toHaveTextContent("Fill in: Span 1 length, b, h");
    expect(quickBeamCalls()).toHaveLength(0);
  });

  it("puts the engine's 422 message in the Errors panel, not a pop-up or the form", async () => {
    respondWith({ detail: "tension_bars given for sections that are not designed: span9" }, 422);
    openForm();
    fireEvent.click(screen.getByRole("button", { name: "Load example" }));
    submit();
    const errors = await screen.findByRole("list", { name: "Errors" });
    expect(errors).toHaveTextContent("Quick beam");
    expect(errors).toHaveTextContent(
      "tension_bars given for sections that are not designed: span9",
    );
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByRole("contentinfo")).toHaveTextContent("Messages 1");
  });

  describe("design code", () => {
    function chooseCode(code: "BS8110" | "EC2"): void {
      fireEvent.change(screen.getByLabelText("Design code"), { target: { value: code } });
    }

    it("EC2 shows the EC2 inputs and hides the BS 8110 ones; switching back restores them", () => {
      openForm();
      type("fcu", "35");
      chooseCode("EC2");
      for (const label of ["fck", "fyk", "fywk (links)", "Cover deviation Δcdev"]) {
        expect(screen.getByLabelText(label)).toBeInTheDocument();
      }
      expect(screen.getByLabelText("National Annex")).toHaveValue("UK NA");
      expect(screen.getByLabelText("Load combination (EN 1990)")).toHaveValue("6.10");
      expect(screen.getByLabelText(/Supports partitions liable to damage/)).toBeChecked();
      for (const label of ["fcu", "fy", "fyv (links)", "Exposure", "BS 8110 edition"]) {
        expect(screen.queryByLabelText(label)).not.toBeInTheDocument();
      }
      chooseCode("BS8110");
      expect(screen.getByLabelText("fcu")).toHaveValue("35");
      expect(screen.getByLabelText("BS 8110 edition")).toHaveValue("1997 + Amd 3 (2007)");
      expect(screen.queryByLabelText("fck")).not.toBeInTheDocument();
    });

    it("EC2 Load example sends the EC2 request; the same calc panel shows the EC2 result", async () => {
      respondWith(ec2Reference.response);
      openForm();
      chooseCode("EC2");
      fireEvent.click(screen.getByRole("button", { name: "Load example" }));
      submit();
      await waitFor(() => expect(within(calcPanel()).getByText("B1")).toBeInTheDocument());
      expect(JSON.parse(String(quickBeamCalls()[0]?.body))).toEqual(ec2Reference.request);
      expect(within(calcPanel()).getByText("EC2 UK NA")).toBeInTheDocument();
      // Span 2 never sags under EC2: nominal bottom bars (engine flag); supports 4Y16 (1.2 rule).
      const results = within(calcPanel()).getByLabelText("Results summary");
      expect(results).toHaveTextContent(
        "Span 1 3Y20 · Span 2 (bottom, nominal) 3Y12 · Span 3 3Y20",
      );
      expect(results).toHaveTextContent("Support B 4Y16 · Support C 4Y16");
      const flexure = within(calcPanel()).getByRole("region", { name: "Flexure" });
      fireEvent.click(within(flexure).getByRole("button", { name: /^Flexure/ }));
      expect(within(flexure).getAllByText(/fck/).length).toBeGreaterThan(0);
      expect(within(flexure).queryByText(/fcu/)).not.toBeInTheDocument();
    });

    it("the code badge prints the engine's code_label as sent", async () => {
      respondWith({ ...ec2Reference.response, code_label: "Engine label 42" });
      openForm();
      chooseCode("EC2");
      fireEvent.click(screen.getByRole("button", { name: "Load example" }));
      submit();
      await waitFor(() => expect(within(calcPanel()).getByText("B1")).toBeInTheDocument());
      expect(within(calcPanel()).getByText("Engine label 42")).toBeInTheDocument();
      expect(within(calcPanel()).queryByText(/UK NA/)).not.toBeInTheDocument();
    });

    it("EC2 grade suggestion fills fck and highlights it without re-running", async () => {
      respondWith(ec2Crushing.response);
      openForm();
      chooseCode("EC2");
      fireEvent.click(screen.getByRole("button", { name: "Load example" }));
      submit();
      const failures = await within(calcPanel()).findByRole("region", { name: "Failures" });
      fireEvent.click(
        first(
          within(failures).getAllByRole("button", {
            name: "Use concrete grade C35/45 (from C30/37)",
          }),
        ),
      );
      expect(screen.getByLabelText("fck")).toHaveValue("35");
      expect(screen.getByLabelText("fck").closest("[data-suggested]")).not.toBeNull();
      expect(quickBeamCalls()).toHaveLength(1);
    });

    it("bar mark is sent and named in the tension bars hint", async () => {
      respondWith(structuralguide.response);
      openForm();
      fireEvent.change(screen.getByLabelText("Bar mark"), { target: { value: "H" } });
      expect(screen.getByText(/Format e\.g\. 3H20/)).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: "Load example" }));
      fireEvent.change(screen.getByLabelText("Bar mark"), { target: { value: "T" } });
      submit();
      await waitFor(() => expect(quickBeamCalls()).toHaveLength(1));
      expect(JSON.parse(String(quickBeamCalls()[0]?.body))).toMatchObject({ bar_mark: "T" });
    });
  });

  describe("layout", () => {
    function field(label: string): HTMLElement {
      const control = screen.getByLabelText(label);
      const box = control.closest("div.flex-col");
      if (!(box instanceof HTMLElement)) throw new Error(`no field box for ${label}`);
      return box;
    }

    it("every number field shows its unit suffix, and the suffix never shrinks", () => {
      openForm();
      fireEvent.click(screen.getByRole("button", { name: "Add point load" }));
      const expected: Record<string, string> = {
        "Span 1 length": "m",
        "Span 1 dead gk": "kN/m",
        "Span 1 imposed qk": "kN/m",
        "Point load 1 position": "m",
        "Point load 1 dead Gk": "kN",
        "Point load 1 imposed Qk": "kN",
        "b (web width)": "mm",
        "h (overall depth)": "mm",
        fcu: "N/mm²",
        fy: "N/mm²",
        "Cover to links": "mm",
        "Unit weight (empty = code default)": "kN/m³",
      };
      for (const [label, unit] of Object.entries(expected)) {
        const suffix = within(field(label)).getByTestId("unit-suffix");
        expect(suffix).toHaveTextContent(unit);
        expect(suffix).toHaveClass("shrink-0", "whitespace-nowrap");
        // The input gives way instead of the suffix: zero basis width, may shrink to nothing.
        expect(screen.getByLabelText(label)).toHaveClass("w-0", "min-w-0", "flex-1");
      }
    });

    it("span and point load rows wrap instead of using fixed columns", () => {
      openForm();
      fireEvent.click(screen.getByRole("button", { name: "Add point load" }));
      for (const label of ["Span 1 imposed qk", "Point load 1 imposed Qk"]) {
        const row = field(label).parentElement;
        expect(row).toHaveClass("flex", "flex-wrap");
        expect(row?.className).not.toMatch(/grid-cols-\[1fr/);
      }
    });

    it("edition select is wide enough for the longest edition label", () => {
      openForm();
      const select = screen.getByLabelText("BS 8110 edition");
      expect(
        within(select).getByRole("option", { name: "1997 + Amd 3 (2007)" }),
      ).toBeInTheDocument();
      expect(field("BS 8110 edition")).toHaveClass("min-w-56", "basis-56");
      expect(field("BS 8110 edition").parentElement).toHaveClass("flex-wrap");
    });
  });
});
