// A drawing's DXF (spec 26 step 3, unit 6.6): the engine's file of the drawing as shown, saved
// through the desktop save dialog as "<project> – <drawing title> – <date>.dxf".
import { engineGetBytesAt } from "../../api/client";
import { useErrorStore } from "../errors/errorStore";
import { saveDrawingFile } from "../files/bridge";
import { useProjectStore } from "../project/projectStore";
import { printFileName } from "./printStore";

/** Saves the drawing's DXF; the toast text, or null (cancelled, or the reason in Messages). */
export async function exportDrawingDxf(id: string, title: string): Promise<string | null> {
  const project = useProjectStore.getState().opened?.project.settings.name ?? "";
  try {
    const bytes = await engineGetBytesAt("/api/v1/results/drawings/{drawing_id}/dxf", {
      drawing_id: id,
    });
    const saved = await saveDrawingFile(
      "dxf",
      printFileName(project, [title], new Date(), "dxf"),
      bytes,
    );
    return saved.saved ? `Saved to ${saved.path}` : null;
  } catch (error: unknown) {
    const text = error instanceof Error ? error.message : String(error);
    useErrorStore.getState().report("Drawings", `DXF not exported: ${text}`);
    return null;
  }
}
