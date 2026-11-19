// Native Open dialog for a DXF underlay (spec 11 step 2). "All files" is offered too, so a
// DWG can be picked: the engine then explains "use Save As DXF in AutoCAD". The engine checks
// the file; this only makes sure the renderer gets an absolute path from the dialog.
import path from "node:path";

const FILTERS = [
  { name: "DXF drawing", extensions: ["dxf"] },
  { name: "All files", extensions: ["*"] },
];

export interface UnderlayDialogDeps {
  showOpenDialog(options: {
    title: string;
    defaultPath: string;
    filters: { name: string; extensions: string[] }[];
    properties: "openFile"[];
  }): Promise<{ canceled: boolean; filePaths: string[] }>;
  /** Folder the dialog opens in, e.g. the user's Documents folder. */
  defaultDir: string;
}

export type DrawingChoice = { chosen: true; path: string } | { chosen: false };

/** Ask which drawing to import as an underlay. */
export async function chooseUnderlayDrawing(deps: UnderlayDialogDeps): Promise<DrawingChoice> {
  const choice = await deps.showOpenDialog({
    title: "Import DXF underlay",
    defaultPath: deps.defaultDir,
    filters: FILTERS,
    properties: ["openFile"],
  });
  const filePath = choice.filePaths[0];
  if (choice.canceled || !filePath) return { chosen: false };
  if (!path.isAbsolute(filePath)) throw new Error("Choose a drawing file");
  return { chosen: true, path: filePath };
}
