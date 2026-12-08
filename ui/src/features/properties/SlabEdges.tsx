import type { components } from "../../api/generated/schema";
import { Select } from "../../components/Select";

type Edge = components["schemas"]["SlabEdgeOut"];
type Override = components["schemas"]["EdgeOverride"];
type Choice = "auto" | Override["condition"];

const OPTIONS: { value: Choice; label: string }[] = [
  { value: "auto", label: "Auto" },
  { value: "continuous", label: "Continuous" },
  { value: "discontinuous", label: "Discontinuous" },
];

/** The four edges of one slab in a rectangular panel (spec 19 step 2 overrides, step 3b-2):
 * Auto keeps what the engine detected (shown with its reason), Continuous or Discontinuous
 * overrides it. An override is kept per beam or wall of the side, so a side of two members
 * gets the same condition on both. One undoable command per change; a change marks the
 * slab out of date. */
export function SlabEdges({
  edges,
  overrides,
  caseText,
  onCommit,
}: {
  edges: readonly Edge[];
  overrides: readonly Override[];
  caseText: string | null | undefined;
  onCommit: (value: Override[]) => Promise<boolean>;
}) {
  const choiceOf = (edge: Edge): Choice =>
    overrides.find((o) => edge.members.includes(o.member_id))?.condition ?? "auto";
  const change = (edge: Edge, choice: Choice) => {
    const others = overrides.filter((o) => !edge.members.includes(o.member_id));
    const mine =
      choice === "auto" ? [] : edge.members.map((m) => ({ member_id: m, condition: choice }));
    void onCommit([...others, ...mine]);
  };
  return (
    <fieldset className="flex flex-col gap-2 border-t border-border pt-3">
      <legend className="text-sm font-semibold">Edges</legend>
      {caseText && <p className="text-xs text-text-muted">{caseText}</p>}
      {edges.map((edge) => {
        const name = `Edge ${edge.members.join(" + ") || "(none)"} (${edge.is_short ? "short" : "long"})`;
        return (
          <div key={edge.members.join("+")} className="flex flex-col gap-0.5">
            <Select
              label={name}
              value={choiceOf(edge)}
              options={OPTIONS}
              disabled={edge.members.length === 0}
              onChange={(e) => change(edge, e.target.value as Choice)}
            />
            <p className="text-xs text-text-muted">
              Detected: {edge.detected} ({edge.reason}); designed {edge.condition}
            </p>
          </div>
        );
      })}
    </fieldset>
  );
}
