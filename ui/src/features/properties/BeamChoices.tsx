import type { components } from "../../api/generated/schema";
import { Input } from "../../components/Input";
import { Select } from "../../components/Select";
import { CommitText } from "../project/CommitFields";
import { numberLimits } from "../project/settingsSchema";

type Bars = components["schemas"]["BeamBars"];
type Choice = components["schemas"]["BarChoice"];
type BarsText = components["schemas"]["BeamBarsTextOut"];
type Place = "bottom" | "top_start" | "top_end";
/** A place is sent as typed text (the engine reads it) or kept as stored. */
export type BarsEdit = Record<Place, Choice | string | null>;

const PLACES: readonly [Place, string][] = [
  ["bottom", "Bottom bars"],
  ["top_start", "Top bars (start)"],
  ["top_end", "Top bars (end)"],
];
const AUTO = "";
const NO_BARS: Bars = { bottom: null, top_start: null, top_end: null };

function range({ min, max }: { min: number; max: number }): number[] {
  return Array.from({ length: max - min + 1 }, (_, i) => min + i);
}

/** The engineer's tension bars per place and link legs for the selected beam(s) (spec 18
 * steps 2b-2, 4b). Bars are typed as labels ("3Y25", "2Y25 + 1Y20", "3Y25 / 2Y16"), read
 * and checked by the engine, which also writes the text shown; empty = Auto (chosen by the
 * design). Beams whose choices differ show the fields disabled. */
export function BeamChoices({
  bars,
  texts,
  legs,
  onBars,
  onLegs,
}: {
  bars: Bars | null | undefined;
  texts: BarsText | undefined;
  legs: number | null | undefined;
  onBars: (value: BarsEdit) => Promise<boolean>;
  onLegs: (value: number | null) => Promise<boolean>;
}) {
  const legOptions = range(numberLimits("BeamDetailing", "link_legs"));
  const mixed = bars === undefined || texts === undefined;
  const current = bars ?? NO_BARS;
  return (
    <div className="flex flex-col gap-2 border-t border-border pt-3">
      <p className="text-xs text-text-muted">
        Engineer's bars, e.g. 3Y25, 2Y25 + 1Y20 or 3Y25 / 2Y16 (two layers); empty = Auto (chosen by
        the design). Checked, never replaced.
        {mixed && " The selected beams differ: select one beam to set bars."}
      </p>
      {PLACES.map(([place, label]) =>
        mixed ? (
          <Input key={place} label={label} value="—" disabled readOnly />
        ) : (
          <CommitText
            key={place}
            label={label}
            value={texts[place] ?? AUTO}
            maxLength={60}
            onCommit={(text) => {
              const edit: BarsEdit = {
                bottom: current.bottom ?? null,
                top_start: current.top_start ?? null,
                top_end: current.top_end ?? null,
                [place]: text === AUTO ? null : text,
              };
              return onBars(edit);
            }}
          />
        ),
      )}
      <Select
        label="Link legs"
        value={legs === undefined ? "mixed" : legs === null ? AUTO : String(legs)}
        options={[
          ...(legs === undefined ? [{ value: "mixed", label: "—" }] : []),
          { value: AUTO, label: "Auto" },
          ...legOptions.map((n) => ({ value: String(n), label: `${n} legs` })),
        ]}
        onChange={(event) => {
          const v = event.target.value;
          if (v !== "mixed") void onLegs(v === AUTO ? null : Number(v));
        }}
      />
    </div>
  );
}
