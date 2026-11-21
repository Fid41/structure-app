// The open project as the engine reports it, the recent list and the start screen's
// recovery info. Every change goes through the engine; failures go to the Errors panel.
import { create } from "zustand";
import { engineGet, enginePost } from "../../api/client";
import type { components } from "../../api/generated/schema";
import { useErrorStore } from "../errors/errorStore";
import { useLayoutStore } from "../shell/layoutStore";
import {
  addRecentProject,
  chooseNewProjectPath,
  chooseProjectToOpen,
  listRecentProjects,
  removeRecentProject,
  type RecentItem,
} from "./bridge";
import type { ProjectResponse, ProjectSettings } from "./settingsSchema";

export type RecoveryInfo = components["schemas"]["RecoveryResponse"];

export interface ProjectState {
  opened: ProjectResponse | null;
  /** Crash or backup-fallback notice from the last open, shown until dismissed. */
  notice: string | null;
  recent: RecentItem[];
  /** Lock state and snapshots per recent path (start screen). */
  recovery: Record<string, RecoveryInfo>;
  busy: boolean;
  loadCurrent: () => Promise<void>;
  refreshRecent: () => Promise<void>;
  /** Native Save dialog, then create the project with `settings`. True when created. */
  createProject: (settings: ProjectSettings) => Promise<boolean>;
  /** Open `path`, or ask with the native Open dialog when no path is given. */
  openProject: (path?: string) => Promise<boolean>;
  /** Replace `path` with a snapshot (the newest valid one when `backup` is not given). */
  recoverProject: (path: string, backup?: string) => Promise<boolean>;
  /** Ask for a project file to recover, then return its recovery info (or null). */
  chooseToRecover: () => Promise<{ path: string; info: RecoveryInfo } | null>;
  /** Apply a settings change (on commit, never per keystroke). Changes queue in order.
   * Resolves to the number of results marked out of date, or null when refused. */
  applySettings: (update: (current: ProjectSettings) => ProjectSettings) => Promise<number | null>;
  closeProject: () => Promise<boolean>;
  /** Launch with the Start screen off (unit 3.5g-3): reopen the most recent project, or stay
   * on the Start screen with a notice saying why not (missing, open in another window, the
   * engine refused it). */
  reopenLastProject: () => Promise<void>;
  /** Ctrl+S: write the open project now (autosave does it anyway). */
  saveProject: () => Promise<boolean>;
  /** Save As (unit 3.5g-1): native Save dialog, then continue in the new file. */
  saveProjectAs: () => Promise<boolean>;
  removeRecent: (path: string) => Promise<void>;
  dismissNotice: () => void;
}

function report(error: unknown): void {
  const message = error instanceof Error ? error.message : String(error);
  useErrorStore.getState().report("Project", message);
}

function isProjectResponse(value: unknown): value is ProjectResponse {
  return typeof value === "object" && value !== null && "project" in value && "path" in value;
}

async function recoveryInfo(path: string): Promise<RecoveryInfo | null> {
  try {
    return await engineGet("/api/v1/project/recovery", { path });
  } catch {
    return null; // no info shown for that row
  }
}

// Settings changes run one after another, each built from the result of the one before.
let settingsQueue: Promise<unknown> = Promise.resolve();

