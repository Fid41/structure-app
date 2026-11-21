// File actions shared by the File menu and the keyboard shortcuts (unit 3.5g-1): the native
// menu and its accelerators are gone on Windows and Linux, so the renderer handles them.
import { useEffect } from "react";
import { isTyping } from "../canvas/usePanZoom";
import { useProjectStore } from "../project/projectStore";
import { useAppSettingsStore } from "../settings/appSettings";
import { useLayoutStore } from "./layoutStore";

/** New project: the open one is closed first (saving it), then the setup form opens. */
export async function newProject(): Promise<void> {
  const store = useProjectStore.getState();
  if (store.opened !== null && !(await store.closeProject())) return;
  useLayoutStore.getState().setMainView("newProject");
}

export function openProject(): void {
  void useProjectStore.getState().openProject();
}

export function saveProject(): void {
  if (useProjectStore.getState().opened !== null) void useProjectStore.getState().saveProject();
}

export function saveProjectAs(): void {
  if (useProjectStore.getState().opened !== null) void useProjectStore.getState().saveProjectAs();
}

/** The Settings window (unit 3.5g-3). */
export function openSettings(): void {
  useAppSettingsStore.getState().setOpen(true);
}

/** Ctrl+N, Ctrl+O, Ctrl+S, Ctrl+Shift+S, Ctrl+, (Settings). New/Open wait while a text
 * field has focus (its own keys); Save and Settings work anywhere. Copy, paste and select
 * all stay with the text fields. */
export function useFileShortcuts(): void {
  useEffect(() => {
    function onKeyDown(event: KeyboardEvent): void {
      if (!(event.ctrlKey || event.metaKey) || event.altKey) return;
      const key = event.key.toLowerCase();
      let action: (() => void) | null = null;
      if (key === "s") action = event.shiftKey ? saveProjectAs : saveProject;
      else if (key === "," && !event.shiftKey) action = openSettings;
      else if (!event.shiftKey && !isTyping(event.target)) {
        if (key === "n") action = () => void newProject();
        else if (key === "o") action = openProject;
      }
      if (action === null) return;
      event.preventDefault();
      action();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);
}
