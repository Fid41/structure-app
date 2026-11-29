// Test-only fake of the engine's /api/v1/project routes and the Electron project-files
// bridge. Files hold settings per path, so save → close → open can be followed end to end.
import validation from "../api/generated/fixtures/validation-session.json";
import { vi } from "vitest";
import type { components } from "../api/generated/schema";
import type { ProjectFilesBridge, RecentItem } from "../features/project/bridge";
import {
  defaultSettings,
  type ProjectResponse,
  type ProjectSettings,
} from "../features/project/settingsSchema";

type RecoveryInfo = components["schemas"]["RecoveryResponse"];

const BASE = "http://127.0.0.1:50123";
const TIME = "2026-11-16T10:00:00Z";

export interface EngineCall {
  method: string;
  path: string;
  body: unknown;
}

export function codeLabel(settings: ProjectSettings): string {
  if (settings.code === "EC2") {
    return settings.ec2.national_annex === "UK NA" ? "EC2 UK NA" : "EC2 (CEN)";
  }
  return settings.bs8110.edition === "1997 original" ? "BS 8110 (1997)" : "BS 8110 Amd 3";
}

export function projectResponse(
  path: string,
  settings: ProjectSettings,
  notice: string | null = null,
): ProjectResponse {
  return {
    path,
    code_label: codeLabel(settings),
    notice,
    // The engine clears the undo history on create / open / recover.
    history: {
      can_undo: false,
      can_redo: false,
      undo_label: null,
      redo_label: null,
      model_revision: 0,
    },
    project: {
      meta: { created: TIME, modified: TIME, app_version: "test" },
      settings,
      grids: [],
      storeys: [],
      nodes: [],
      elements: [],
      loads: { selected_types: [], cases: [], applied: [] },
      soils: [],
      results: [],
      overrides: [],
      drawing_edits: [],
    },
  } as unknown as ProjectResponse;
}

const EMPTY_REPORT = validation.steps.find((s) => s.name === "validate-empty")?.response;

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status });
}

