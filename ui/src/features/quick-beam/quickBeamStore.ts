import { create } from "zustand";
import { enginePost, EngineRequestError } from "../../api/client";
import type { components } from "../../api/generated/schema";
import {
  applySuggestion,
  initialValues,
  suggestionField,
  toRequest,
  type QuickBeamFormValues,
  type QuickBeamResponse,
} from "./formModel";

type Suggestion = components["schemas"]["SuggestionModel"];

export interface QuickBeamState {
  values: QuickBeamFormValues;
  /** Fields filled by a suggestion and not edited since: field → suggestion message. */
  highlights: Record<string, string>;
  /** Last engine result; kept until the next successful submit. */
  result: QuickBeamResponse | null;
  /** True when the form changed after `result` was returned (result is out of date). */
  changedSinceResult: boolean;
  submitting: boolean;
  /** Required fields left empty, or the engine's error message, from the last submit. */
  missing: string[];
  error: string | null;
  /** Replace the values after a user edit; clears the highlight of the edited field. */
  edit: (values: QuickBeamFormValues, field?: string) => void;
  /** Replace all values (Load example, reset); clears every highlight. */
  load: (values: QuickBeamFormValues) => void;
  /** Fill the suggestion's field and highlight it. Does NOT re-run. Returns false when the
   * form has no field for the suggestion. */
  suggest: (suggestion: Suggestion) => boolean;
  submit: () => Promise<void>;
}

export const useQuickBeamStore = create<QuickBeamState>()((set, get) => ({
  values: initialValues(),
  highlights: {},
  result: null,
  changedSinceResult: false,
  submitting: false,
  missing: [],
  error: null,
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
      set({ missing: built.missing, error: null });
      return;
    }
    set({ submitting: true, missing: [], error: null });
    try {
      const result = await enginePost("/api/v1/quick/beam", built.request);
      set({ result, submitting: false, changedSinceResult: false, highlights: {} });
    } catch (error: unknown) {
      const message =
        error instanceof EngineRequestError || error instanceof Error
          ? error.message
          : String(error);
      set({ submitting: false, error: message });
    }
  },
}));

/** Store values at start-up, for tests. */
export function resetQuickBeamStore(): void {
  useQuickBeamStore.setState({
    values: initialValues(),
    highlights: {},
    result: null,
    changedSinceResult: false,
    submitting: false,
    missing: [],
    error: null,
  });
}
