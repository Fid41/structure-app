import { useEffect, useState } from "react";
import { engineGet } from "../../api/client";
import type { components } from "../../api/generated/schema";
import { useErrorStore } from "../errors/errorStore";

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
    const poll = async (): Promise<void> => {
      let next: SaveStatus | null;
      try {
        next = await engineGet("/api/v1/project/status");
      } catch {
        next = null;
      }
      if (cancelled) return;
      setStatus(next);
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
