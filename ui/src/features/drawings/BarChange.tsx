// Changing the bars a picked drawing label stands for (spec 26 step 2, unit 6.4b-3): the engine
// says what the label is (bottom bars of a span, top bars over a support, a column's bars or link
// size on a storey, a pad's bars each way) and its override now; a change goes through the
// existing overrides as one command, on every member of the drawing's group (default) or on one
// member only (which splits the group after Re-run; the new drawing takes the edits). Slab
// labels and other bars are read-only: the engine's reason is shown.
import { useEffect, useState } from "react";
import { engineGetAt } from "../../api/client";
import type { components } from "../../api/generated/schema";
import { Select } from "../../components/Select";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { CommitText } from "../project/CommitFields";

type Target = components["schemas"]["BarTargetOut"];

const GROUP = ""; // the select's value for "every member"
const PLACEHOLDER = {
  bars: "e.g. 3Y20 (empty: the design's choice)",
  spaced: "e.g. Y16 @ 200",
  link: "e.g. 10",
  "": "",
};

export function BarChange({
  drawingId,
  itemId,
  version,
}: {
  drawingId: string;
  itemId: string;
  version: string;
}) {
  const command = useGridsStoreysStore((s) => s.command);
  const [target, setTarget] = useState<{ key: string; value: Target } | null>(null);
  const [member, setMember] = useState(GROUP);
  const key = `${drawingId}|${itemId}|${version}`;
  useEffect(() => {
    let live = true;
    engineGetAt(
      "/api/v1/results/drawings/{drawing_id}/bars",
      { drawing_id: drawingId },
      { item: itemId },
    ).then(
      (value) => live && setTarget({ key, value }),
      () => live && setTarget(null),
    );
    return () => {
      live = false;
    };
  }, [drawingId, itemId, key]);
  const shown = target?.key === key ? target.value : null;
  if (shown === null) return null;
  if (!shown.editable) return <p className="text-text-muted">{shown.reason}</p>;
  const members = shown.members;
  return (
    <div aria-label="Change bars" role="group" className="flex flex-col gap-1">
      <CommitText
        label={shown.what}
        value={shown.current}
        maxLength={200}
        onCommit={(text) =>
          command({
            type: "set_drawing_bars",
            drawing_id: drawingId,
            item_id: itemId,
            text,
            member: member === GROUP ? null : member,
          })
        }
      />
      <p className="text-text-muted">
        {shown.current === "" ? "Now the design's choice; " : ""}
        {PLACEHOLDER[shown.form]}
      </p>
      {members.length > 1 && (
        <Select
          label="Apply to"
          value={member}
          onChange={(e) => setMember(e.target.value)}
          options={[
            { value: GROUP, label: `Every member (${members.length})` },
            ...members.map((m) => ({
              value: m,
              label: `This member only: ${m} (splits the drawing)`,
            })),
          ]}
        />
      )}
    </div>
  );
}
