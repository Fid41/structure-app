// Load types (spec 14 step 2a): tick the load types the project uses. Dead is always on
// (self-weight is automatic); wind is a toggle only, calculated in spec 16. The engine
// refuses to untick a type that loads use; its message goes to the Messages tab and the
// tick stays as the engine has it. The concrete unit weight is shown read-only: it is a
// project setting (Settings window).
import { Button } from "../../components/Button";
import { Checkbox } from "../../components/Checkbox";
import { Modal } from "../../components/Modal";
import { useAppSettingsStore } from "../settings/appSettings";
import { useLoadsStore } from "./loadsStore";

export function LoadTypesDialog() {
  const open = useLoadsStore((s) => s.dialog === "types");
  const setDialog = useLoadsStore((s) => s.setDialog);
  const combinations = useLoadsStore((s) => s.combinations);
  const command = useLoadsStore((s) => s.command);
  if (!open || combinations === null) return null;
  const types = combinations.load_types;
  const toggle = (id: string, on: boolean) => {
    const selected = types.filter((t) => (t.id === id ? on : t.selected)).map((t) => t.id);
    void command({ type: "set_load_types", selected });
  };
  return (
    <Modal
      open
      onOpenChange={(next) => !next && setDialog(null)}
      title="Load types"
      description="Combinations are generated from the design code for the ticked types."
      footer={<Button onClick={() => setDialog(null)}>Close</Button>}
    >
      <fieldset className="flex flex-col gap-1 text-sm">
        <legend className="sr-only">Load types</legend>
        {types.map((t) => (
          <div key={t.id} className="flex items-baseline gap-2">
            <Checkbox
              label={t.name}
              checked={t.selected}
              disabled={t.required}
              onChange={(event) => toggle(t.id, event.target.checked)}
            />
            <span className="text-xs text-text-muted">
              {t.required
                ? "always (self-weight is automatic)"
                : t.id === "wind"
                  ? "calculated in spec 16, not entered"
                  : ""}
            </span>
          </div>
        ))}
      </fieldset>
      <p className="flex items-center gap-2 text-sm">
        <span>
          Concrete unit weight {String(combinations.concrete_unit_weight_kN_per_m3)} kN/m³
          {combinations.concrete_unit_weight_is_default
            ? ` (${combinations.code_label} default)`
            : ""}
        </span>
        <Button
          onClick={() => {
            setDialog(null);
            useAppSettingsStore.getState().setOpen(true);
          }}
        >
          Change in Settings
        </Button>
      </p>
    </Modal>
  );
}
