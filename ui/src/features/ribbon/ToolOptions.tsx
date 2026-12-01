// Ribbon tool options (unit 3.5g-2; spec 10 steps 3b, 4b): with the wall tool, the wall's top
// storey and core flag; with the foundation tool, the type, the soil and Place. Moved from the
// former plan toolbar unchanged. Also the Underlay… command's target.
import { Button } from "../../components/Button";
import { Checkbox } from "../../components/Checkbox";
import { Select } from "../../components/Select";
import { useId } from "react";
import { Tooltip } from "../../components/Tooltip";
import { focusRing } from "../../components/styles";
import { placeBlocker, soilChoice } from "../canvas/foundations";
import { shownStoreyId, useEditorStore } from "../editor/editorStore";
import { placeFoundation } from "../editor/useEditorShortcuts";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { useUnderlayStore } from "../underlay/underlayStore";

const FOUNDATION_TYPES = [
  { value: "pad", label: "Pad (one per column)" },
  { value: "strip", label: "Strip (under walls)" },
  { value: "combined", label: "Combined (two columns)" },
];

/** Wall tool options: top storey (storeys at or above the shown one, top-down) and core. */
export function WallOptions() {
  const storeys = useGridsStoreysStore((s) => s.view?.storeys);
  const currentStoreyId = useEditorStore((s) => s.currentStoreyId);
  const options = useEditorStore((s) => s.wallOptions);
  const setOptions = useEditorStore((s) => s.setWallOptions);
  if (storeys === undefined) return null;
  const from = shownStoreyId(currentStoreyId, storeys);
  const fromIndex = storeys.findIndex((s) => s.id === from);
  const above = storeys.slice(Math.max(fromIndex, 0)).reverse();
  const storeyTo = above.some((s) => s.id === options.storeyTo) ? options.storeyTo : from;
  return (
    <>
      <div className="w-36">
        <Select
          label="Wall to storey"
          hideLabel
          value={storeyTo ?? ""}
          options={above.map((s) => ({ value: s.id, label: `to ${s.name}` }))}
          onChange={(event) => setOptions({ ...options, storeyTo: event.target.value })}
        />
      </div>
      <Checkbox
        label="Core"
        checked={options.isCore}
        onChange={(event) => setOptions({ ...options, isCore: event.target.checked })}
      />
    </>
  );
}

/** Foundation tool options: type, soil (preselected when only one exists) and Place. The
 * status bar says why Place is unavailable. */
export function FoundationOptions() {
  const soils = useGridsStoreysStore((s) => s.view?.soils);
  const options = useEditorStore((s) => s.foundationOptions);
  const setOptions = useEditorStore((s) => s.setFoundationOptions);
  const supports = useEditorStore((s) => s.foundationSupports);
  const currentStoreyId = useEditorStore((s) => s.currentStoreyId);
  const view = useGridsStoreysStore((s) => s.view);
  if (soils === undefined || view === null) return null;
  const soil = soilChoice(soils, options.soilId);
  const shown = shownStoreyId(currentStoreyId, view.storeys);
  const reason = placeBlocker(view, shown, options.soilId, supports);
  return (
    <>
      <div className="w-48">
        <Select
          label="Foundation type"
          hideLabel
          value={options.type}
          options={FOUNDATION_TYPES}
          onChange={(event) => {
            const type = FOUNDATION_TYPES.find((t) => t.value === event.target.value)?.value;
            if (type === "pad" || type === "strip" || type === "combined")
              setOptions({ ...options, type });
          }}
        />
      </div>
      <div className="w-40">
        <Select
          label="Soil profile"
          hideLabel
          value={soil ?? ""}
          disabled={soils.length === 0}
          options={[
            ...(soil === null
              ? [{ value: "", label: soils.length === 0 ? "No soils" : "Soil…" }]
              : []),
            ...soils.map((s) => ({ value: s.id, label: s.name })),
          ]}
          onChange={(event) =>
            event.target.value !== "" && setOptions({ ...options, soilId: event.target.value })
          }
        />
      </div>
      <ReasonButton reason={reason} onClick={() => void placeFoundation()}>
        Place foundation
      </ReasonButton>
    </>
  );
}

/** A tool-option button that says why it is unavailable: a disabled button gets no pointer
 * or focus events, so the reason sits on a focusable wrapper (tooltip) and is the button's
 * accessible description, as on the ribbon commands. */
function ReasonButton({
  reason,
  onClick,
  children,
}: {
  reason: string | null;
  onClick: () => void;
  children: string;
}) {
  const reasonId = useId();
  if (reason === null) return <Button onClick={onClick}>{children}</Button>;
  return (
    <Tooltip content={reason}>
      <span tabIndex={0} className={`inline-flex cursor-not-allowed rounded ${focusRing}`}>
        <Button disabled aria-describedby={reasonId} className="pointer-events-none">
          {children}
        </Button>
        <span id={reasonId} className="sr-only">
          {reason}
        </span>
      </span>
    </Tooltip>
  );
}

/** The shown storey's underlay opens for editing; without one, the import dialog. */
export function openUnderlay(): void {
  const view = useGridsStoreysStore.getState().view;
  const storeyId = shownStoreyId(useEditorStore.getState().currentStoreyId, view?.storeys ?? []);
  const underlay = view?.underlays.find((u) => u.storey_id === storeyId);
  useUnderlayStore
    .getState()
    .open(
      underlay
        ? { kind: "edit", underlayId: underlay.id, drawingId: underlay.drawing_id }
        : { kind: "import" },
    );
}
