// The ribbon's groups and commands per tab (unit 3.5g-2, regrouped for Ribbon v2, spec 28 /
// Figma 21d). Commands call the existing stores and shortcuts' functions; nothing is
// calculated here. Unbuilt tools are not shown at all (spec 28).
import {
  Activity,
  Calculator,
  ArchiveRestore,
  FilePlus,
  FolderOpen,
  FolderX,
  LogOut,
  Save,
  SaveAll,
  ArrowUpToLine,
  BrickWall,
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
  Printer,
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
import {
  newProject,
  openProject,
  openSettings,
  saveProject,
  saveProjectAs,
} from "../shell/fileActions";
import {
  fitsPane,
  LOAD_FILTERS,
  useLayoutStore,
  type LoadFilter,
  type MainView,
} from "../shell/layoutStore";
import type { RibbonTabId } from "../shell/tabs";
import { quitApp } from "../shell/appWindow";
import { useProjectStore } from "../project/projectStore";
import { useResultsView, type ResultsView } from "../results/BeamsPage";
import { RecentProjects, startRecover } from "./FileTabParts";
import type { RibbonGroup } from "./Ribbon";
import type { RibbonCommand } from "./RibbonButton";
import { FoundationOptions, openUnderlay, WallOptions } from "./ToolOptions";
import { UnderlayControls } from "./UnderlayControls";
import { useView3dStore } from "../view3d/view3dStore";
import { useAnalyseActions } from "../analysis/useAnalyseActions";
import { useValidationStore } from "../validation/validationStore";
import { setUnderlayVisible, useShownUnderlay } from "../underlay/shownUnderlay";
import { usePrintStore, type PrintOrigin } from "../drawings/printStore";
import { useDrawingsStore } from "../drawings/drawingsStore";
import { useToast } from "../../components/toastContext";
import { exportDrawingDxf } from "../drawings/drawingFiles";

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
/** Why the PDF and Validate are unavailable (were the tab row's, spec 28 moved them here). */
export const PDF_REASON = "Run a design first";
export const CHECK_RUNNING_REASON = "The model check is running";

const runCheck = () => {
  useLayoutStore.getState().openDrawer("check");
  void useValidationStore.getState().validate();
};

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

/** The groups of one tab, kept current with the stores they read. */
export function useRibbonGroups(tab: RibbonTabId): RibbonGroup[] {
  const noProject = useProjectStore((s) => s.opened === null);
  const busy = useProjectStore((s) => s.busy);
  const mainView = useLayoutStore((s) => s.mainView);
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
  const openDrawing = useDrawingsStore((s) => (s.refused === null ? s.drawing : null));
  const toast = useToast();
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
    hint: "export the calc sheet of the shown result",
    disabledReason: canExport ? null : PDF_REASON,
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

  const columns = selectedOfKind(selectedIds, "element").filter((id) =>
    view?.columns.some((c) => c.id === id),
  );
  const elements = selectedOfKind(selectedIds, "element");
  const gridId = selectedOfKind(selectedIds, "grid")[0];
  const grid = view?.grids.find((g) => g.id === gridId);

  const select = toolCommand("select", "Select", MousePointer2, "Esc");
  const rotate: RibbonCommand = {
    id: "rotate",
    label: "Rotate 90°",
    icon: RotateCw,
    keys: "R",
    disabledReason: columns.length > 0 ? null : "Select columns to rotate",
    run: rotateSelectedColumns,
  };
  const remove: RibbonCommand = {
    id: "delete",
    label: "Delete",
    icon: Trash2,
    keys: "Del",
    disabledReason: elements.length > 0 ? null : "Select elements to delete",
    run: () => void requestDelete(),
  };
  const design: RibbonCommand = {
    id: "design",
    label: "Design",
    icon: DraftingCompass,
    hint: run.design.hint,
    disabledReason: run.design.reason,
    run: run.design.run,
  };
  const rerun: RibbonCommand = {
    id: "rerun",
    label: "Re-run out-of-date",
    icon: RefreshCw,
    hint: run.rerun.hint,
    disabledReason: run.rerun.reason,
    run: run.rerun.run,
  };
  const drawings: RibbonCommand = {
    id: "member",
    label: "Member drawings",
    icon: PencilRuler,
    run: show("drawings"),
  };
  const exportDxf: RibbonCommand = {
    id: "export-dxf",
    label: "Export DXF…",
    icon: FileDown,
    hint: "the open drawing, model space at 1:1 in mm",
    disabledReason:
      mainView !== "drawings" || openDrawing === null
        ? "Open a drawing on the Drawings page"
        : undefined,
    run: () => {
      if (openDrawing === null) return;
      void exportDrawingDxf(openDrawing.id, openDrawing.title).then(
        (message) => message !== null && toast({ tone: "info", message }),
      );
    },
  };
  const printDrawings = (label: string, origin: PrintOrigin): RibbonCommand => ({
    id: `print-${origin}`,
    label,
    icon: Printer,
    hint: "every drawing checked on the paper first",
    run: () => usePrintStore.getState().openDialog(origin),
  });
  const underlayCommand: RibbonCommand = {
    id: "underlay",
    label: "Underlay…",
    icon: FileImage,
    run: openUnderlay,
  };
  const loadTypes: RibbonCommand = {
    id: "types",
    label: "Load types…",
    icon: Layers2,
    disabledReason: loadsReady ? undefined : "Reading the loads…",
    run: () => useLoadsStore.getState().setDialog("types"),
  };
  const table = (id: ResultsView, label: string): RibbonCommand => ({
    id: `table-${id}`,
    label,
    icon: Table2,
    run: () => {
      useResultsView.getState().setView(id);
      useLayoutStore.getState().setMainView("results");
    },
  });
  const options = (kind: "wall" | "foundation"): RibbonGroup[] =>
    tool !== kind
      ? []
      : [
          {
            id: "options",
            label: kind === "wall" ? "Wall options" : "Foundation options",
            commands: [],
            content: kind === "wall" ? <WallOptions /> : <FoundationOptions />,
            noMenu: true,
          },
        ];
  /** Edit and design groups shared by the member tabs; `output` lists the member's table. */
  const member = (edit: RibbonCommand[], output: RibbonCommand | null): RibbonGroup[] => [
    { id: "edit", label: "Edit", commands: [...edit, remove, copyStorey] },
    { id: "design", label: "Design", commands: [design] },
    {
      id: "output",
      label: "Output",
      commands: [...(output ? [output] : []), drawings, bbs],
    },
  ];

  switch (tab) {
    case "file":
      return [
        {
          id: "project",
          label: "Project",
          commands: [
            {
              id: "new",
              label: "New project…",
              icon: FilePlus,
              keys: "Ctrl+N",
              disabledReason: busy ? "Busy" : null,
              run: () => void newProject(),
            },
            {
              id: "open",
              label: "Open…",
              icon: FolderOpen,
              keys: "Ctrl+O",
              disabledReason: busy ? "Busy" : null,
              run: openProject,
            },
            {
              id: "save",
              label: "Save",
              icon: Save,
              keys: "Ctrl+S",
              disabledReason: noProject ? "Open a project first" : busy ? "Busy" : null,
              run: saveProject,
            },
            {
              id: "save-as",
              label: "Save As…",
              icon: SaveAll,
              keys: "Ctrl+Shift+S",
              disabledReason: noProject ? "Open a project first" : busy ? "Busy" : null,
              run: saveProjectAs,
            },
            {
              id: "recover",
              label: "Recover…",
              icon: ArchiveRestore,
              disabledReason: busy ? "Busy" : null,
              run: startRecover,
            },
            {
              id: "close",
              label: "Close project",
              icon: FolderX,
              disabledReason: noProject ? "No project is open" : busy ? "Busy" : null,
              run: () => void useProjectStore.getState().closeProject(),
            },
          ],
          content: <RecentProjects />,
          noMenu: true,
        },
        {
          id: "exchange",
          label: "Exchange",
          commands: noProject ? [pdf] : [underlayCommand, pdf],
        },
        {
          id: "setup",
          label: "Setup",
          commands: [
            ...(noProject
              ? []
              : [
                  {
                    id: "setup",
                    label: "Project settings",
                    icon: FolderCog,
                    run: show("projectSetup"),
                  },
                ]),
            {
              id: "settings",
              label: "Settings…",
              icon: Settings,
              keys: "Ctrl+,",
              run: openSettings,
            },
          ],
        },
        ...(window.appWindow
          ? [
              {
                id: "exit",
                label: "Exit",
                commands: [{ id: "exit", label: "Exit", icon: LogOut, run: quitApp }],
              },
            ]
          : []),
      ].filter((g) => g.commands.length > 0 || g.content !== undefined);
    case "home": {
      const startFrom: RibbonGroup = {
        id: "start-from",
        label: "Start from",
        commands: [
          {
            id: "quick-beam",
            label: "Quick Design: Beam",
            icon: Calculator,
            hint: "design one beam on its own, without the building model",
            pressed: mainView === "quickBeam",
            run: show("quickBeam"),
          },
        ],
      };
      // Without a project Home holds only Quick Design (it needs no project).
      if (noProject) return [startFrom];
      return [
        {
          id: "import",
          label: "Import",
          commands: [underlayCommand],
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
          id: "grid-storeys",
          label: "Grid & storeys",
          commands: [
            { id: "storeys-page", label: "Storeys", icon: Layers2, run: show("storeys") },
            { id: "grids-page", label: "Grid lines", icon: Grid3x3, run: show("grids") },
          ],
        },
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
            {
              id: "sizes",
              label: "Show sizes",
              icon: Ruler,
              pressed: showSizes,
              run: () => useLayoutStore.getState().setShowSizes(!showSizes),
            },
          ],
        },
        startFrom,
      ];
    }
    case "gridsStoreys":
      return [
        {
          id: "storeys",
          label: "Storeys",
          commands: [
            { id: "storey-table", label: "Storey table", icon: Layers2, run: show("storeys") },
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
            copyStorey,
          ],
        },
        {
          id: "grid",
          label: "Grid",
          commands: [
            { id: "grid-lines", label: "Grid lines", icon: Grid3x3, run: show("grids") },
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
            {
              id: "add-line",
              label: "Add line",
              icon: Columns3,
              run: () => openField("grids", "New X line label"),
            },
            { id: "bays", label: "Bays", icon: Rows3, run: () => openField("grids", "X bays") },
            {
              id: "visibility",
              label: grid?.visible === false ? "Show grid" : "Hide grid",
              icon: Eye,
              keys: "V",
              disabledReason: grid ? null : "Select a grid in the model explorer",
              run: () =>
                grid && void useGridsStoreysStore.getState().setGridVisible(grid.id, !grid.visible),
            },
          ],
        },
      ];
    case "columns":
      return [
        {
          id: "create",
          label: "Create",
          commands: [select, toolCommand("column", "Column", Square, "C")],
        },
        ...member([rotate], table("column_design", "Columns table")),
      ];
    case "beams":
      return [
        {
          id: "create",
          label: "Create",
          commands: [
            select,
            toolCommand("beam", "Beam", Slash, "B"),
            {
              id: "chain",
              label: "Chain beams",
              icon: Link2,
              pressed: chain,
              hint: "each beam starts at the last end",
              run: () => setChain(!chain),
            },
            {
              id: "cantilever",
              label: "Cantilever",
              icon: PanelBottomOpen,
              hint: "in the Beam tool, after the start point press Tab and type the length",
              run: () => setTool("beam"),
            },
          ],
        },
        {
          id: "loads",
          label: "Supports & loads",
          commands: [
            loadCommand("line", "Line load…", Minus),
            loadCommand("point", "Point load…", Spline),
          ],
        },
        ...member([], table("beams", "Beams table")),
      ];
    case "slabs":
      return [
        {
          id: "create",
          label: "Create",
          commands: [
            select,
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
        ...member([], table("slabs", "Slabs table")),
      ];
    case "walls":
      return [
        {
          id: "create",
          label: "Create",
          commands: [select, toolCommand("wall", "Wall", BrickWall, "W")],
        },
        ...options("wall"),
        { id: "edit", label: "Edit", commands: [remove, copyStorey] },
      ];
    case "foundations":
      return [
        {
          id: "create",
          label: "Create",
          commands: [
            select,
            toolCommand("foundation", "Foundation", SquareDashedBottom, "Shift+F"),
          ],
        },
        ...options("foundation"),
        {
          id: "soil",
          label: "Soil",
          commands: [
            { id: "soils-page", label: "Soil profiles", icon: Mountain, run: show("soils") },
            {
              id: "add-soil",
              label: "Add soil profile",
              icon: Mountain,
              run: () => openField("soils", "Name"),
            },
          ],
        },
        { id: "design", label: "Design", commands: [design] },
        {
          id: "output",
          label: "Output",
          commands: [table("foundations", "Foundations table"), drawings, bbs],
        },
      ];
    case "loads":
      return [
        {
          id: "cases",
          label: "Cases",
          commands: [
            loadTypes,
            {
              id: "library",
              label: "Library…",
              icon: Library,
              disabledReason: loadsReady ? undefined : "Reading the loads…",
              run: () => useLoadsStore.getState().setDialog("library"),
            },
          ],
        },
        {
          id: "assign",
          label: "Assign",
          commands: [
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
          id: "check",
          label: "Check",
          commands: [
            {
              id: "combinations",
              label: "Combinations",
              icon: Combine,
              disabledReason: loadsReady ? undefined : "Reading the loads…",
              run: () => useLoadsStore.getState().setDialog("combinations"),
            },
            table("columns", "Column loads"),
          ],
        },
      ];
    case "analysis":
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
              disabledReason: checking ? CHECK_RUNNING_REASON : null,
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
            rerun,
          ],
        },
        { id: "results", label: "Results", commands: [table("columns", "Column loads")] },
      ];
    case "design":
      return [
        { id: "run", label: "Run", commands: [design, rerun] },
        {
          id: "settings",
          label: "Settings",
          commands: [
            {
              id: "project-settings",
              label: "Project settings",
              icon: FolderCog,
              run: show("projectSetup"),
            },
          ],
        },
        {
          id: "review",
          label: "Review",
          commands: [
            table("beams", "Beams table"),
            table("slabs", "Slabs table"),
            table("column_design", "Columns table"),
            table("foundations", "Foundations table"),
          ],
        },
      ];
    case "detailing":
      return [
        { id: "details", label: "Details", commands: [drawings] },
        {
          id: "sheets",
          label: "Sheets",
          commands: [printDrawings("Print drawings…", "drawings"), exportDxf],
        },
        { id: "bars", label: "Bars", commands: [bbs] },
      ];
    case "reports":
      return [
        { id: "report", label: "Report", commands: [bbs] },
        {
          id: "export",
          label: "Export",
          commands: [pdf, printDrawings("Drawings PDF…", "reports")],
        },
      ];
  }
  return [];
}
