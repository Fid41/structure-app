import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { recorded, VALIDATION_STEPS } from "../../test/fakeGridsEngine";
import { resetErrorStore, useErrorStore } from "../errors/errorStore";
import { useSelectionStore } from "../selection/selectionStore";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import { analyseGate, issueElementIds, issueMarks } from "./issueView";
import { showIssue } from "./showIssue";
import { useValidationStore, type Issue, type ValidationReport } from "./validationStore";

const BROKEN = recorded("validate-broken", VALIDATION_STEPS).response as ValidationReport;
const EMPTY = recorded("validate-empty", VALIDATION_STEPS).response as ValidationReport;

const report = (over: Partial<ValidationReport>): ValidationReport => ({ ...EMPTY, ...over });
const issue = (over: Partial<Issue>): Issue => ({
  rule_id: "X",
  severity: "warning",
  select_keys: [],
  storey_id: "S1",
  message: "m",
  fix: "f",
  clause: null,
  extent: null,
  ...over,
});

describe("analyseGate", () => {
  it("blocks without a check, with a check older than the model, and with errors", () => {
    expect(analyseGate(null, false)).toEqual({ blocked: true, reason: "Validate the model first" });
    expect(analyseGate(EMPTY, true).blocked).toBe(true);
    expect(analyseGate(BROKEN, false)).toEqual({
      blocked: true,
      reason: "2 errors: fix them before analysing (see Model check)",
    });
  });

  it("allows analysis with only warnings (spec 12 §2) or none", () => {
    expect(analyseGate(report({ warning_count: 1, can_analyse: true }), false)).toEqual({
      blocked: false,
      reason: "Ready to analyse (1 warning); analysis comes in spec 15",
    });
    expect(analyseGate(EMPTY, false)).toEqual({
      blocked: false,
      reason: "Ready to analyse; analysis comes in spec 15",
    });
  });
});

describe("issueMarks", () => {
  it("marks the storey's elements and whole-building issues; an error wins", () => {
    const r = report({
      issues: [
        issue({ select_keys: ["element:B1", "element:W1"], severity: "warning" }),
        issue({ select_keys: ["element:B1"], severity: "error" }),
        issue({ select_keys: ["element:C2"], storey_id: "S2", severity: "error" }),
        issue({ select_keys: ["soil:SP1", "element:F1"], storey_id: null }),
      ],
    });
    expect(Object.fromEntries(issueMarks(r, "S1"))).toEqual({
      B1: "error",
      W1: "warning",
      F1: "warning",
    });
    expect(Object.fromEntries(issueMarks(r, "S2"))).toEqual({ C2: "error", F1: "warning" });
    expect(issueMarks(null, "S1").size).toBe(0);
  });

  it("element ids are the engine's element keys only", () => {
    expect(
      issueElementIds(issue({ select_keys: ["soil:SP1", "element:F1", "element:F2"] })),
    ).toEqual(["F1", "F2"]);
  });
});

describe("showIssue", () => {
  beforeEach(() => {
    useLayoutStore.setState(LAYOUT_DEFAULTS);
    useSelectionStore.getState().clear();
  });

  it("a soil issue without a box selects the soil and opens the Soils tab", () => {
    showIssue(issue({ select_keys: ["soil:SP1"], storey_id: "S1", extent: null }));
    expect(useSelectionStore.getState().selectedIds).toEqual(["soil:SP1"]);
    expect(useLayoutStore.getState().mainView).toBe("soils");
  });
});

describe("validationStore", () => {
  beforeEach(() => {
    resetErrorStore();
    useValidationStore.getState().clear();
    window.engine = { getConnection: () => Promise.resolve({ port: 50123, token: "abc" }) };
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    delete window.engine;
  });

  it("keeps only the latest answer", async () => {
    const answers: ((r: Response) => void)[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise<Response>((resolve) => answers.push(resolve))),
    );
    const first = useValidationStore.getState().validate();
    const second = useValidationStore.getState().validate();
    await vi.waitFor(() => expect(answers).toHaveLength(2)); // both requests sent
    answers[1]?.(new Response(JSON.stringify(EMPTY)));
    await second;
    answers[0]?.(new Response(JSON.stringify(BROKEN)));
    await first;
    expect(useValidationStore.getState().report).toEqual(EMPTY);
    expect(useValidationStore.getState().running).toBe(false);
  });

  it("a refused check goes to Messages", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          new Response(JSON.stringify({ detail: "no project is open" }), { status: 409 }),
        ),
      ),
    );
    await useValidationStore.getState().validate();
    expect(useErrorStore.getState().errors.map((e) => [e.source, e.message])).toEqual([
      ["Model check", "no project is open"],
    ]);
    expect(useValidationStore.getState().report).toBeNull();
    expect(useLayoutStore.getState().drawerTab).toBe("messages");
  });
});