export function installFakeProjectEngine() {
  const files = new Map<string, ProjectSettings>();
  const recovery = new Map<string, RecoveryInfo>();
  const calls: EngineCall[] = [];
  let opened: { path: string; settings: ProjectSettings } | null = null;
  let recent: RecentItem[] = [];
  /** Results marked out of date by the next settings change that changes the code. */
  const state = { markedOnCodeChange: 2, refuseSettings: null as string | null };

  const respond = (opened_: { path: string; settings: ProjectSettings }, notice?: string) =>
    json(projectResponse(opened_.path, opened_.settings, notice ?? null));

  const fetchMock = vi.fn<typeof fetch>((input, init) => {
    const url = new URL(String(input));
    const path = url.pathname;
    const method = init?.method ?? "GET";
    const body: unknown = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method, path, body });
    const b = (body ?? {}) as Record<string, unknown>;
    const target = String(b["path"] ?? url.searchParams.get("path") ?? "");

    switch (`${method} ${path}`) {
      case "GET /api/v1/health":
        return Promise.resolve(json({ status: "ok", version: "test" }));
      case "GET /api/v1/project/status":
        return Promise.resolve(json({ state: opened ? "saved" : "closed", saved_at: TIME }));
      case "GET /api/v1/project/current":
        return Promise.resolve(json(opened ? projectResponse(opened.path, opened.settings) : null));
      case "GET /api/v1/project/recovery":
        return Promise.resolve(json(recovery.get(target) ?? { lock: "none", backups: [] }));
      case "POST /api/v1/project/create": {
        opened = { path: target, settings: b["settings"] as ProjectSettings };
        files.set(target, opened.settings);
        return Promise.resolve(respond(opened));
      }
      case "POST /api/v1/project/open":
      case "POST /api/v1/project/recover": {
        const settings = files.get(target);
        if (!settings) return Promise.resolve(json({ detail: `${target} was not found` }, 422));
        opened = { path: target, settings };
        const notice = path.endsWith("recover")
          ? `Recovered the snapshot ${String(b["backup"])}.`
          : undefined;
        return Promise.resolve(respond(opened, notice));
      }
      case "POST /api/v1/project/settings": {
        if (!opened) return Promise.resolve(json({ detail: "no project is open" }, 409));
        if (state.refuseSettings) {
          return Promise.resolve(json({ detail: state.refuseSettings }, 422));
        }
        const next = b["settings"] as ProjectSettings;
        const marked = next.code !== opened.settings.code ? state.markedOnCodeChange : 0;
        opened = { path: opened.path, settings: next };
        return Promise.resolve(
          json({ ...projectResponse(opened.path, next), marked_out_of_date: marked }),
        );
      }
      case "POST /api/v1/project/save": {
        if (!opened) return Promise.resolve(json({ detail: "no project is open" }, 409));
        files.set(opened.path, opened.settings);
        return Promise.resolve(respond(opened));
      }
      case "POST /api/v1/project/save-as": {
        // The engine's rules are tested in engine/tests/api/test_save_as.py.
        if (!opened) return Promise.resolve(json({ detail: "no project is open" }, 409));
        if (files.has(target) && b["overwrite"] !== true) {
          const name = target.split(/[\\/]/).pop() ?? target;
          return Promise.resolve(json({ detail: `${name} already exists` }, 422));
        }
        opened = { path: target, settings: opened.settings };
        files.set(target, opened.settings);
        return Promise.resolve(respond(opened));
      }
      case "POST /api/v1/validate":
        // The engine's recorded report of an empty project (validation-session.json); the
        // model check tests replay their own session.
        if (!opened) return Promise.resolve(json({ detail: "no project is open" }, 409));
        return Promise.resolve(json(EMPTY_REPORT));
      case "POST /api/v1/project/close": {
        if (opened) files.set(opened.path, opened.settings); // close saves pending changes
        const closed = opened !== null;
        opened = null;
        return Promise.resolve(json({ closed }));
      }
      default:
        return Promise.resolve(json({ detail: `no fake for ${method} ${path}` }, 404));
    }
  });

  const bridge = {
    chooseToOpen: vi.fn<ProjectFilesBridge["chooseToOpen"]>(() =>
      Promise.resolve({ chosen: false as const }),
    ),
    chooseNew: vi.fn<ProjectFilesBridge["chooseNew"]>(() =>
      Promise.resolve({ chosen: false as const }),
    ),
    recent: {
      list: vi.fn(() => Promise.resolve(recent)),
      add: vi.fn((p: string, name: string) => {
        recent = [
          { path: p, name, opened_at: TIME, missing: false },
          ...recent.filter((r) => r.path !== p),
        ];
        return Promise.resolve(recent);
      }),
      remove: vi.fn((p: string) => {
        recent = recent.filter((r) => r.path !== p);
        return Promise.resolve(recent);
      }),
    },
  } satisfies ProjectFilesBridge;

  vi.stubGlobal("fetch", fetchMock);
  window.engine = { getConnection: () => Promise.resolve({ port: 50123, token: "abc" }) };
  window.projectFiles = bridge;

  return {
    files,
    recovery,
    calls,
    state,
    bridge,
    setRecent: (items: RecentItem[]) => {
      recent = items;
    },
    /** A project file on disk with default settings plus `changes`. */
    addFile: (path: string, changes: Partial<ProjectSettings> = {}) => {
      files.set(path, { ...defaultSettings(), ...changes });
    },
    callsTo: (path: string) => calls.filter((c) => c.path === path),
    settingsBodies: () =>
      calls
        .filter((c) => c.path === "/api/v1/project/settings")
        .map((c) => (c.body as { settings: ProjectSettings }).settings),
    url: (path: string) => `${BASE}${path}`,
  };
}

export function uninstallFakeProjectEngine(): void {
  delete window.engine;
  delete window.projectFiles;
  vi.unstubAllGlobals();
}
