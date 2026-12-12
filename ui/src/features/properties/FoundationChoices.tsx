import type { components } from "../../api/generated/schema";
import { CommitText } from "../project/CommitFields";

type Foundation = components["schemas"]["Foundation"];
type Size = { length_mm: number | null; width_mm: number | null; thickness_mm: number | null };

const AUTO = "";

/** The engineer's pad size and bars (spec 22 step 1e): each dimension in whole mm, bars typed
 * as "Y16 @ 200"; empty = Auto (chosen by the design). Checked by the design, never replaced. */
export function FoundationChoices({
  pad,
  barMark,
  onSize,
  onBars,
}: {
  pad: Foundation;
  barMark: string;
  onSize: (value: Size) => Promise<boolean>;
  onBars: (value: Record<"x" | "y", string | null>) => Promise<boolean>;
}) {
  const size: Size = {
    length_mm: pad.size?.length_mm ?? null,
    width_mm: pad.size?.width_mm ?? null,
    thickness_mm: pad.size?.thickness_mm ?? null,
  };
  const bars = {
    x: pad.bars?.x ? `${barMark}${pad.bars.x.diameter_mm} @ ${pad.bars.x.spacing_mm}` : null,
    y: pad.bars?.y ? `${barMark}${pad.bars.y.diameter_mm} @ ${pad.bars.y.spacing_mm}` : null,
  };
  const dimension = (key: keyof Size, label: string) => (
    <CommitText
      key={key}
      label={label}
      value={size[key] === null ? AUTO : String(size[key])}
      maxLength={6}
      onCommit={(t) => onSize({ ...size, [key]: t === AUTO ? null : Number(t) })}
    />
  );
  const bar = (way: "x" | "y") => (
    <CommitText
      key={way}
      label={`Bars along ${way}`}
      value={bars[way] ?? AUTO}
      maxLength={20}
      onCommit={(t) => onBars({ ...bars, [way]: t === AUTO ? null : t })}
    />
  );
  return (
    <div className="flex flex-col gap-2 border-t border-border pt-3">
      <p className="text-xs text-text-muted">
        Engineer's size (mm) and bars, e.g. {barMark}16 @ 200; empty = Auto (chosen by the design).
        Checked, never replaced.
      </p>
      <div className="grid grid-cols-3 gap-2">
        {dimension("length_mm", "Length L")}
        {dimension("width_mm", "Width B")}
        {dimension("thickness_mm", "Thickness h")}
      </div>
      <div className="grid grid-cols-2 gap-2">
        {bar("x")}
        {bar("y")}
      </div>
    </div>
  );
}
