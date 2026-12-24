import { create } from "zustand";
import { useLayoutStore } from "../shell/layoutStore";

/** Where an error came from, shown beside it in the Errors panel. */
export type ErrorSource =
  | "Quick beam"
  | "Export PDF"
  | "Calc panel"
  | "Autosave"
  | "Project"
  | "Grids & storeys"
  | "Editor"
  | "Underlay"
  | "Model check"
  | "Loads"
  | "Analysis"
  | "Column loads"
  | "Beams"
  | "Slabs"
  | "Columns"
  | "Foundations"
  | "Bar schedule"
  | "Drawings";

export interface AppError {
  id: number;
  source: ErrorSource;
  message: string;
  /** When it was reported (ms since epoch). */
  time: number;
}

export interface ErrorState {
  /** Newest first. */
  errors: AppError[];
  /** Add an error and open the Errors panel. Errors are never shown as pop-ups. */
  report: (source: ErrorSource, message: string) => void;
  dismiss: (id: number) => void;
  /** Remove a source's errors, e.g. after that action succeeds. */
  clearSource: (source: ErrorSource) => void;
  clearAll: () => void;
}

let nextId = 1;

export const useErrorStore = create<ErrorState>()((set) => ({
  errors: [],
  report: (source, message) => {
    const error: AppError = { id: nextId++, source, message, time: Date.now() };
    set((state) => ({ errors: [error, ...state.errors] }));
    useLayoutStore.getState().openDrawer("messages");
  },
  dismiss: (id) => set((state) => ({ errors: state.errors.filter((e) => e.id !== id) })),
  clearSource: (source) =>
    set((state) => ({ errors: state.errors.filter((e) => e.source !== source) })),
  clearAll: () => set({ errors: [] }),
}));

/** Store values at start-up, for tests. */
export function resetErrorStore(): void {
  useErrorStore.setState({ errors: [] });
}
