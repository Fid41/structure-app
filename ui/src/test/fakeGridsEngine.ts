// Test-only replay of engine routes from a recorded session: grids and storeys
// (`grids-storeys-session.json`, engine/tests/api/test_ui_fixture_grids_storeys.py) and
// placement (`placement-session.json`, engine/tests/api/test_ui_fixture_placement.py; spec
// 10 step 2b) and foundations and soils (`foundations-session.json`,
// engine/tests/api/test_ui_fixture_foundations.py; step 4b) and copy storey
// (`copy-storey-session.json`; step 5) and the underlay import (`underlay-session.json`,
// engine/tests/api/test_ui_fixture_underlay.py; spec 11 step 2b). No engine rule is copied here: a
// request gets the engine's recorded response when it matches a recorded request exactly
// (method, route, body); GET returns the last successful response. Other routes go to the
// fetch installed before (the project fake).
import { vi } from "vitest";
import session from "../api/generated/fixtures/grids-storeys-session.json";
import placement from "../api/generated/fixtures/placement-session.json";
import foundations from "../api/generated/fixtures/foundations-session.json";
import copyStorey from "../api/generated/fixtures/copy-storey-session.json";
import underlay from "../api/generated/fixtures/underlay-session.json";
import validation from "../api/generated/fixtures/validation-session.json";
import loadsSession from "../api/generated/fixtures/loads-session.json";
import analysisSession from "../api/generated/fixtures/analysis-session.json";
import designSession from "../api/generated/fixtures/design-session.json";
import slabDesignSession from "../api/generated/fixtures/slab-design-session.json";
import columnDesignSession from "../api/generated/fixtures/column-design-session.json";
import foundationDesignSession from "../api/generated/fixtures/foundation-design-session.json";
import bbsSession from "../api/generated/fixtures/bbs-session.json";
import drawingsSession from "../api/generated/fixtures/drawings-session.json";
import type { components } from "../api/generated/schema";
import type { EngineCall } from "./fakeProjectEngine";

type ModelResponse = components["schemas"]["ModelResponse"];

export interface RecordedStep {
  name: string;
  method: string;
  route: string;
  body: unknown;
  status: number;
  response: unknown;
}

export const STEPS = session.steps as RecordedStep[];
export const PLACEMENT_STEPS = placement.steps as RecordedStep[];
export const FOUNDATION_STEPS = foundations.steps as RecordedStep[];
export const COPY_STOREY_STEPS = copyStorey.steps as RecordedStep[];
export const UNDERLAY_STEPS = underlay.steps as RecordedStep[];
export const VALIDATION_STEPS = validation.steps as RecordedStep[];
export const LOADS_STEPS = loadsSession.steps as RecordedStep[];
export const ANALYSIS_STEPS = analysisSession.steps as RecordedStep[];
export const DESIGN_STEPS = designSession.steps as RecordedStep[];
export const SLAB_DESIGN_STEPS = slabDesignSession.steps as RecordedStep[];
export const COLUMN_DESIGN_STEPS = columnDesignSession.steps as RecordedStep[];
export const FOUNDATION_DESIGN_STEPS = foundationDesignSession.steps as RecordedStep[];
export const BBS_STEPS = bbsSession.steps as RecordedStep[];
export const DRAWINGS_STEPS = drawingsSession.steps as RecordedStep[];
export const RECORDED_PATH = "C:\\Projects\\job.mtsd";

export function recorded(name: string, steps: RecordedStep[] = STEPS): RecordedStep {
  const step = steps.find((s) => s.name === name);
  if (!step) throw new Error(`no recorded step ${name}`);
  return step;
}

/** The engine's response after step `name` (a successful one). */
export function stateAfter(name: string, steps: RecordedStep[] = STEPS): ModelResponse {
  return recorded(name, steps).response as ModelResponse;
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status });
}

function sameJson(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (typeof a !== "object" || typeof b !== "object" || a === null || b === null) return false;
  if (Array.isArray(a) !== Array.isArray(b)) return false;
  const ka = Object.keys(a);
  const kb = Object.keys(b);
  if (ka.length !== kb.length) return false;
  return ka.every((k) =>
    sameJson((a as Record<string, unknown>)[k], (b as Record<string, unknown>)[k]),
  );
}

