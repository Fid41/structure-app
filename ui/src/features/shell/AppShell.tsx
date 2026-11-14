import { Drawer } from "../../components/Drawer";
import { CalcPanelDock } from "./CalcPanelDock";
import { ErrorsPanel } from "../errors/ErrorsPanel";
import { ExportPdfModal } from "../quick-beam/ExportPdfModal";
import { QuickBeamForm } from "../quick-beam/QuickBeamForm";
import { useQuickBeamStore } from "../quick-beam/quickBeamStore";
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

  return (
    <div className="flex h-screen flex-col bg-bg font-sans text-text">
      <TopBar />
      <div className="flex min-h-0 flex-1">
        <Sidebar />
        <main className="flex min-w-0 flex-1 flex-col">
          {mainView === "quickBeam" ? <QuickBeamForm /> : <CanvasArea />}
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
