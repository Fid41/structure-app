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
import { CanvasArea } from "./CanvasArea";
import { useLayoutStore } from "./layoutStore";
import { Sidebar } from "./Sidebar";
import { StatusBar } from "./StatusBar";
import { TopBar } from "./TopBar";
import { useShellShortcuts } from "./useShellShortcuts";

/** Main window layout (ui-context.md §3). */
export function AppShell() {
  useShellShortcuts();
  const drawerOpen = useLayoutStore((state) => state.bottomDrawerOpen);
  const setDrawerOpen = useLayoutStore((state) => state.setBottomDrawerOpen);
  const mainView = useLayoutStore((state) => state.mainView);
  const exportOpen = useQuickBeamStore((state) => state.exportOpen);
  const setExportOpen = useQuickBeamStore((state) => state.setExportOpen);
  const projectOpen = useProjectStore((state) => state.opened !== null);

  useEffect(() => {
    // After a reload the engine may still hold an open project.
    const { loadCurrent, refreshRecent } = useProjectStore.getState();
    void loadCurrent();
    void refreshRecent();
  }, []);

  let main;
  if (mainView === "quickBeam") main = <QuickBeamForm />;
  else if (mainView === "newProject" && !projectOpen) main = <ProjectSetup mode="new" />;
  else if (!projectOpen) main = <StartScreen />;
  else if (mainView === "projectSetup") main = <ProjectSetup mode="edit" />;
  else main = <CanvasArea />;

  return (
    <div className="flex h-screen flex-col bg-bg font-sans text-text">
      <TopBar />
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
    </div>
  );
}
