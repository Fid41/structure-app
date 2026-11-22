import { Drawer } from "../../components/Drawer";
import { CalcPanelDock } from "./CalcPanelDock";
import { ErrorsPanel } from "../errors/ErrorsPanel";
import { ExportPdfModal } from "../quick-beam/ExportPdfModal";
import { QuickBeamForm } from "../quick-beam/QuickBeamForm";
import { useQuickBeamStore } from "../quick-beam/quickBeamStore";
import { NoticeBanner } from "../project/NoticeBanner";
import { ProjectSetup } from "../project/ProjectSetup";
import { useProjectStore } from "../project/projectStore";
import { StartScreen } from "../start/StartScreen";
import { useEffect } from "react";
import { useCanvasStore } from "../canvas/canvasStore";
import { PlanCanvas } from "../canvas/PlanCanvas";
import { useSelectionStore } from "../selection/selectionStore";
import { useEditorStore } from "../editor/editorStore";
import { GridsScreen, StoreysScreen } from "../grids-storeys/GridsStoreysScreen";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { SoilsScreen } from "../soils/SoilsScreen";
import { useLayoutStore } from "./layoutStore";
import { Sidebar } from "./Sidebar";
import { StatusBar } from "./StatusBar";
import { TabBar } from "./TabBar";
import { Ribbon } from "../ribbon/Ribbon";
import { TopBar } from "./TopBar";
import { useShellShortcuts } from "./useShellShortcuts";
import { useFileShortcuts } from "./fileActions";
import { useUndoShortcuts } from "../editor/useEditorShortcuts";
import { useShowSelection } from "../properties/useShowSelection";
import { DeleteElementsDialog } from "../properties/DeleteElementsDialog";
import { CopyStoreyDialog } from "../editor/CopyStoreyDialog";
import { SettingsDialog } from "../settings/SettingsDialog";
import { useAppSettingsStore } from "../settings/appSettings";
import { UnderlayDialog } from "../underlay/UnderlayDialog";
import { resetUnderlayStore } from "../underlay/underlayStore";
import { resetPlanGeometry } from "../underlay/planGeometryStore";

/** Main window layout (ui-context.md §3): top bar, page tabs, explorer sidebar, main area,
 * right dock, status bar. */
export function AppShell() {
  useShellShortcuts();
  useFileShortcuts();
  useUndoShortcuts();
  useShowSelection();
  const drawerOpen = useLayoutStore((state) => state.bottomDrawerOpen);
  const setDrawerOpen = useLayoutStore((state) => state.setBottomDrawerOpen);
  const mainView = useLayoutStore((state) => state.mainView);
  const exportOpen = useQuickBeamStore((state) => state.exportOpen);
  const setExportOpen = useQuickBeamStore((state) => state.setExportOpen);
  const projectOpen = useProjectStore((state) => state.opened !== null);
  const projectPath = useProjectStore((state) => state.opened?.path ?? null);

  useEffect(() => {
    // After a reload the engine may still hold an open project.
    const { loadCurrent, refreshRecent } = useProjectStore.getState();
    void (async () => {
      await Promise.all([loadCurrent(), refreshRecent()]);
      // "Show the Start screen on launch" off: reopen the last project (unit 3.5g-3).
      if (!useAppSettingsStore.getState().settings.show_start_screen)
        await useProjectStore.getState().reopenLastProject();
    })();
  }, []);

  useEffect(() => {
    // Grids and storeys follow the open project: loaded on open, cleared on close.
    const grids = useGridsStoreysStore.getState();
    useEditorStore.getState().reset();
    useCanvasStore.getState().reset();
    useSelectionStore.getState().clear();
    resetUnderlayStore();
    resetPlanGeometry();
    if (projectPath === null) grids.clear();
    else void grids.load();
  }, [projectPath]);

  let main;
  if (mainView === "quickBeam") main = <QuickBeamForm />;
  else if (mainView === "newProject" && !projectOpen) main = <ProjectSetup mode="new" />;
  else if (!projectOpen) main = <StartScreen />;
  else if (mainView === "projectSetup") main = <ProjectSetup mode="edit" />;
  else if (mainView === "grids") main = <GridsScreen />;
  else if (mainView === "storeys") main = <StoreysScreen />;
  else if (mainView === "soils") main = <SoilsScreen />;
  else main = <PlanCanvas />;

  return (
    <div className="flex h-screen flex-col bg-bg font-sans text-text">
      <TopBar />
      <TabBar />
      <Ribbon />
      <NoticeBanner />
      <div className="flex min-h-0 flex-1">
        <Sidebar />
        <main className="flex min-w-0 flex-1 flex-col">
          {main}
          <div className={drawerOpen ? "h-48 [&>section]:h-full" : undefined}>
            <Drawer open={drawerOpen} onClose={() => setDrawerOpen(false)} title="Errors">
              <ErrorsPanel />
            </Drawer>
          </div>
        </main>
        <CalcPanelDock />
      </div>
      <StatusBar />
      {/* One dialog for the calc panel's Export PDF and the top bar's PDF. */}
      <ExportPdfModal open={exportOpen} onOpenChange={setExportOpen} />
      <DeleteElementsDialog />
      <CopyStoreyDialog />
      <SettingsDialog />
      <UnderlayDialog />
    </div>
  );
}
