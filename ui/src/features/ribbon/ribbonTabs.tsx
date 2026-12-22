// The ribbon's groups and commands per tab (unit 3.5g-2). Commands call the existing stores
// and shortcuts' functions; nothing is calculated here. Commands for later specs are shown
// greyed with the spec that brings them.
import {
  Activity,
  ArrowUpToLine,
  BrickWall,
  Calculator,
  Columns2,
  Columns3,
  Combine,
  Copy,
  Diamond,
  DraftingCompass,
  Eye,
  EyeOff,
  FileDown,
  FileImage,
  FileText,
  FolderCog,
  Grid2x2,
  Grid3x3,
  Layers2,
  Link2,
  Magnet,
  ListPlus,
  Maximize2,
  Minus,
  Mountain,
  MousePointer2,
  PanelBottomOpen,
  PencilRuler,
  RefreshCw,
  RotateCw,
  Rows3,
  Ruler,
  ScrollText,
  Settings,
  ShieldCheck,
  Slash,
  Spline,
  Square,
  SquareDashedBottom,
  Table2,
  Trash2,
  Box,
  Weight,
  Library,
  House,
  Users,
} from "lucide-react";
import { useCanvasStore } from "../canvas/canvasStore";
import { useEditorStore, type Tool } from "../editor/editorStore";
import {
  requestDelete,
  rotateSelectedColumns,
  startFoundationTool,
} from "../editor/useEditorShortcuts";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { SELECT_REASON, targetsFor } from "../loads/loadTargets";
import { useLoadsStore, type LoadKind } from "../loads/loadsStore";
import { useQuickBeamStore } from "../quick-beam/quickBeamStore";
import { selectedOfKind, useSelectionStore } from "../selection/selectionStore";
import { openSettings } from "../shell/fileActions";
import {
  fitsPane,
  LOAD_FILTERS,
  useLayoutStore,
  type LoadFilter,
  type MainView,
} from "../shell/layoutStore";
import type { TabId } from "../shell/tabs";
import type { RibbonGroup } from "./Ribbon";
import type { RibbonCommand } from "./RibbonButton";
import { FoundationOptions, openUnderlay, WallOptions } from "./ToolOptions";
import { UnderlayControls } from "./UnderlayControls";
import { useView3dStore } from "../view3d/view3dStore";
import { useAnalyseActions } from "../analysis/useAnalyseActions";
import { useValidationStore } from "../validation/validationStore";
import { setUnderlayVisible, useShownUnderlay } from "../underlay/shownUnderlay";

const coming = (spec: string) => `Coming in spec ${spec}`;
const FILTER_LABEL: Record<LoadFilter, string> = {
  all: "All",
  dead: "Dead",
  superimposed_dead: "SDL",
  imposed: "Imposed",
  roof_imposed: "Roof imposed",
};
const FILTER_ICON: Record<LoadFilter, RibbonCommand["icon"]> = {
  all: Eye,
  dead: Weight,
  superimposed_dead: Layers2,
  imposed: Users,
  roof_imposed: House,
};
const runCheck = () => {
  useLayoutStore.getState().openDrawer("check");
  void useValidationStore.getState().validate();
};
const noop = () => undefined;

/** Open a page and put the cursor in the field whose label starts with `label`. */
export function openField(view: MainView, label: string): void {
  useLayoutStore.getState().setMainView(view);
  requestAnimationFrame(() => {
    const found = [...document.querySelectorAll("label")].find((l) =>
      (l.textContent ?? "").startsWith(label),
    );
    const id = found?.htmlFor;
    if (id) document.getElementById(id)?.focus();
  });
}

const show = (view: MainView) => () => useLayoutStore.getState().setMainView(view);
// The plan refits; the 3D view fits its camera (spec 13); in Split the pane last used.
const zoomToFit = () => {
  if (fitsPane("3d")) useView3dStore.getState().ask("fit");
  else useCanvasStore.setState({ fitted: true });
};

function placeholder(id: string, label: string, icon: RibbonCommand["icon"], spec: string) {
  return { id, label, icon, disabledReason: coming(spec), run: noop };
}

