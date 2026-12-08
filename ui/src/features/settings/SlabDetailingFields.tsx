import { CommitSelect, type CommitResult } from "../project/CommitFields";
import { choices, type ProjectSettings } from "../project/settingsSchema";

type Detailing = ProjectSettings["slab_detailing"];
type Size = Detailing["assumed_bar_mm"];

/** Slab detailing of the building design (spec 19): the bar size assumed for d and the
 * smallest and largest slab bar. Sizes from the engine schema (Y20 only when allowed); the
 * engine refuses a largest bar below the smallest. A change marks results out of date. */
export function SlabDetailingFields({
  value,
  bar_mark,
  onCommit,
}: {
  value: Detailing;
  bar_mark: string;
  onCommit: (value: Detailing) => CommitResult;
}) {
  const sizes = choices("SlabDetailing", "max_bar_mm").map((d) => ({
    value: Number(d) as Size,
    label: `${bar_mark}${d}`,
  }));
  const set = (change: Partial<Detailing>) => void onCommit({ ...value, ...change });
  return (
    <fieldset className="col-span-2 grid grid-cols-2 gap-3 border-t border-border pt-3">
      <legend className="text-sm font-semibold">Slab detailing</legend>
      <CommitSelect
        label="Slab bar assumed for d"
        value={value.assumed_bar_mm}
        options={sizes}
        onCommit={(v) => set({ assumed_bar_mm: v })}
      />
      <CommitSelect
        label="Smallest slab bar"
        value={value.min_bar_mm}
        options={sizes}
        onCommit={(v) => set({ min_bar_mm: v })}
      />
      <CommitSelect
        label="Largest slab bar"
        value={value.max_bar_mm}
        options={sizes}
        onCommit={(v) => set({ max_bar_mm: v })}
      />
    </fieldset>
  );
}
