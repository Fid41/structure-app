// Plan tools (spec 10 steps 2b, 3b): Select (Esc), Column (C), Beam (B), Slab (S), Wall (W),
// chain mode for beams and, with the wall tool, the wall's top storey and core flag.
import {
  BrickWall,
  Grid2x2,
  Link2,
  MousePointer2,
  Ruler,
  Slash,
  Square,
  type LucideIcon,
} from "lucide-react";
import { Checkbox } from "../../components/Checkbox";
import { Select } from "../../components/Select";
import { shownStoreyId } from "../editor/editorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { focusRing } from "../../components/styles";
import { Tooltip } from "../../components/Tooltip";
import { useEditorStore, type Tool } from "../editor/editorStore";
import { useLayoutStore } from "../shell/layoutStore";

const TOOLS: { tool: Tool; label: string; key: string; icon: LucideIcon }[] = [
  { tool: "select", label: "Select", key: "Esc", icon: MousePointer2 },
  { tool: "column", label: "Column", key: "C", icon: Square },
  { tool: "beam", label: "Beam", key: "B", icon: Slash },
  { tool: "slab", label: "Slab", key: "S", icon: Grid2x2 },
  { tool: "wall", label: "Wall", key: "W", icon: BrickWall },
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
      {tool === "wall" && <WallOptionsBar />}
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