/** The groups of one tab, kept current with the stores they read. */
export function useRibbonGroups(tab: TabId): RibbonGroup[] {
  const tool = useEditorStore((s) => s.tool);
  const chain = useEditorStore((s) => s.chain);
  const setTool = useEditorStore((s) => s.setTool);
  const setChain = useEditorStore((s) => s.setChain);
  const showSizes = useLayoutStore((s) => s.showSizes);
  const selectedIds = useSelectionStore((s) => s.selectedIds);
  const view = useGridsStoreysStore((s) => s.view);
  const canExport = useQuickBeamStore((s) => s.result !== null && s.resultRequest !== null);
  const underlay = useShownUnderlay();
  const planView = useLayoutStore((s) => s.planView);
  const underlaySnap = useLayoutStore((s) => s.underlaySnap);
  const run = useAnalyseActions();
  const checking = useValidationStore((s) => s.running);
  const loadFilter = useLayoutStore((s) => s.loadFilter);
  const loadsReady = useLoadsStore((s) => s.loads !== null && s.combinations !== null);

  // A load command for the selected elements (spec 14 step 2a), with the reason when the
  // selection has none it applies to.
  const loadCommand = (
    kind: LoadKind,
    label: string,
    icon: RibbonCommand["icon"],
  ): RibbonCommand => {
    const targets =
      view === null ? null : targetsFor(view, selectedOfKind(selectedIds, "element"), kind);
    return {
      id: kind,
      label,
      icon,
      disabledReason: !loadsReady
        ? "Reading the loads…"
        : targets === null
          ? SELECT_REASON[kind]
          : undefined,
      run: () => useLoadsStore.getState().setDialog(kind),
    };
  };

  const toolCommand = (
    id: Tool,
    label: string,
    icon: RibbonCommand["icon"],
    keys: string,
  ): RibbonCommand => ({
    id,
    label,
    icon,
    keys,
    pressed: tool === id,
    run: id === "foundation" ? startFoundationTool : () => setTool(id),
  });
  const pdf: RibbonCommand = {
    id: "pdf",
    label: "Calc sheet PDF",
    icon: FileDown,
    disabledReason: canExport ? null : "Run a design first",
    run: () => useQuickBeamStore.getState().setExportOpen(true),
  };
  const bbs: RibbonCommand = {
    id: "bbs",
    label: "Bar bending schedule",
    icon: ScrollText,
    run: show("reports"),
  };
  const copyStorey: RibbonCommand = {
    id: "copy-storey",
    label: "Copy storey…",
    icon: Copy,
    run: () => useEditorStore.getState().setCopyStoreyOpen(true),
  };

  switch (tab) {
    case "project":
      return [
        {
          id: "project",
          label: "Project",
          commands: [
            { id: "setup", label: "Setup", icon: FolderCog, run: show("projectSetup") },
            {
              id: "settings",
              label: "Settings…",
              icon: Settings,
              keys: "Ctrl+,",
              run: openSettings,
            },
          ],
        },
        {
          id: "quick-design",
          label: "Quick Design",
          commands: [{ id: "beam", label: "Beam", icon: Calculator, run: show("quickBeam") }],
        },
      ];
    case "grids": {
      const gridId = selectedOfKind(selectedIds, "grid")[0];
      const grid = view?.grids.find((g) => g.id === gridId);
      return [
        {
          id: "grid",
          label: "Grid",
          commands: [
            {
              id: "orthogonal",
              label: "Orthogonal grid",
              icon: Grid3x3,
              run: () => void useGridsStoreysStore.getState().addGrid("orthogonal"),
            },
            {
              id: "skewed",
              label: "Skewed grid",
              icon: Diamond,
              run: () => void useGridsStoreysStore.getState().addGrid("skewed"),
            },
          ],
        },
        {
          id: "lines",
          label: "Lines",
          commands: [
            {
              id: "add-line",
              label: "Add line",
              icon: Columns3,
              run: () => openField("grids", "New X line label"),
            },
            { id: "bays", label: "Bays", icon: Rows3, run: () => openField("grids", "X bays") },
          ],
        },
        {
          id: "view",
          label: "View",
          commands: [
            {
              id: "visibility",
              label: grid?.visible === false ? "Show grid" : "Hide grid",
              icon: Eye,
              keys: "V",
              disabledReason: grid ? null : "Select a grid in the model explorer",
              run: () =>
                grid && void useGridsStoreysStore.getState().setGridVisible(grid.id, !grid.visible),
            },
            { id: "fit", label: "Zoom to fit", icon: Maximize2, keys: "F", run: zoomToFit },
          ],
        },
      ];
    }
    case "storeys":
      return [
        {
          id: "storeys",
          label: "Storeys",
          commands: [
            {
              id: "add",
              label: "Add storey",
              icon: ListPlus,
              run: () => openField("storeys", "New storey name"),
            },
            {
              id: "base",
              label: "Base level",
              icon: ArrowUpToLine,
              run: () => openField("storeys", "Base level"),
            },
          ],
        },
        { id: "copy", label: "Copy", commands: [copyStorey] },
      ];
    case "elements": {
      const columns = selectedOfKind(selectedIds, "element").filter((id) =>
        view?.columns.some((c) => c.id === id),
      );
      const elements = selectedOfKind(selectedIds, "element");
      const options =
        tool === "wall"
          ? { label: "Wall options", content: <WallOptions /> }
          : tool === "foundation"
            ? { label: "Foundation options", content: <FoundationOptions /> }
            : null;
      return [
        {
          id: "select",
          label: "Select",
          commands: [toolCommand("select", "Select", MousePointer2, "Esc")],
        },
        {
          id: "structure",
          label: "Structure",
          commands: [
            toolCommand("column", "Column", Square, "C"),
            toolCommand("beam", "Beam", Slash, "B"),
            toolCommand("wall", "Wall", BrickWall, "W"),
            toolCommand("slab", "Slab", Grid2x2, "S"),
            {
              id: "cantilever-slab",
              label: "Cantilever slab",
              icon: PanelBottomOpen,
              hint: "in the Slab tool, point at a beam outside every panel and press Tab",
              run: () => setTool("slab"),
            },
          ],
        },
        ...(options
          ? [
              {
                id: "options",
                label: options.label,
                commands: [],
                content: options.content,
                noMenu: true,
              },
            ]
          : []),
        {
          id: "foundations",
          label: "Foundations",
          commands: [toolCommand("foundation", "Foundation", SquareDashedBottom, "Shift+F")],
        },
        {
          id: "modify",
          label: "Modify",
          commands: [
            {
              id: "rotate",
              label: "Rotate 90°",
              icon: RotateCw,
              keys: "R",
              disabledReason: columns.length > 0 ? null : "Select columns to rotate",
              run: rotateSelectedColumns,
            },
            {
              id: "delete",
              label: "Delete",
              icon: Trash2,
              keys: "Del",
              disabledReason: elements.length > 0 ? null : "Select elements to delete",
              run: () => void requestDelete(),
            },
          ],
        },
        {
          id: "draw",
          label: "Draw",
          commands: [
            {
              id: "chain",
              label: "Chain beams",
              icon: Link2,
              pressed: chain,
              hint: "each beam starts at the last end",
              run: () => setChain(!chain),
            },
            {
              id: "sizes",
              label: "Show sizes",
              icon: Ruler,
              pressed: showSizes,
              run: () => useLayoutStore.getState().setShowSizes(!showSizes),
            },
          ],
        },
        {
          id: "storey",
          label: "Storey",
          commands: [
            copyStorey,
            { id: "underlay", label: "Underlay…", icon: FileImage, run: openUnderlay },
          ],
        },
        ...(underlay
          ? [
              {
                id: "underlay",
                label: "Underlay",
                commands: [
                  {
                    id: "underlay-shown",
                    label: "Show",
                    icon: underlay.visible ? Eye : EyeOff,
                    keys: "U",
                    pressed: underlay.visible,
                    hint: underlay.file_name,
                    run: () => void setUnderlayVisible(underlay.id, !underlay.visible),
                  },
                  {
                    id: "underlay-snap",
                    label: "Snap",
                    icon: Magnet,
                    pressed: underlaySnap,
                    hint: "snap to underlay corners and column centres; hold Alt to suspend",
                    run: () => useLayoutStore.getState().setUnderlaySnap(!underlaySnap),
                  },
                ],
                content: <UnderlayControls underlay={underlay} />,
                noMenu: true,
              },
            ]
          : []),
        {
          id: "view",
          label: "View",
          commands: [
            {
              id: "2d",
              label: "2D",
              icon: Square,
              pressed: planView === "2d",
              run: () => useLayoutStore.getState().setPlanView("2d"),
            },
            {
              id: "3d",
              label: "3D",
              icon: Box,
              pressed: planView === "3d",
              run: () => useLayoutStore.getState().setPlanView("3d"),
            },
            {
              id: "split",
              label: "Split",
              icon: Columns2,
              pressed: planView === "split",
              run: () => useLayoutStore.getState().setPlanView("split"),
            },
            { id: "fit", label: "Zoom to fit", icon: Maximize2, keys: "F", run: zoomToFit },
          ],
        },
      ];
    }
    case "loads":
      return [
        {
          id: "loads",
          label: "Loads",
          commands: [
            {
              id: "types",
              label: "Load types…",
              icon: Layers2,
              disabledReason: loadsReady ? undefined : "Reading the loads…",
              run: () => useLoadsStore.getState().setDialog("types"),
            },
            loadCommand("area", "Area load…", Weight),
            loadCommand("line", "Line load…", Minus),
            loadCommand("point", "Point load…", Spline),
          ],
        },
        {
          // Which loads the plan draws (spec 14 step 2c); remembered per computer.
          id: "show-loads",
          label: "Show loads",
          noMenu: true,
          commands: LOAD_FILTERS.map((filter) => ({
            id: `show-${filter}`,
            label: FILTER_LABEL[filter],
            icon: FILTER_ICON[filter],
            pressed: loadFilter === filter,
            run: () => useLayoutStore.getState().setLoadFilter(filter),
          })),
        },
        {
          id: "library",
          label: "Library",
          commands: [
            {
              id: "library",
              label: "Library…",
              icon: Library,
              disabledReason: loadsReady ? undefined : "Reading the loads…",
              run: () => useLoadsStore.getState().setDialog("library"),
            },
            {
              id: "combinations",
              label: "Combinations",
              icon: Combine,
              disabledReason: loadsReady ? undefined : "Reading the loads…",
              run: () => useLoadsStore.getState().setDialog("combinations"),
            },
          ],
        },
      ];
    case "soils":
      return [
        {
          id: "soils",
          label: "Soil profiles",
          commands: [
            {
              id: "add-soil",
              label: "Add soil profile",
              icon: Mountain,
              run: () => openField("soils", "Name"),
            },
          ],
        },
      ];
    case "results":
      return [
        {
          id: "run",
          label: "Run",
          commands: [
            {
              id: "validate",
              label: "Validate",
              icon: ShieldCheck,
              hint: "check the model for problems (Model check)",
              disabledReason: checking ? "Checking the model…" : null,
              run: runCheck,
            },
            {
              id: "analyse",
              label: "Analyse",
              icon: Activity,
              hint: run.analyse.hint,
              disabledReason: run.analyse.reason,
              run: run.analyse.run,
            },
            {
              id: "design",
              label: "Design",
              icon: DraftingCompass,
              hint: run.design.hint,
              disabledReason: run.design.reason,
              run: run.design.run,
            },
            {
              id: "rerun",
              label: "Re-run out-of-date",
              icon: RefreshCw,
              hint: run.rerun.hint,
              disabledReason: run.rerun.reason,
              run: run.rerun.run,
            },
            { ...pdf, label: "PDF" },
          ],
        },
        {
          id: "table",
          label: "Table",
          commands: [placeholder("results-table", "Results table", Table2, "23")],
        },
      ];
    case "drawings":
      return [
        {
          id: "drawings",
          label: "Drawings",
          commands: [
            { id: "member", label: "Member drawings", icon: PencilRuler, run: show("drawings") },
          ],
        },
        {
          id: "schedules",
          label: "Schedules",
          commands: [bbs],
        },
      ];
    case "reports":
      return [
        {
          id: "reports",
          label: "Reports",
          commands: [bbs, placeholder("builder", "Report builder", FileText, "24"), pdf],
        },
      ];
  }
  return [];
}
