// Suggestion buttons of a stored design (beams spec 18, slabs spec 19): the engine sends each
// suggestion's edit; a click applies it as one undoable command, or opens the setting it
// changes (project setup for a grade, the Settings window for slab bar sizes).
import type { components } from "../../api/generated/schema";
import { useToast } from "../../components/toastContext";
import type { Suggestion } from "../calc-panel/types";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { openField } from "../ribbon/ribbonTabs";
import { useAppSettingsStore } from "../settings/appSettings";

type JsonValue = components["schemas"]["JsonValue"];

/** The project setup field a grade suggestion opens, by its label. */
const SETUP_LABELS: Record<string, string> = {
  "bs8110.fcu_MPa": "Concrete fcu",
  "ec2.fck_MPa": "Concrete fck",
};
/** Settings window fields (This project), by their label. */
const SETTINGS_LABELS: Record<string, string> = {
  "slab_detailing.max_bar_mm": "Largest slab bar",
};

interface SetProperty {
  kind: "set_property";
  element_ids: string[];
  field: string;
  value: JsonValue;
}
interface OpenSetting {
  kind: "settings";
  field: string;
}

function asAction(value: unknown): SetProperty | OpenSetting | null {
  if (typeof value !== "object" || value === null || !("kind" in value)) return null;
  if (value.kind === "set_property" || value.kind === "settings") {
    return value as SetProperty | OpenSetting;
  }
  return null;
}

function focusLabel(label: string): void {
  requestAnimationFrame(() => {
    const found = [...document.querySelectorAll("label")].find((l) =>
      (l.textContent ?? "").startsWith(label),
    );
    const id = found?.htmlFor;
    if (id) document.getElementById(id)?.focus();
  });
}

/** Applies the engine's action of suggestion `index` (the same order as the design's
 * suggestions); `actions` are the stored suggestions with their actions. */
export function useApplySuggestion(actions: readonly { action?: unknown }[]) {
  const command = useGridsStoreysStore((s) => s.command);
  const toast = useToast();
  return (suggestion: Suggestion, index: number) => {
    const action = asAction(actions[index]?.action);
    if (action?.kind === "settings") {
      const setting = SETTINGS_LABELS[action.field];
      if (setting) {
        useAppSettingsStore.getState().setOpen(true);
        focusLabel(setting);
      } else openField("projectSetup", SETUP_LABELS[action.field] ?? action.field);
      return;
    }
    if (action?.kind !== "set_property") return;
    const { element_ids: ids, field, value } = action;
    void command({ type: "set_property", ids, field, value }).then((ok) => {
      if (ok) toast({ tone: "info", message: `Applied: ${suggestion.message} (Ctrl+Z undoes)` });
    });
  };
}
