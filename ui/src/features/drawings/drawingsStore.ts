// Member drawings (spec 26 step 2, unit 6.4a-2): the list read while the Drawings tab is shown
// and again when the project, its model revision or its results change; the open drawing read
// with it. Latest answer only. Every drawing is listed; one that includes a member the engine
// cannot draw yet carries its reason, shown in place of the sheet (founder: the others open
// with provisional marks). The chosen drawing and label last for the session.
import { create } from "zustand";
import { engineGetAt, engineGetQuery } from "../../api/client";
import type { components } from "../../api/generated/schema";

export type DrawingList = components["schemas"]["DrawingListOut"];
export type DrawingHead = components["schemas"]["DrawingHeadOut"];
export type Drawing = components["schemas"]["DrawingOut"];
export type SheetView = components["schemas"]["ViewOut"];
export type SheetItem = SheetView["items"][number];

interface DrawingsState {
  key: string | null;
  list: DrawingList | null;
  openId: string | null; // chosen by the user; the first drawing when null or gone
  drawing: Drawing | null;
  refused: string | null; // the engine's reason for the list or the drawing
  label: string | null; // the label item clicked on the sheet
  listCollapsed: boolean; // the drawing list shown as a narrow strip (session)
  fullScreen: boolean; // the sheet alone over the whole window (F; Esc or F restores)
  load: (key: string) => void;
  setListCollapsed: (collapsed: boolean) => void;
  setFullScreen: (on: boolean) => void;
  open: (id: string) => void;
  pickLabel: (id: string | null) => void;
  reset: () => void;
}

const message = (error: unknown) => (error instanceof Error ? error.message : String(error));

/** The drawing to show: the one chosen while it is still listed, else the first. */
export function shownId(list: DrawingList | null, openId: string | null): string | null {
  const ids = list?.drawings.map((d) => d.id) ?? [];
  return openId !== null && ids.includes(openId) ? openId : (ids[0] ?? null);
}

export const useDrawingsStore = create<DrawingsState>((set, get) => {
  let asked = ""; // the latest request: list key + drawing id
  const fetchDrawing = (key: string) => {
    const id = shownId(get().list, get().openId);
    const request = `${key}|${id ?? ""}`;
    asked = request;
    if (id === null) {
      set({ drawing: null });
      return;
    }
    if (get().drawing?.id !== id) set({ drawing: null, label: null, refused: null });
    const reason = get().list?.drawings.find((d) => d.id === id)?.reason ?? "";
    if (reason !== "") {
      set({ drawing: null, refused: reason });
      return;
    }
    engineGetAt("/api/v1/results/drawings/{drawing_id}", { drawing_id: id }).then(
      (drawing) => {
        if (asked === request) set({ drawing, refused: null });
      },
      (error: unknown) => {
        if (asked === request) set({ drawing: null, refused: message(error) });
      },
    );
  };
  return {
    key: null,
    list: null,
    openId: null,
    drawing: null,
    refused: null,
    label: null,
    listCollapsed: false,
    fullScreen: false,
    setListCollapsed: (listCollapsed) => set({ listCollapsed }),
    setFullScreen: (fullScreen) => set({ fullScreen }),
    load: (key) => {
      if (get().key === key) return;
      set({ key });
      asked = key;
      // engineGetQuery keeps the engine's reason (422) as the error message
      engineGetQuery("/api/v1/results/drawings", new URLSearchParams()).then(
        (list) => {
          if (get().key !== key) return;
          set({ list, refused: null });
          fetchDrawing(key);
        },
        (error: unknown) => {
          if (get().key === key) set({ list: null, drawing: null, refused: message(error) });
        },
      );
    },
    open: (id) => {
      if (shownId(get().list, get().openId) === id) return;
      set({ openId: id, label: null });
      const key = get().key;
      if (key !== null) fetchDrawing(key);
    },
    pickLabel: (label) => set({ label }),
    reset: () => {
      asked = "";
      set({
        key: null,
        list: null,
        openId: null,
        drawing: null,
        refused: null,
        label: null,
        fullScreen: false,
      });
    },
  };
});
