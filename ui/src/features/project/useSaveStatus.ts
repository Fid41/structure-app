import { useEffect, useState } from "react";
import { engineGet } from "../../api/client";
import type { components } from "../../api/generated/schema";
import { useErrorStore } from "../errors/errorStore";
import { useProjectStore } from "./projectStore";

export type SaveStatus = components["schemas"]["SaveStatusResponse"];

/** How often the status bar asks the engine for the autosave state. */
export const SAVE_STATUS_POLL_MS = 1_000;

/** The engine's autosave state, polled; null until the first answer or when the engine is
 * not reachable. A new autosave failure goes to the Errors panel once; a later successful
 * save clears it. */
export function useSaveStatus(): SaveStatus | null {
  const [status, setStatus] = useState<SaveStatus | null>(null);

  useEffect(() => {
    let cancelled = false;
    let lastError: string | null = null;
    let resynced = false; // one resync per mismatch
    const poll = async (): Promise<void> => {
      let next: SaveStatus | null;
      try {
        next = await engineGet("/api/v1/project/status");
      } catch {
        next = null;
      }
      if (cancelled) return;
      setStatus(next);
      // The engine holds a project the page does not show (e.g. after a page reload): load
      // it, so the screen and the engine agree (opening another would be refused anyway).
      const project = useProjectStore.getState();
      const mismatch =
        next !== null && next.state !== "closed" && project.opened === null && !project.busy;
      if (mismatch && !resynced) void project.loadCurrent();
      resynced = mismatch;
      const errors = useErrorStore.getState();
      if (next?.state === "error" && next.message && next.message !== lastError) {
        errors.clearSource("Autosave");
        errors.report("Autosave", next.message);
      }
      if (next?.state === "saved") errors.clearSource("Autosave");
      lastError = next?.state === "error" ? (next.message ?? null) : null;
    };
    void poll();
    const timer = setInterval(() => void poll(), SAVE_STATUS_POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, []);

  return status;
}
