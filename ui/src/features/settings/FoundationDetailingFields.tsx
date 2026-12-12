import { CommitNumber, CommitSelect, type CommitResult } from "../project/CommitFields";
import { choices, numberLimits, type ProjectSettings } from "../project/settingsSchema";

type Detailing = ProjectSettings["foundation_detailing"];

/** Foundation detailing of the building design (spec 22 step 1e): smallest and largest pad
 * bar and the clear gap below which neighbouring pads are warned (practice value, 300 mm).
 * Sizes and limits from the engine schema; a change marks the foundations alone. */
export function FoundationDetailingFields({
  value,
  bar_mark,
  onCommit,
}: {
  value: Detailing;
  bar_mark: string;
  onCommit: (value: Detailing) => CommitResult;
}) {
  const bars = choices("FoundationDetailing", "max_bar_mm").map((d) => ({
    value: Number(d) as Detailing["max_bar_mm"],
    label: `${bar_mark}${d}`,
  }));
  const gap = numberLimits("FoundationDetailing", "min_gap_mm");
  const set = (change: Partial<Detailing>) => onCommit({ ...value, ...change });
  return (
    <fieldset className="col-span-2 grid grid-cols-2 gap-3 border-t border-border pt-3">
      <legend className="text-sm font-semibold">Foundation detailing</legend>
      <CommitSelect
        label="Smallest foundation bar"
        value={value.min_bar_mm}
        options={bars}
        onCommit={(v) => void set({ min_bar_mm: v })}
      />
      <CommitSelect
        label="Largest foundation bar"
        value={value.max_bar_mm}
        options={bars}
        onCommit={(v) => void set({ max_bar_mm: v })}
      />
      <CommitNumber
        label="Warn when pads are closer than"
        unit="mm"
        value={value.min_gap_mm}
        min={gap.min}
        max={gap.max}
        onCommit={(v) => set({ min_gap_mm: v })}
      />
    </fieldset>
  );
}
