// The drawings print dialog (spec 26 step 3, unit 6.5c-2). On open it reads the drawing list
// and asks the engine to check every drawing on the paper (the same layout and refusal rule
// as the print): each row is printable, or disabled with the print's own reason. Default
// ticks: from the Drawings page the open drawing; from Reports every printable drawing
// (founder). The paper size lasts for the session.
import { create } from "zustand";
import { engineGet, enginePost, enginePostPdf } from "../../api/client";
import type { components } from "../../api/generated/schema";
import { useDrawingsStore, shownId, type DrawingHead } from "./drawingsStore";

export type Paper = "A3" | "A4";
export type PrintCheck = components["schemas"]["PrintCheckOut"];
export type PrintRow = PrintCheck["drawings"][number];
export type PrintOrigin = "drawings" | "reports";

interface PrintState {
  open: boolean;
  origin: PrintOrigin;
  paper: Paper;
  heads: DrawingHead[];
  check: PrintCheck | null;
  selected: string[];
  error: string | null;
  openDialog: (origin: PrintOrigin) => void;
  close: () => void;
  setPaper: (paper: Paper) => void;
  toggle: (id: string) => void;
  selectAll: (all: boolean) => void;
  pdf: () => Promise<Uint8Array>;
  zip: () => Promise<Uint8Array>;
}

const message = (error: unknown) => (error instanceof Error ? error.message : String(error));
const printable = (check: PrintCheck | null) =>
  new Set(check?.drawings.filter((r) => r.printable).map((r) => r.drawing_id) ?? []);

export const usePrintStore = create<PrintState>((set, get) => {
  let asked = 0; // the latest check
  /** The ticked drawings in the list's order. */
  const ticked = () =>
    get()
      .heads.map((h) => h.id)
      .filter((id) => get().selected.includes(id));
  const runCheck = (first: boolean) => {
    const ids = get().heads.map((h) => h.id);
    const request = ++asked;
    set({ check: null, error: null });
    if (ids.length === 0) return;
    enginePost("/api/v1/results/drawings/print-check", {
      drawing_ids: ids,
      paper: get().paper,
    }).then(
      (check) => {
        if (request !== asked) return;
        const ok = printable(check);
        if (first) {
          const shown = shownId(
            useDrawingsStore.getState().list,
            useDrawingsStore.getState().openId,
          );
          const wanted = get().origin === "drawings" ? (shown === null ? [] : [shown]) : [...ok];
          set({ check, selected: wanted.filter((id) => ok.has(id)) });
        } else {
          set({ check, selected: get().selected.filter((id) => ok.has(id)) });
        }
      },
      (error: unknown) => {
        if (request === asked) set({ error: message(error) });
      },
    );
  };
  return {
    open: false,
    origin: "drawings",
    paper: "A3",
    heads: [],
    check: null,
    selected: [],
    error: null,
    openDialog: (origin) => {
      set({ open: true, origin, heads: [], check: null, selected: [], error: null });
      const request = ++asked;
      engineGet("/api/v1/results/drawings").then(
        (list) => {
          if (request !== asked) return;
          set({ heads: list.drawings });
          runCheck(true);
        },
        (error: unknown) => {
          if (request === asked) set({ error: message(error) });
        },
      );
    },
    close: () => {
      asked++;
      set({ open: false });
    },
    setPaper: (paper) => {
      if (paper === get().paper) return;
      set({ paper });
      if (get().open && get().heads.length > 0) runCheck(false);
    },
    toggle: (id) => {
      if (!printable(get().check).has(id)) return;
      const selected = get().selected;
      set({
        selected: selected.includes(id) ? selected.filter((s) => s !== id) : [...selected, id],
      });
    },
    selectAll: (all) => set({ selected: all ? [...printable(get().check)] : [] }),
    pdf: () =>
      enginePostPdf("/api/v1/results/drawings.pdf", { drawing_ids: ticked(), paper: get().paper }),
    zip: () => enginePostPdf("/api/v1/results/drawings.zip", { drawing_ids: ticked() }),
  };
});

/** "<project> – drawings – <date>.pdf", or the drawing's title when only one is printed. */
export function printFileName(
  project: string,
  titles: string[],
  today: Date,
  extension = "pdf",
): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  const date = `${today.getFullYear()}-${pad(today.getMonth() + 1)}-${pad(today.getDate())}`;
  const what = titles.length === 1 ? (titles[0] ?? "drawings") : "drawings";
  return `${project || "project"} – ${what} – ${date}.${extension}`;
}
