import { useEffect } from "react";
import { useProjectStore } from "../project/projectStore";
import { useLayoutStore } from "./layoutStore";
import { PAGES, pageEnabled } from "./tabs";

/** Global layout shortcuts: Ctrl+B toggles the sidebar, Ctrl+J the calc panel, Ctrl+1…Ctrl+9
 * open the pages in order and select the ribbon tab that owns each (spec 28; a page that needs
 * a project does nothing without one). */
export function useShellShortcuts(): void {
  const toggleSidebar = useLayoutStore((state) => state.toggleSidebar);
  const toggleCalcPanel = useLayoutStore((state) => state.toggleCalcPanel);
  const setMainView = useLayoutStore((state) => state.setMainView);

  useEffect(() => {
    const actions: Record<string, () => void> = { b: toggleSidebar, j: toggleCalcPanel };
    PAGES.forEach((page, index) => {
      actions[String(index + 1)] = () => {
        if (!pageEnabled(page, useProjectStore.getState().opened !== null)) return;
        setMainView(page.view);
        useLayoutStore.getState().setRibbonTab(page.owner);
      };
    });

    function onKeyDown(event: KeyboardEvent): void {
      if (!event.ctrlKey || event.altKey || event.shiftKey || event.metaKey) return;
      const action = actions[event.key.toLowerCase()];
      if (action) {
        event.preventDefault();
        action();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [toggleSidebar, toggleCalcPanel, setMainView]);
}