const ROUTES = /^\/api\/v1\/project\/(grids|storeys|view)/;
const PLACEMENT_ROUTES = /^\/api\/v1\/(project\/(grids|storeys|view)|commands|undo|redo)/;

/** Replay the grid session from the state after step `from` (default: the empty project). */
export function installGridsReplay(from = "load") {
  return installReplay(STEPS, ROUTES, from);
}

/** Replay the placement session from the state after step `from` (default: grid and two
 * storeys, no elements). */
export function installPlacementReplay(from = "load") {
  return installReplay(PLACEMENT_STEPS, PLACEMENT_ROUTES, from);
}

/** Replay the foundations and soils session from the state after step `from` (default:
 * columns and a wall, no soils). */
export function installFoundationsReplay(from = "load") {
  return installReplay(FOUNDATION_STEPS, PLACEMENT_ROUTES, from);
}

/** Replay the copy storey session (spec 10 step 5) from the state after step `from`. */
export function installCopyStoreyReplay(from = "load") {
  return installReplay(COPY_STOREY_STEPS, PLACEMENT_ROUTES, from);
}

const VALIDATION_ROUTES = /^\/api\/v1\/(project\/(grids|storeys|view)|commands|undo|redo|validate)/;

/** Replay the model check session (spec 12 step 2) from the state after step `from`. */
export function installValidationReplay(from = "load") {
  return installReplay(VALIDATION_STEPS, VALIDATION_ROUTES, from);
}

const UNDERLAY_ROUTES = /^\/api\/v1\/(project\/(grids|storeys|view|underlays)|commands|undo|redo)/;
// Job status and geometry are not the model: their GETs answer like other requests.
const UNDERLAY_GETS = /^\/api\/v1\/project\/underlays\//;

/** Replay the underlay session (spec 11 step 2b) from the state after step `from`. */
export function installUnderlayReplay(from = "load") {
  return installReplay(UNDERLAY_STEPS, UNDERLAY_ROUTES, from, UNDERLAY_GETS);
}

const LOADS_ROUTES =
  /^\/api\/v1\/(project\/(grids|storeys|view|loads|settings)|commands|undo|redo)/;
// The loads reads are recorded after each edit: a read answers with the state after the last
// edit replayed (spec 14 step 2).
const LOADS_GETS = /^\/api\/v1\/project\/loads/;

/** Replay the loads session (spec 14 step 2) from the state after step `from`. */
export function installLoadsReplay(from = "load") {
  return installReplay(LOADS_STEPS, LOADS_ROUTES, from, undefined, LOADS_GETS);
}

const ANALYSIS_ROUTES =
  /^\/api\/v1\/(project\/(grids|storeys|view|settings)|commands|undo|redo|validate|jobs|results)/;
// Job polls answer from the recording; the view read after a run is the state after the last
// step replayed (spec 17 step 2c).
const ANALYSIS_GETS = /^\/api\/v1\/jobs\//;
const ANALYSIS_STATE_GETS = /^\/api\/v1\/(project\/grids-storeys$|results\/)/;

/** Replay the analysis session (spec 17 step 2c) from the state after step `from`. */
export function installAnalysisReplay(from = "load") {
  return installReplay(ANALYSIS_STEPS, ANALYSIS_ROUTES, from, ANALYSIS_GETS, ANALYSIS_STATE_GETS);
}

/** Replay the design session (spec 18 step 2b-1) from the state after step `from`; routes
 * and reads as the analysis session. */
export function installDesignReplay(from = "load") {
  return installReplay(DESIGN_STEPS, ANALYSIS_ROUTES, from, ANALYSIS_GETS, ANALYSIS_STATE_GETS);
}

/** Replay the slab design session (spec 19 step 3b-2) from the state after step `from`. */
export function installSlabDesignReplay(from = "load") {
  return installReplay(
    SLAB_DESIGN_STEPS,
    ANALYSIS_ROUTES,
    from,
    ANALYSIS_GETS,
    ANALYSIS_STATE_GETS,
  );
}

export function installColumnDesignReplay(from = "load") {
  return installReplay(
    COLUMN_DESIGN_STEPS,
    ANALYSIS_ROUTES,
    from,
    ANALYSIS_GETS,
    ANALYSIS_STATE_GETS,
  );
}

