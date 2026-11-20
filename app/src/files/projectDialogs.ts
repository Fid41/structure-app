// Native Open/Save dialogs for project files (spec 08 step 3). The engine accepts only
// `.mtsd` paths, and the UI passes it only paths that come from these dialogs (or from the
// recent list, which these dialogs filled). The dialog and file check are passed in so the
// rules can be tested without Electron.
import path from "node:path";

export const PROJECT_EXTENSION = ".mtsd";
const FILTERS = [{ name: "Project", extensions: ["mtsd"] }];
const FALLBACK_NAME = "project";
// Characters Windows does not allow in file names, plus control characters.
// eslint-disable-next-line no-control-regex -- control characters are what this removes
const UNSAFE = /[<>:"/\\|?*\u0000-\u001f]/g;

export interface ProjectDialogDeps {
  showOpenDialog(options: {
    title: string;
    defaultPath: string;
    filters: { name: string; extensions: string[] }[];
    properties: "openFile"[];
  }): Promise<{ canceled: boolean; filePaths: string[] }>;
  showSaveDialog(options: {
    title: string;
    defaultPath: string;
    filters: { name: string; extensions: string[] }[];
  }): Promise<{ canceled: boolean; filePath?: string }>;
  exists(filePath: string): Promise<boolean>;
  /** Folder the dialogs open in, e.g. the user's Documents folder. */
  defaultDir: string;
}

export type OpenPurpose = "open" | "recover";
export type OpenChoice = { chosen: true; path: string } | { chosen: false };
/** `overwrite` is true only when the native dialog confirmed replacing this exact file. */
export type NewChoice = { chosen: true; path: string; overwrite: boolean } | { chosen: false };

const OPEN_TITLES: Record<OpenPurpose, string> = {
  open: "Open project",
  recover: "Recover project from a snapshot",
};

export function isProjectPath(value: unknown): value is string {
  return (
    typeof value === "string" &&
    path.isAbsolute(value) &&
    value.toLowerCase().endsWith(PROJECT_EXTENSION)
  );
}

/** A plain file name ending in .mtsd, from the project name. */
export function projectFileName(name: unknown): string {
  const raw = typeof name === "string" ? name : "";
  const base = raw.replace(UNSAFE, "-").replace(/^[.\s]+|[.\s]+$/g, "") || FALLBACK_NAME;
  return base.toLowerCase().endsWith(PROJECT_EXTENSION) ? base : `${base}${PROJECT_EXTENSION}`;
}

/** Ask which project file to open (or recover). Throws if a non-project file is chosen. */
export async function chooseProjectToOpen(
  deps: ProjectDialogDeps,
  purpose: unknown,
): Promise<OpenChoice> {
  const title = purpose === "recover" ? OPEN_TITLES.recover : OPEN_TITLES.open;
  const choice = await deps.showOpenDialog({
    title,
    defaultPath: deps.defaultDir,
    filters: FILTERS,
    properties: ["openFile"],
  });
  const filePath = choice.filePaths[0];
  if (choice.canceled || !filePath) return { chosen: false };
  if (!isProjectPath(filePath)) throw new Error("Choose a project file (.mtsd)");
  return { chosen: true, path: filePath };
}

/** Ask where to create a new project. */
export async function chooseNewProjectPath(
  deps: ProjectDialogDeps,
  name: unknown,
  purpose: unknown = "create",
): Promise<NewChoice> {
  const choice = await deps.showSaveDialog({
    title: purpose === "save-as" ? "Save project as" : "Create project",
    defaultPath: path.join(deps.defaultDir, projectFileName(name)),
    filters: FILTERS,
  });
  if (choice.canceled || !choice.filePath) return { chosen: false };
  const chosen = choice.filePath;
  const withExtension = chosen.toLowerCase().endsWith(PROJECT_EXTENSION)
    ? chosen
    : `${chosen}${PROJECT_EXTENSION}`;
  if (!path.isAbsolute(withExtension)) throw new Error("Choose a folder on this computer");
  // The dialog confirmed replacing `chosen`. If the extension was added, that is a different
  // file the user never confirmed: no overwrite, and the engine refuses if it exists.
  const overwrite = withExtension === chosen && (await deps.exists(chosen));
  return { chosen: true, path: withExtension, overwrite };
}
