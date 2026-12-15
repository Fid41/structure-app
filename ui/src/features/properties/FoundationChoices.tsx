import type { components } from "../../api/generated/schema";
import { CommitText } from "../project/CommitFields";

type Foundation = components["schemas"]["Foundation"];
type SpacedBars = components["schemas"]["SpacedBars"];
type Values = Record<string, number | null>;
type Field = "size" | "bars" | "interior_size" | "interior_bars" | "strap_beam";

const AUTO = "";

/** The engineer's foundation sizes and bars (spec 22 steps 1e, 2d): each dimension in whole
 * mm, bars typed as "Y16 @ 200"; empty = Auto (chosen by the design). Checked by the design,
 * never replaced. A strap's size and bars are its boundary pad's (L1, B1, h1); its interior
 * pad (L2, B2, h2) and strap beam (b, h) have their own. */
export function FoundationChoices({
  foundation,
  barMark,
  onCommit,
}: {
  foundation: Foundation;
  barMark: string;
  onCommit: (field: Field, value: unknown) => Promise<boolean>;
}) {
  const strap = foundation.foundation_type === "strap";
  const label = (bar: SpacedBars | null | undefined) =>
    bar ? `${barMark}${bar.diameter_mm} @ ${bar.spacing_mm}` : null;

  const dims = (field: Field, stored: Values, labels: [string, string][]) => (
    <div className="grid grid-cols-3 gap-2">
      {labels.map(([key, text]) => (
        <CommitText
          key={key}
          label={text}
          value={stored[key] == null ? AUTO : String(stored[key])}
          maxLength={6}
          onCommit={(t) => onCommit(field, { ...stored, [key]: t === AUTO ? null : Number(t) })}
        />
      ))}
    </div>
  );
  const bars = (
    field: Field,
    stored: { x?: SpacedBars | null; y?: SpacedBars | null } | null | undefined,
    prefix: string,
  ) => {
    const shown = { x: label(stored?.x), y: label(stored?.y) };
    return (
      <div className="grid grid-cols-2 gap-2">
        {(["x", "y"] as const).map((way) => (
          <CommitText
            key={way}
            label={prefix ? `${prefix}bars along ${way}` : `Bars along ${way}`}
            value={shown[way] ?? AUTO}
            maxLength={20}
            onCommit={(t) => onCommit(field, { ...shown, [way]: t === AUTO ? null : t })}
          />
        ))}
      </div>
    );
  };
  const size = (s: Foundation["size"]): Values => ({
    length_mm: s?.length_mm ?? null,
    width_mm: s?.width_mm ?? null,
    thickness_mm: s?.thickness_mm ?? null,
  });
  const plan: [string, string][] = strap
    ? [
        ["length_mm", "Boundary pad L1"],
        ["width_mm", "B1"],
        ["thickness_mm", "h1"],
      ]
    : [
        ["length_mm", "Length L"],
        ["width_mm", "Width B"],
        ["thickness_mm", "Thickness h"],
      ];
  return (
    <div className="flex flex-col gap-2 border-t border-border pt-3">
      <p className="text-xs text-text-muted">
        Engineer's sizes (mm) and bars, e.g. {barMark}16 @ 200; empty = Auto (chosen by the design).
        Checked, never replaced.
      </p>
      {dims("size", size(foundation.size), plan)}
      {bars("bars", foundation.bars, strap ? "Boundary pad " : "")}
      {strap && (
        <>
          {dims("interior_size", size(foundation.interior_size), [
            ["length_mm", "Interior pad L2"],
            ["width_mm", "B2"],
            ["thickness_mm", "h2"],
          ])}
          {bars("interior_bars", foundation.interior_bars, "Interior pad ")}
          {dims(
            "strap_beam",
            {
              b_mm: foundation.strap_beam?.b_mm ?? null,
              h_mm: foundation.strap_beam?.h_mm ?? null,
            },
            [
              ["b_mm", "Strap beam b"],
              ["h_mm", "h"],
            ],
          )}
        </>
      )}
    </div>
  );
}
