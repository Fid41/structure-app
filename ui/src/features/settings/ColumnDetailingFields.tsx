import { CommitNumber, CommitSelect, type CommitResult } from "../project/CommitFields";
import { choices, numberLimits, type ProjectSettings } from "../project/settingsSchema";

type Detailing = ProjectSettings["column_detailing"];

/** Column detailing of the building design (spec 20 step 2d): smallest and largest column
 * bar, link size, maximum aggregate and, for EC2, the effective creep ratio φef. Sizes and
 * limits from the engine schema; a change marks the columns alone out of date. */
export function ColumnDetailingFields({
  value,
  bar_mark,
  ec2,
  onCommit,
}: {
  value: Detailing;
  bar_mark: string;
  ec2: boolean;
  onCommit: (value: Detailing) => CommitResult;
}) {
  const bars = choices("ColumnDetailing", "max_bar_mm").map((d) => ({
    value: Number(d) as Detailing["max_bar_mm"],
    label: `${bar_mark}${d}`,
  }));
  const links = choices("ColumnDetailing", "link_mm").map((d) => ({
    value: Number(d) as Detailing["link_mm"],
    label: `${d} mm`,
  }));
  const aggregate = numberLimits("ColumnDetailing", "aggregate_mm");
  const creep = numberLimits("ColumnDetailing", "creep_ratio");
  const set = (change: Partial<Detailing>) => onCommit({ ...value, ...change });
  return (
    <fieldset className="col-span-2 grid grid-cols-2 gap-3 border-t border-border pt-3">
      <legend className="text-sm font-semibold">Column detailing</legend>
      <CommitSelect
        label="Smallest column bar"
        value={value.min_bar_mm}
        options={bars}
        onCommit={(v) => void set({ min_bar_mm: v })}
      />
      <CommitSelect
        label="Largest column bar"
        value={value.max_bar_mm}
        options={bars}
        onCommit={(v) => void set({ max_bar_mm: v })}
      />
      <CommitSelect
        label="Column link size"
        value={value.link_mm}
        options={links}
        onCommit={(v) => void set({ link_mm: v })}
      />
      <CommitNumber
        label="Column maximum aggregate"
        unit="mm"
        value={value.aggregate_mm}
        min={aggregate.min}
        max={aggregate.max}
        onCommit={(v) => set({ aggregate_mm: v })}
      />
      {ec2 && (
        <CommitNumber
          label="Effective creep ratio φef"
          unit=""
          value={value.creep_ratio}
          min={creep.min}
          max={creep.max}
          onCommit={(v) => set({ creep_ratio: v })}
        />
      )}
    </fieldset>
  );
}
