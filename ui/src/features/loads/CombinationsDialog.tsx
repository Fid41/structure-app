// The load combinations used (spec 14 step 2b), read-only: the design code's combinations for
// the ticked load types, each factor with the code's working ("γQ·ψ0 = 1.5 × 0.5 = 0.75"),
// the clause, and the concrete unit weight used for self-weight. All text from the engine.
import { Button } from "../../components/Button";
import { Modal } from "../../components/Modal";
import { useLoadsStore } from "./loadsStore";

export function CombinationsDialog() {
  const open = useLoadsStore((s) => s.dialog === "combinations");
  const setDialog = useLoadsStore((s) => s.setDialog);
  const combinations = useLoadsStore((s) => s.combinations);
  if (!open || combinations === null) return null;
  const types = combinations.load_types.filter((t) => t.selected);
  const close = () => setDialog(null);
  return (
    <Modal
      open
      onOpenChange={(next) => !next && close()}
      title="Load combinations"
      description={`${combinations.code_label}; generated for the ticked load types. Self-weight uses ${String(combinations.concrete_unit_weight_kN_per_m3)} kN/m³.`}
      footer={<Button onClick={close}>Close</Button>}
    >
      <div className="max-h-[60vh] overflow-auto">
        <table className="w-full text-left text-xs">
          <caption className="sr-only">Load combinations</caption>
          <thead className="text-text-muted">
            <tr>
              <th scope="col" className="py-1 pr-2">
                Combination
              </th>
              {types.map((t) => (
                <th key={t.id} scope="col" className="py-1 pr-2">
                  {t.name}
                </th>
              ))}
              <th scope="col" className="py-1">
                Clause
              </th>
            </tr>
          </thead>
          <tbody>
            {combinations.combinations.map((c) => (
              <tr key={c.name} className="border-t border-border align-top">
                <th scope="row" className="py-1 pr-2 font-normal">
                  {c.name}
                </th>
                {types.map((t) => (
                  <td key={t.id} className="py-1 pr-2 font-mono tabular-nums">
                    {c.factors.find((f) => f.load_type === t.id)?.text ?? "–"}
                  </td>
                ))}
                <td className="py-1 text-text-muted">{c.clause}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Modal>
  );
}
