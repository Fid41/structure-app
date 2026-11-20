// Plan tools (spec 10 steps 2b, 3b, 4b): Select (Esc), Column (C), Beam (B), Slab (S), Wall
// (W), Foundation (Shift+F), chain mode for beams; with the wall tool, the wall's top storey
// and core flag; with the foundation tool, the type, the soil and Place.
import {
  BrickWall,
  Copy,
  FileImage,
  Grid2x2,
  Link2,
  MousePointer2,
  Ruler,
  Slash,
  Square,
  SquareDashedBottom,
  type LucideIcon,
} from "lucide-react";
import { Button } from "../../components/Button";
import { Checkbox } from "../../components/Checkbox";
import { Select } from "../../components/Select";
import { shownStoreyId } from "../editor/editorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { focusRing } from "../../components/styles";
import { Tooltip } from "../../components/Tooltip";
import { useEditorStore, type Tool } from "../editor/editorStore";
import { onLowestStorey, placeFoundation } from "../editor/useEditorShortcuts";
import { useLayoutStore } from "../shell/layoutStore";
import { soilChoice } from "./foundations";
import { useUnderlayStore } from "../underlay/underlayStore";

const TOOLS: { tool: Tool; label: string; key: string; icon: LucideIcon }[] = [
  { tool: "select", label: "Select", key: "Esc", icon: MousePointer2 },
  { tool: "column", label: "Column", key: "C", icon: Square },
  { tool: "beam", label: "Beam", key: "B", icon: Slash },
  { tool: "slab", label: "Slab", key: "S", icon: Grid2x2 },
  { tool: "wall", label: "Wall", key: "W", icon: BrickWall },
  { tool: "foundation", label: "Foundation", key: "Shift+F", icon: SquareDashedBottom },
];

const FOUNDATION_TYPES = [
  { value: "pad", label: "Pad (one per column)" },
  { value: "strip", label: "Strip (under walls)" },
  { value: "combined", label: "Combined (two columns)" },
];

function ToolButton({
  label,
  pressed,
  icon: Icon,
  onClick,
}: {
  label: string;
  pressed: boolean;
  icon: LucideIcon;
  onClick: () => void;
}) {
  return (
    <Tooltip content={label}>
      <button
        type="button"
        aria-label={label}
        aria-pressed={pressed}
        onClick={onClick}
        className={`inline-flex size-8 items-center justify-center rounded ${focusRing} ${
          pressed ? "bg-selection text-accent" : "text-text-muted hover:bg-bg hover:text-text"
        }`}
      >
        <Icon size={16} aria-hidden="true" />
      </button>
    </Tooltip>
  );
}

export function CanvasToolbar() {
  const tool = useEditorStore((s) => s.tool);
  const chain = useEditorStore((s) => s.chain);
  const setTool = useEditorStore((s) => s.setTool);
  const setChain = useEditorStore((s) => s.setChain);
  const showSizes = useLayoutStore((s) => s.showSizes);
  const setShowSizes = useLayoutStore((s) => s.setShowSizes);
  return (
    <div
      role="toolbar"
      aria-label="Plan tools"
      className="absolute left-3 top-3 flex items-center gap-1 rounded border border-border bg-surface p-1 shadow-sm"
    >
      {TOOLS.map((t) => (
        <ToolButton
          key={t.tool}
          label={`${t.label} (${t.key})`}
          pressed={tool === t.tool}
          icon={t.icon}
          onClick={() => setTool(t.tool)}
        />
      ))}
      <span className="mx-1 h-5 border-l border-border" aria-hidden="true" />
      <ToolButton
        label="Chain beams: each beam starts at the last end"
        pressed={chain}
        icon={Link2}
        onClick={() => setChain(!chain)}
      />
      <ToolButton
        label="Show sizes"
        pressed={showSizes}
        icon={Ruler}
        onClick={() => setShowSizes(!showSizes)}
      />
      <ToolButton
        label="Copy storey to…"
        pressed={false}
        icon={Copy}
        onClick={() => useEditorStore.getState().setCopyStoreyOpen(true)}
      />
      <ToolButton label="Underlay…" pressed={false} icon={FileImage} onClick={openUnderlay} />
      {tool === "wall" && <WallOptionsBar />}
      {tool === "foundation" && <FoundationOptionsBar />}
    </div>
  );
}

/** Wall tool options: top storey (storeys at or above the shown one, top-down) and core. */
function WallOptionsBar() {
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
      <span className="mx-1 h-5 border-l border-border" aria-hidden="true" />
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
function FoundationOptionsBar() {
  const soils = useGridsStoreysStore((s) => s.view?.soils);
  const options = useEditorStore((s) => s.foundationOptions);
  const setOptions = useEditorStore((s) => s.setFoundationOptions);
  const supports = useEditorStore((s) => s.foundationSupports);
  useEditorStore((s) => s.currentStoreyId); // re-render when the shown storey changes
  if (soils === undefined) return null;
  const soil = soilChoice(soils, options.soilId);
  const ready = soil !== null && supports.length > 0 && onLowestStorey();
  return (
    <>
      <span className="mx-1 h-5 border-l border-border" aria-hidden="true" />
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
      <Button disabled={!ready} onClick={() => void placeFoundation()}>
        Place foundation
      </Button>
    </>
  );
}

/** The shown storey's underlay opens for editing; without one, the import dialog. */
function openUnderlay(): void {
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
