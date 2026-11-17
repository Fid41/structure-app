// One grid: origin, angle (skewed) and a table of lines per axis. Every number shown is the
// engine's text; edits are rebuilt from the view (gridBodies.ts) and sent to the engine.
import { ArrowDown, ArrowUp, Trash2 } from "lucide-react";
import { useId, useState } from "react";
import { Button } from "../../components/Button";
import { IconButton } from "../../components/IconButton";
import { Input } from "../../components/Input";
import { CommitMetres, CommitText } from "../project/CommitFields";
import {
  linesOn,
  moved,
  withLabel,
  withOrigin,
  withoutLine,
  withSpacing,
  type Axis,
  type GridView,
} from "./gridBodies";
import { useGridsStoreysStore } from "./gridsStoreysStore";

const AXIS_TITLE: Record<Axis, string> = { x: "X lines", y: "Y lines" };
const DECIMAL = /^(\d+\.?\d*|\.\d+)$/;

interface Units {
  /** The engine's unit label for plan lengths ("mm" or "m"). */
  unit: string;
  /** The engine's quick entry example ("5 × 6000"). */
  bayExample: string;
}

export function GridEditor({ grid, unit, bayExample }: { grid: GridView } & Units) {
  const updateGrid = useGridsStoreysStore((s) => s.updateGrid);
  const send = (body: Parameters<typeof updateGrid>[1]) => updateGrid(grid.id, body);
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-2">
        <div className="w-36">
          <CommitMetres
            label="Origin x"
            unit={unit}
            text={grid.origin_x_text}
            onCommit={(x) => send(withOrigin(grid, { origin_x: x }))}
          />
        </div>
        <div className="w-36">
          <CommitMetres
            label="Origin y"
            unit={unit}
            text={grid.origin_y_text}
            onCommit={(y) => send(withOrigin(grid, { origin_y: y }))}
          />
        </div>
        {grid.grid_type === "skewed" && (
          <div className="w-36">
            <CommitMetres
              label="Angle"
              unit="°"
              text={grid.angle_text}
              onCommit={(angle) => send(withOrigin(grid, { angle_deg: angle }))}
            />
          </div>
        )}
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        {(["x", "y"] as const).map((axis) => (
          <LineTable key={axis} grid={grid} axis={axis} unit={unit} bayExample={bayExample} />
        ))}
      </div>
    </div>
  );
}

