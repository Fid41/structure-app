import { create } from "zustand";
import { enginePost, EngineRequestError } from "../../api/client";
import { useErrorStore } from "../errors/errorStore";
import type { components } from "../../api/generated/schema";
import {
  applySuggestion,
  initialValues,
  suggestionField,
  toRequest,
  type QuickBeamFormValues,
  type QuickBeamRequest,
  type QuickBeamResponse,
} from "./formModel";

type Suggestion = components["schemas"]["SuggestionModel"];
export type SheetHeader = components["schemas"]["SheetHeaderIn"];
export type SheetDetail = NonNullable<components["schemas"]["CalcSheetRequest"]["detail"]>;

/** Calc sheet header fields typed in the export dialog; kept for the session only. */
export interface SheetSettings {
  header: Required<SheetHeader>;
  detail: SheetDetail;
}

export function initialSheetSettings(): SheetSettings {
  return {
    header: {
      job_number: "",
      project: "",
      made_by: "",
      checked_by: "",
      date: "",
      revision: "",
      company: "",
    },
    detail: "standard",
  };
}

export interface QuickBeamState {
  values: QuickBeamFormValues;
  /** Fields filled by a suggestion and not edited since: field → suggestion message. */
  highlights: Record<string, string>;
  /** Last engine result; kept until the next successful submit. */
  result: QuickBeamResponse | null;
  /** The request that produced `result`; the calc sheet export re-runs exactly this. */
  resultRequest: QuickBeamRequest | null;
  sheet: SheetSettings;
  /** The Export PDF dialog is open (opened from the calc panel or the top bar). */
  exportOpen: boolean;
  /** True when the form changed after `result` was returned (result is out of date). */
  changedSinceResult: boolean;
  submitting: boolean;
  /** Required fields left empty in the last submit. Engine errors go to the Errors panel. */
  missing: string[];
  /** Replace the values after a user edit; clears the highlight of the edited field. */
  edit: (values: QuickBeamFormValues, field?: string) => void;
  /** Replace all values (Load example, reset); clears every highlight. */
  load: (values: QuickBeamFormValues) => void;
  /** Fill the suggestion's field and highlight it. Does NOT re-run. Returns false when the
   * form has no field for the suggestion. */
  suggest: (suggestion: Suggestion) => boolean;
  /** Runs the design; true when the engine returned a result. */
  submit: () => Promise<boolean>;
  setSheet: (sheet: SheetSettings) => void;
  setExportOpen: (open: boolean) => void;
}

export const useQuickBeamStore = create<QuickBeamState>()((set, get) => ({
  values: initialValues(),
  highlights: {},
  result: null,
  resultRequest: null,
  sheet: initialSheetSettings(),
  changedSinceResult: false,
  submitting: false,
  missing: [],
  setSheet: (sheet) => set({ sheet }),
  exportOpen: false,
  setExportOpen: (open) => set({ exportOpen: open }),
  edit: (values, field) =>
    set((state) => {
      const highlights = Object.fromEntries(
        Object.entries(state.highlights).filter(([key]) => key !== field),
      );
      return { values, highlights, changedSinceResult: state.result !== null };
    }),
  load: (values) =>
    set((state) => ({ values, highlights: {}, changedSinceResult: state.result !== null })),
  suggest: (suggestion) => {
    const state = get();
    const values = applySuggestion(state.values, suggestion);
    const field = suggestionField(suggestion);
    if (values === null || field === null) return false;
    set({
      values,
      highlights: { ...state.highlights, [field]: suggestion.message },
      changedSinceResult: state.result !== null,
    });
    return true;
  },
  submit: async () => {
    const built = toRequest(get().values);
    if (!built.ok) {
      set({ missing: built.missing });
      return false;
    }
    set({ submitting: true, missing: [] });
    try {
      const result = await enginePost("/api/v1/quick/beam", built.request);
      set({
        result,
        resultRequest: built.request,
        submitting: false,
        changedSinceResult: false,
        highlights: {},
      });
      useErrorStore.getState().clearSource("Quick beam");
      return true;
    } catch (error: unknown) {
      const message =
        error instanceof EngineRequestError || error instanceof Error
          ? error.message
          : String(error);
      set({ submitting: false });
      useErrorStore.getState().report("Quick beam", message);
      return false;
    }
  },
}));

/** Store values at start-up, for tests. */
export function resetQuickBeamStore(): void {
  useQuickBeamStore.setState({
    values: initialValues(),
    highlights: {},
    result: null,
    resultRequest: null,
    sheet: initialSheetSettings(),
    exportOpen: false,
    changedSinceResult: false,
    submitting: false,
    missing: [],
  });
}
