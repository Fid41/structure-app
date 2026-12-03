import { useState } from "react";
import type { components } from "../../api/generated/schema";
import { Select } from "../../components/Select";
import { useProjectStore } from "../project/projectStore";
import { choices, numberLimits } from "../project/settingsSchema";

type Bars = components["schemas"]["BeamBars"];
type Choice = components["schemas"]["BarChoice"];
type Place = "bottom" | "top_start" | "top_end";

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
 * step 2b-2): Auto = the design chooses. Counts, sizes and legs are the engine's choices; the
 * design checks what is chosen and never replaces it. Beams whose choices differ show "—". */
export function BeamChoices({
  bars,
  legs,
  onBars,
  onLegs,
}: {
  bars: Bars | null | undefined;
  legs: number | null | undefined;
  onBars: (value: Bars) => Promise<boolean>;
  onLegs: (value: number | null) => Promise<boolean>;
}) {
  const mark = useProjectStore((s) => s.opened?.project.settings.bar_mark ?? "Y");
  // the engine's bar sizes (its schema enum)
  const sizes = choices("BarChoice", "diameter_mm").map(Number) as Choice["diameter_mm"][];
  const counts = range(numberLimits("BarChoice", "count"));
  const legOptions = range(numberLimits("BeamDetailing", "link_legs"));
  const mixed = bars === undefined;
  const current = bars ?? NO_BARS;
  return (
    <div className="flex flex-col gap-2 border-t border-border pt-3">
      <p className="text-xs text-text-muted">
        Engineer's choices (Auto: chosen by the design; checked, never replaced)
        {mixed && ": the selected beams differ, select one beam to set bars"}
      </p>
      {PLACES.map(([place, label]) => (
        <BarRow
          key={place}
          label={label}
          value={mixed ? undefined : current[place]}
          disabled={mixed}
          mark={mark}
          counts={counts}
          sizes={sizes}
          onCommit={(choice) => onBars({ ...current, [place]: choice })}
        />
      ))}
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

/** Count and size; nothing is sent until both are chosen (or Auto). */
function BarRow({
  label,
  value,
  disabled,
  mark,
  counts,
  sizes,
  onCommit,
}: {
  label: string;
  value: Choice | null | undefined;
  disabled: boolean;
  mark: string;
  counts: number[];
  sizes: Choice["diameter_mm"][];
  onCommit: (choice: Choice | null) => Promise<boolean>;
}) {
  const [count, setCount] = useState<string>(value ? String(value.count) : AUTO);
  const [size, setSize] = useState<string>(value ? String(value.diameter_mm) : AUTO);
  const [shown, setShown] = useState(value);
  if (shown !== value) {
    setShown(value);
    setCount(value ? String(value.count) : AUTO);
    setSize(value ? String(value.diameter_mm) : AUTO);
  }
  const send = (c: string, d: string) => {
    if (c === AUTO) {
      if (value) void onCommit(null);
      return;
    }
    const diameter = sizes.find((x) => String(x) === d);
    if (diameter === undefined) return;
    // one layer of one size here; two layers and mixed sizes come in spec 18 step 4b
    const choice: Choice = { count: Number(c), diameter_mm: diameter, extra_count: 0 };
    if (choice.count !== value?.count || choice.diameter_mm !== value.diameter_mm)
      void onCommit(choice);
  };
  return (
    <div className="flex items-end gap-2">
      <Select
        label={`${label}: number`}
        value={count}
        disabled={disabled}
        options={[
          { value: AUTO, label: "Auto" },
          ...counts.map((n) => ({ value: String(n), label: String(n) })),
        ]}
        onChange={(event) => {
          setCount(event.target.value);
          send(event.target.value, size);
        }}
      />
      <Select
        label={`${label}: size`}
        value={size}
        disabled={disabled || count === AUTO}
        options={[
          { value: AUTO, label: "—" },
          ...sizes.map((d) => ({ value: String(d), label: `${mark}${d}` })),
        ]}
        onChange={(event) => {
          setSize(event.target.value);
          send(count, event.target.value);
        }}
      />
    </div>
  );
}