function LineTable({ grid, axis, unit, bayExample }: { grid: GridView; axis: Axis } & Units) {
  const updateGrid = useGridsStoreysStore((s) => s.updateGrid);
  const lines = linesOn(grid, axis);
  const send = (body: Parameters<typeof updateGrid>[1]) => updateGrid(grid.id, body);
  return (
    <section aria-label={`${AXIS_TITLE[axis]} of grid ${grid.id}`} className="flex flex-col gap-2">
      <h4 className="text-sm font-semibold">{AXIS_TITLE[axis]}</h4>
      <table className="w-full text-sm">
        <thead className="text-left text-xs text-text-muted">
          <tr>
            <th className="w-24 font-normal whitespace-nowrap">Label</th>
            <th className="font-normal whitespace-nowrap">Spacing ({unit})</th>
            <th className="w-24 text-right font-normal whitespace-nowrap">Offset ({unit})</th>
            <th className="w-28 font-normal">
              <span className="sr-only">Actions</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {lines.map((line, index) => (
            <tr key={line.label} className="border-t border-border">
              <td className="py-1 pr-2">
                <CommitText
                  label={`Label of line ${line.label}`}
                  hideLabel
                  value={line.label}
                  maxLength={32}
                  onCommit={(label) => send(withLabel(grid, axis, index, label))}
                />
              </td>
              <td className="py-1 pr-2">
                {line.spacing_text === null ? (
                  <span className="text-xs text-text-muted">first line</span>
                ) : (
                  <CommitMetres
                    label={`Spacing to line ${line.label}`}
                    hideLabel
                    unit={unit}
                    text={line.spacing_text}
                    onCommit={(spacing) => send(withSpacing(grid, axis, index, spacing))}
                  />
                )}
              </td>
              <td
                className="py-1 pr-2 text-right font-mono tabular-nums"
                aria-label={`Offset of line ${line.label}`}
              >
                {line.offset_text}
              </td>
              <td className="py-1 whitespace-nowrap">
                <IconButton
                  icon={ArrowUp}
                  label={`Move line ${line.label} up`}
                  disabled={index === 0}
                  onClick={() => void send(moved(grid, axis, index, -1))}
                />
                <IconButton
                  icon={ArrowDown}
                  label={`Move line ${line.label} down`}
                  disabled={index === lines.length - 1}
                  onClick={() => void send(moved(grid, axis, index, 1))}
                />
                <IconButton
                  icon={Trash2}
                  label={`Delete line ${line.label}`}
                  onClick={() => void send(withoutLine(grid, axis, index))}
                />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {lines.length === 0 && (
        <p className="text-sm text-text-muted">
          No {AXIS_TITLE[axis]} yet. Add the first line (at the grid origin) or bays below.
        </p>
      )}
      <AddLines grid={grid} axis={axis} unit={unit} bayExample={bayExample} />
    </section>
  );
}

/** Add one line (label suggested by the engine, editable) or quick bays ("5 × 6.0"),
 * always after the last line on the axis. The quick entry text goes to the engine as typed. */
function AddLines({ grid, axis, unit, bayExample }: { grid: GridView; axis: Axis } & Units) {
  const addLines = useGridsStoreysStore((s) => s.addLines);
  const suggested = grid.next_labels[axis] ?? "";
  const [label, setLabel] = useState(suggested);
  const [shownSuggestion, setShownSuggestion] = useState(suggested);
  const [spacing, setSpacing] = useState("");
  const [bays, setBays] = useState("");
  if (suggested !== shownSuggestion) {
    setShownSuggestion(suggested);
    setLabel(suggested);
  }
  const name = AXIS_TITLE[axis].replace(" lines", "");
  // The first line of an axis is at the grid origin: added on its own, without a spacing.
  const empty = linesOn(grid, axis).length === 0;
  const hintId = useId();
  const lineReady = empty || DECIMAL.test(spacing.trim());
  const addLine = async () => {
    if (!lineReady) return;
    const given = label.trim();
    const named = given ? { label: given } : {};
    const lines = empty ? { axis, ...named } : { axis, spacing: Number(spacing.trim()), ...named };
    if (await addLines(grid.id, lines)) setSpacing("");
  };
  const addBays = async () => {
    if (bays.trim() === "") return;
    if (await addLines(grid.id, { axis, text: bays })) setBays("");
  };
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-end gap-2">
        <Input
          label={`New ${name} line label`}
          className="w-28"
          value={label}
          onChange={(e) => setLabel(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && empty && void addLine()}
        />
        <Input
          label={`New ${name} line spacing`}
          unit={unit}
          className="w-32"
          inputMode="decimal"
          disabled={empty}
          aria-describedby={empty ? hintId : undefined}
          value={empty ? "" : spacing}
          onChange={(e) => setSpacing(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && void addLine()}
        />
        <Button disabled={!lineReady} onClick={() => void addLine()}>
          Add {name} line
        </Button>
        {empty && (
          <p id={hintId} className="pb-2 text-xs text-text-muted">
            first line is at the grid origin
          </p>
        )}
      </div>
      <div className="flex flex-wrap items-end gap-2">
        <Input
          label={`${name} bays (e.g. ${bayExample})`}
          className="w-44"
          value={bays}
          onChange={(e) => setBays(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && void addBays()}
        />
        <Button disabled={bays.trim() === ""} onClick={() => void addBays()}>
          Add {name} bays
        </Button>
      </div>
    </div>
  );
}
