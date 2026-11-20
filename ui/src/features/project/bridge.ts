// Project files through the Electron preload (app/src/preload.ts): native Open/Save dialogs
// and the recent-projects list live in the main process. The renderer passes the engine
// only paths that came from here.
export type OpenChoice = { chosen: true; path: string } | { chosen: false };
/** `overwrite` is true only when the native dialog confirmed replacing this exact file. */
export type NewChoice = { chosen: true; path: string; overwrite: boolean } | { chosen: false };

export interface RecentItem {
  path: string;
  name: string;
  opened_at: string; // ISO time
  missing: boolean; // file not found at its last location
}

export interface ProjectFilesBridge {
  chooseToOpen(purpose: "open" | "recover"): Promise<OpenChoice>;
  chooseNew(name: string, purpose?: "create" | "save-as"): Promise<NewChoice>;
  recent: {
    list(): Promise<RecentItem[]>;
    add(path: string, name: string): Promise<RecentItem[]>;
    remove(path: string): Promise<RecentItem[]>;
  };
}

declare global {
  interface Window {
    projectFiles?: ProjectFilesBridge;
  }
}

const NEEDS_DESKTOP = "Project files need the desktop app";

function bridge(): ProjectFilesBridge {
  if (!window.projectFiles) throw new Error(NEEDS_DESKTOP);
  return window.projectFiles;
}

/** Native Open dialog (or the Recover dialog title). Throws outside the desktop app. */
export function chooseProjectToOpen(purpose: "open" | "recover" = "open"): Promise<OpenChoice> {
  return Promise.resolve().then(() => bridge().chooseToOpen(purpose));
}

/** Native Save dialog for a new project (or Save As), suggesting the project name. */
export function chooseNewProjectPath(
  name: string,
  purpose: "create" | "save-as" = "create",
): Promise<NewChoice> {
  return Promise.resolve().then(() =>
    purpose === "create" ? bridge().chooseNew(name) : bridge().chooseNew(name, purpose),
  );
}

/** Recent projects, newest first. Outside the desktop app the list is empty. */
export async function listRecentProjects(): Promise<RecentItem[]> {
  return window.projectFiles ? window.projectFiles.recent.list() : [];
}

export function addRecentProject(path: string, name: string): Promise<RecentItem[]> {
  return Promise.resolve().then(() => bridge().recent.add(path, name));
}

export function removeRecentProject(path: string): Promise<RecentItem[]> {
  return Promise.resolve().then(() => bridge().recent.remove(path));
}