export const useProjectStore = create<ProjectState>()((set, get) => {
  /** A project was opened or created: show it, remember it, clear old project errors. */
  async function opened(response: ProjectResponse): Promise<void> {
    set({ opened: response, notice: response.notice ?? null });
    useErrorStore.getState().clearSource("Project");
    try {
      set({ recent: await addRecentProject(response.path, response.project.settings.name) });
    } catch (error) {
      report(error);
    }
  }

  /** The engine holds one project: an open one is closed (saving it) before another opens. */
  async function closeIfOpen(): Promise<void> {
    if (get().opened === null) return;
    await enginePost("/api/v1/project/close");
    set({ opened: null, notice: null });
  }

  async function run(action: () => Promise<boolean>): Promise<boolean> {
    if (get().busy) return false;
    set({ busy: true });
    try {
      return await action();
    } catch (error) {
      report(error);
      return false;
    } finally {
      set({ busy: false });
    }
  }

  return {
    opened: null,
    notice: null,
    recent: [],
    recovery: {},
    busy: false,

    loadCurrent: async () => {
      try {
        const current: unknown = await engineGet("/api/v1/project/current");
        // Only a project response counts (null means none is open).
        set({ opened: isProjectResponse(current) ? current : null });
      } catch {
        // Engine not reachable yet: the start screen shows; the status bar says why.
      }
    },

    refreshRecent: async () => {
      try {
        const recent = await listRecentProjects();
        set({ recent });
        const entries = await Promise.all(
          recent
            .filter((item) => !item.missing)
            .map(async (item) => [item.path, await recoveryInfo(item.path)] as const),
        );
        const recovery: Record<string, RecoveryInfo> = {};
        for (const [path, info] of entries) if (info) recovery[path] = info;
        set({ recovery });
      } catch (error) {
        report(error);
      }
    },

    createProject: (settings) =>
      run(async () => {
        const choice = await chooseNewProjectPath(settings.name);
        if (!choice.chosen) return false;
        const response = await enginePost("/api/v1/project/create", {
          path: choice.path,
          settings,
          overwrite: choice.overwrite,
        });
        await opened(response);
        useLayoutStore.getState().setMainView("projectSetup");
        return true;
      }),

    openProject: (path) =>
      run(async () => {
        let target = path;
        if (target === undefined) {
          const choice = await chooseProjectToOpen("open");
          if (!choice.chosen) return false;
          target = choice.path;
        }
        try {
          await closeIfOpen();
          await opened(await enginePost("/api/v1/project/open", { path: target }));
        } finally {
          if (path !== undefined) void get().refreshRecent(); // e.g. the file has gone
        }
        useLayoutStore.getState().setMainView("canvas");
        return true;
      }),

    recoverProject: (path, backup) =>
      run(async () => {
        const body = backup === undefined ? { path } : { path, backup };
        await closeIfOpen();
        await opened(await enginePost("/api/v1/project/recover", body));
        useLayoutStore.getState().setMainView("canvas");
        return true;
      }),

    chooseToRecover: async () => {
      try {
        const choice = await chooseProjectToOpen("recover");
        if (!choice.chosen) return null;
        const info = await engineGet("/api/v1/project/recovery", { path: choice.path });
        return { path: choice.path, info };
      } catch (error) {
        report(error);
        return null;
      }
    },

    applySettings: (update) => {
      const next = settingsQueue.then(async () => {
        const current = get().opened;
        if (!current) return null;
        const settings = update(current.project.settings);
        try {
          const response = await enginePost("/api/v1/project/settings", { settings });
          set({ opened: { ...response, notice: current.notice } });
          useErrorStore.getState().clearSource("Project");
          if (settings.name !== current.project.settings.name) {
            set({ recent: await addRecentProject(response.path, settings.name) });
          }
          return response.marked_out_of_date;
        } catch (error) {
          report(error);
          return null;
        }
      });
      settingsQueue = next;
      return next;
    },

    closeProject: () =>
      run(async () => {
        await enginePost("/api/v1/project/close");
        set({ opened: null, notice: null });
        useLayoutStore.getState().setMainView("canvas");
        void get().refreshRecent();
        return true;
      }),

    reopenLastProject: async () => {
      const last = get().recent[0];
      if (get().opened !== null || last === undefined) return;
      const name = last.path.split(/[\\/]/).pop() ?? last.path;
      const stay = (why: string) =>
        set({ notice: `Could not reopen the last project: ${why}. The Start screen is shown.` });
      if (last.missing) return stay(`${name} was not found (moved or deleted)`);
      if (get().recovery[last.path]?.lock === "in_use")
        return stay(`${name} is open in another window`);
      // A crash lock opens as usual, with the engine's recovery notice.
      if (!(await get().openProject(last.path)))
        stay(`${name} could not be opened (the reason is in the Errors panel)`);
    },

    saveProject: () =>
      run(async () => {
        const current = get().opened;
        if (current === null) return false;
        const response = await enginePost("/api/v1/project/save");
        set({ opened: { ...response, notice: null } });
        return true;
      }),

    saveProjectAs: () =>
      run(async () => {
        const current = get().opened;
        if (current === null) return false;
        const choice = await chooseNewProjectPath(current.project.settings.name, "save-as");
        if (!choice.chosen) return false;
        const response = await enginePost("/api/v1/project/save-as", {
          path: choice.path,
          overwrite: choice.overwrite,
        });
        await opened(response); // the new path tops the recent list
        return true;
      }),

    removeRecent: async (path) => {
      try {
        set({ recent: await removeRecentProject(path) });
      } catch (error) {
        report(error);
      }
    },

    dismissNotice: () => set({ notice: null }),
  };
});

/** Store values at start-up, for tests. */
export function resetProjectStore(): void {
  useProjectStore.setState({ opened: null, notice: null, recent: [], recovery: {}, busy: false });
  settingsQueue = Promise.resolve();
}
