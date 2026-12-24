import { BbsPage } from "../bbs/BbsPage";
import { DrawingsPage } from "../drawings/DrawingsPage";
import { useDrawingsStore } from "../drawings/drawingsStore";
import { useBbsStore } from "../bbs/bbsStore";
import { ResultsPage } from "../results/BeamsPage";
import { useAnalysisStore } from "../analysis/analysisStore";
import { CalcPanelDock } from "./CalcPanelDock";
import { ProblemsDrawer } from "../validation/ProblemsDrawer";
import { useValidationStore } from "../validation/validationStore";
import { ExportPdfModal } from "../quick-beam/ExportPdfModal";
import { RecoverHost } from "../ribbon/FileTabParts";
import { PrintDrawingsDialog } from "../drawings/PrintDrawingsDialog";
import { usePrintStore } from "../drawings/printStore";
import { QuickBeamForm } from "../quick-beam/QuickBeamForm";
import { useQuickBeamStore } from "../quick-beam/quickBeamStore";
import { NoticeBanner } from "../project/NoticeBanner";
import { ProjectSetup } from "../project/ProjectSetup";
import { useProjectStore } from "../project/projectStore";
import { StartScreen } from "../start/StartScreen";
import { useEffect } from "react";
import { AssignLoadDialog } from "../loads/AssignLoadDialog";
import { CombinationsDialog } from "../loads/CombinationsDialog";
import { LibraryDialog } from "../loads/LibraryDialog";
import { LoadTypesDialog } from "../loads/LoadTypesDialog";
import { useLoadsSync } from "../loads/loadsStore";
import { useCanvasStore } from "../canvas/canvasStore";
import { PlanArea } from "../view3d/PlanArea";
import { useView3dStore } from "../view3d/view3dStore";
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
  useLoadsSync();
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
    useView3dStore.getState().reset();
    useSelectionStore.getState().clear();
    resetUnderlayStore();
    useAnalysisStore.getState().reset();
    useBbsStore.getState().reset();
    useDrawingsStore.getState().reset();
    usePrintStore.getState().close(); // the paper size stays for the session
    resetPlanGeometry();
    // The model check: run once on open (Validate re-runs it), cleared on close.
    const check = useValidationStore.getState();
    check.clear();
    // The ribbon (spec 28): File on the Start screen, Home once a project is open.
    useLayoutStore.getState().setRibbonTab(projectPath === null ? "file" : "home");
    if (projectPath === null) grids.clear();
    else {
      void grids.load();
      void check.validate();
    }
  }, [projectPath]);

  let main;
  if (mainView === "quickBeam") main = <QuickBeamForm />;
  else if (mainView === "newProject" && !projectOpen) main = <ProjectSetup mode="new" />;
  else if (!projectOpen) main = <StartScreen />;
  else if (mainView === "projectSetup") main = <ProjectSetup mode="edit" />;
  else if (mainView === "grids") main = <GridsScreen />;
  else if (mainView === "storeys") main = <StoreysScreen />;
  else if (mainView === "soils") main = <SoilsScreen />;
  else if (mainView === "results") main = <ResultsPage />;
  else if (mainView === "reports") main = <BbsPage />;
  else if (mainView === "drawings") main = <DrawingsPage />;
  else main = <PlanArea />;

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
          <ProblemsDrawer />
        </main>
        <CalcPanelDock />
      </div>
      <StatusBar />
      {/* One dialog for the calc panel's Export PDF and the top bar's PDF. */}
      <ExportPdfModal open={exportOpen} onOpenChange={setExportOpen} />
      <DeleteElementsDialog />
      <CopyStoreyDialog />
      <LoadTypesDialog />
      <AssignLoadDialog />
      <LibraryDialog />
      <CombinationsDialog />
      <SettingsDialog />
      <RecoverHost />
      <PrintDrawingsDialog />
      <UnderlayDialog />
    </div>
  );
}
