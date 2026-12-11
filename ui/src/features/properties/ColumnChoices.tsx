import type { components } from "../../api/generated/schema";
import { Button } from "../../components/Button";
import { Select } from "../../components/Select";
import { useEditorStore } from "../editor/editorStore";
import { CommitText } from "../project/CommitFields";
import { choices } from "../project/settingsSchema";

type Column = components["schemas"]["Column"];
type Storey = { id: string; name: string };
/** storey id → typed bars label (the engine reads it), link size, or null = Auto */
export type StoreyEdit = Record<string, string | number | null>;

const AUTO = "";

/** The storeys a column spans, lowest first. */
function spanned(column: Column, storeys: readonly Storey[]): Storey[] {
  const ids = storeys.map((s) => s.id);
  const a = ids.indexOf(column.storey_from);
  const b = ids.indexOf(column.storey_to);
  return storeys.slice(Math.min(a, b), Math.max(a, b) + 1);
}

/** The engineer's bars and link size of one column, per storey (spec 20 step 2d; founder:
 * column steel steps down the height): shown for the current storey (else the lowest the
 * column spans), with "Apply to all storeys". Bars are typed as a label ("8Y20"), read and
 * checked by the engine; empty = Auto (chosen by the design). */
export function ColumnChoices({
  column,
  storeys,
  barMark,
  onBars,
  onLink,
}: {
  column: Column;
  storeys: readonly Storey[];
  barMark: string;
  onBars: (value: StoreyEdit) => Promise<boolean>;
  onLink: (value: StoreyEdit) => Promise<boolean>;
}) {
  const current = useEditorStore((s) => s.currentStoreyId);
  const span = spanned(column, storeys);
  const storey = span.find((s) => s.id === current) ?? span[0];
  if (storey === undefined) return null;
  const given = column.bars?.find((b) => b.storey_id === storey.id);
  const text = given ? `${given.count}${barMark}${given.diameter_mm}` : AUTO;
  const link = column.link_mm?.find((l) => l.storey_id === storey.id)?.link_mm ?? null;
  const links = choices("ColumnDetailing", "link_mm").map((d) => ({
    value: String(d),
    label: `${d} mm`,
  }));
  const all = (value: string | number | null): StoreyEdit =>
    Object.fromEntries(span.map((s) => [s.id, value]));
  return (
    <div className="flex flex-col gap-2 border-t border-border pt-3">
      <p className="text-xs text-text-muted">
        At {storey.name}: engineer's bars, e.g. 8Y20; empty = Auto (chosen by the design). Checked,
        never replaced.
      </p>
      <div className="flex items-end gap-2">
        <CommitText
          label={`Bars at ${storey.name}`}
          value={text}
          maxLength={20}
          onCommit={(t) => onBars({ [storey.id]: t === AUTO ? null : t })}
        />
        {span.length > 1 && (
          <Button
            aria-label="Apply bars to all storeys"
            onClick={() => void onBars(all(text === AUTO ? null : text))}
          >
            Apply to all storeys
          </Button>
        )}
      </div>
      <div className="flex items-end gap-2">
        <Select
          label={`Link size at ${storey.name}`}
          value={link === null ? AUTO : String(link)}
          options={[{ value: AUTO, label: "Auto" }, ...links]}
          onChange={(event) => {
            const v = event.target.value;
            void onLink({ [storey.id]: v === AUTO ? null : Number(v) });
          }}
        />
        {span.length > 1 && (
          <Button
            aria-label="Apply link size to all storeys"
            onClick={() => void onLink(all(link))}
          >
            Apply to all storeys
          </Button>
        )}
      </div>
    </div>
  );
}