/** Replay the pad design session (spec 22 step 1e) from the state after step `from`. */
export function installFoundationDesignReplay(from = "load") {
  return installReplay(
    FOUNDATION_DESIGN_STEPS,
    ANALYSIS_ROUTES,
    from,
    ANALYSIS_GETS,
    ANALYSIS_STATE_GETS,
  );
}

/** Replay the bar bending schedule session (spec 25 step 3b) from the state after `from`. */
export function installBbsReplay(from = "load") {
  return installReplay(BBS_STEPS, ANALYSIS_ROUTES, from, ANALYSIS_GETS, ANALYSIS_STATE_GETS);
}

/** Replay the member drawing session (spec 26 step 2, 6.4a-2) from the state after `from`. */
export function installDrawingsReplay(from = "load") {
  return installReplay(DRAWINGS_STEPS, ANALYSIS_ROUTES, from, ANALYSIS_GETS, ANALYSIS_STATE_GETS);
}

/** The recorded GET of `path` for the state after step `last`: the first one after it,
 * before the next edit; else the latest one before it. */
function stateGet(steps: RecordedStep[], path: string, last: number): RecordedStep | undefined {
  for (let i = last + 1; i < steps.length; i++) {
    const s = steps[i];
    if (!s || s.method !== "GET") break;
    if (s.route === path) return s;
  }
  return steps
    .slice(0, last + 1)
    .reverse()
    .find((s) => s.method === "GET" && s.route === path);
}

function installReplay(
  steps: RecordedStep[],
  routes: RegExp,
  from: string,
  recordedGets?: RegExp,
  stateGets?: RegExp,
) {
  let current: unknown = stateAfter(from, steps);
  let last = steps.findIndex((s) => s.name === from);
  const calls: EngineCall[] = [];
  const inner = globalThis.fetch;

  const fetchMock = vi.fn<typeof fetch>((input, init) => {
    const url = new URL(String(input));
    const path = url.pathname;
    if (!routes.test(path)) return inner(input, init);
    const method = init?.method ?? "GET";
    const body: unknown = init?.body ? JSON.parse(String(init.body)) : null;
    calls.push({ method, path, body });
    if (method === "GET" && stateGets?.test(path)) {
      // with its query: a filtered read is its own recording (bar schedule, spec 25 step 3b)
      const step = stateGet(steps, path + url.search, last);
      return Promise.resolve(
        step ? json(step.response, step.status) : json({ detail: `no recorded ${path}` }, 500),
      );
    }
    if (method === "GET" && !recordedGets?.test(path)) return Promise.resolve(json(current));
    // The next matching step after the last one replayed (a request recorded twice, such
    // as undo, answers in order); else the first match.
    const matches = (s: RecordedStep) =>
      s.method === method && s.route === path && sameJson(s.body, body);
    const index = steps.findIndex((s, i) => i > last && matches(s));
    const step = index >= 0 ? steps[index] : steps.find(matches);
    // A model check reads the model: it does not move the replay on.
    if (index >= 0 && !path.endsWith("/validate")) last = index;
    if (!step) {
      const detail = `no recorded engine response for ${method} ${path} ${JSON.stringify(body)}`;
      return Promise.resolve(json({ detail }, 500));
    }
    // A model check report is not the model: GETs keep answering with the model state.
    if (
      step.status === 200 &&
      method !== "GET" &&
      !path.endsWith("/validate") &&
      !path.endsWith("/project/settings") &&
      !path.startsWith("/api/v1/jobs/") &&
      !path.startsWith("/api/v1/results/") // print checks and files are not the model
    )
      current = step.response;
    // A settings change answers with the project, not the view: the model state takes its
    // project (as the engine's next view read would show it).
    if (step.status === 200 && path.endsWith("/project/settings")) {
      const changed = step.response as { project: unknown; history: unknown };
      current = { ...(current as object), project: changed.project, history: changed.history };
    }
    return Promise.resolve(json(step.response, step.status));
  });

  vi.stubGlobal("fetch", fetchMock);
  return {
    calls,
    /** Bodies sent other than GET, in order. */
    edits: () => calls.filter((c) => c.method !== "GET"),
  };
}
