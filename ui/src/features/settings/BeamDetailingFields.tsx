import { Checkbox } from "../../components/Checkbox";
import { CommitNumber, CommitSelect, type CommitResult } from "../project/CommitFields";
import { choices, numberLimits, type ProjectSettings } from "../project/settingsSchema";

type Detailing = ProjectSettings["beam_detailing"];

/** Beam detailing inputs of the building design (spec 18): link size and legs, aggregate,
 * the bar size assumed for d, the smallest and largest main bar, the gap between two layers of
 * tension bars (checked against each code's minimum), and (EC2) partitions liable to
 * damage. Choices and limits from the engine schema; a change marks results out of date. */
export function BeamDetailingFields({
  value,
  bar_mark,
  onCommit,
}: {
  value: Detailing;
  bar_mark: string;
  onCommit: (value: Detailing) => CommitResult;
}) {
  // the engine's sizes (schema enums), typed as the settings fields they fill
  const sizes = <T extends number>(field: keyof Detailing, prefix: string) =>
    choices("BeamDetailing", field).map((d) => ({ value: Number(d) as T, label: `${prefix}${d}` }));
  const legs = numberLimits("BeamDetailing", "link_legs");
  const aggregate = numberLimits("BeamDetailing", "aggregate_mm");
  const gap = numberLimits("BeamDetailing", "layer_gap_mm");
  const set = (change: Partial<Detailing>) => onCommit({ ...value, ...change });
  return (
    <fieldset className="col-span-2 grid grid-cols-2 gap-3 border-t border-border pt-3">
      <legend className="text-sm font-semibold">Beam detailing</legend>
      <CommitSelect
        label="Link size"
        value={value.link_diameter_mm}
        options={sizes<Detailing["link_diameter_mm"]>("link_diameter_mm", "φ")}
        onCommit={(v) => void set({ link_diameter_mm: v })}
      />
      <CommitSelect
        label="Link legs"
        value={value.link_legs}
        options={Array.from({ length: legs.max - legs.min + 1 }, (_, i) => ({
          value: legs.min + i,
          label: `${legs.min + i} legs`,
        }))}
        onCommit={(v) => void set({ link_legs: v })}
      />
      <CommitNumber
        label="Maximum aggregate size"
        unit="mm"
        value={value.aggregate_mm}
        min={aggregate.min}
        max={aggregate.max}
        onCommit={(v) => set({ aggregate_mm: v })}
      />
      <CommitSelect
        label="Bar size assumed for d"
        value={value.assumed_main_bar_mm}
        options={sizes<Detailing["assumed_main_bar_mm"]>("assumed_main_bar_mm", bar_mark)}
        onCommit={(v) => void set({ assumed_main_bar_mm: v })}
      />
      <CommitSelect
        label="Smallest main bar"
        value={value.min_main_bar_mm}
        options={sizes<Detailing["min_main_bar_mm"]>("min_main_bar_mm", bar_mark)}
        onCommit={(v) => void set({ min_main_bar_mm: v })}
      />
      <CommitSelect
        label="Largest main bar"
        value={value.max_main_bar_mm}
        options={sizes<Detailing["max_main_bar_mm"]>("max_main_bar_mm", bar_mark)}
        onCommit={(v) => void set({ max_main_bar_mm: v })}
      />
      <CommitNumber
        label="Gap between bar layers"
        unit="mm"
        value={value.layer_gap_mm}
        min={gap.min}
        max={gap.max}
        onCommit={(v) => set({ layer_gap_mm: v })}
      />
      <Checkbox
        label="Supports partitions liable to damage (EC2 span/depth)"
        checked={value.supports_brittle_partitions}
        onChange={(e) => void set({ supports_brittle_partitions: e.target.checked })}
      />
    </fieldset>
  );
}
