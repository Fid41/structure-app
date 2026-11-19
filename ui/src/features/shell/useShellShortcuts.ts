import { useEffect } from "react";
import { useProjectStore } from "../project/projectStore";
import { useLayoutStore } from "./layoutStore";
import { TABS, tabEnabled } from "./tabs";

/** Global layout shortcuts: Ctrl+B toggles the sidebar, Ctrl+J the calc panel, Ctrl+1…Ctrl+9
 * open the page tabs in order (a tab that needs a project does nothing without one). */
export function useShellShortcuts(): void {
  const toggleSidebar = useLayoutStore((state) => state.toggleSidebar);
  const toggleCalcPanel = useLayoutStore((state) => state.toggleCalcPanel);
  const setMainView = useLayoutStore((state) => state.setMainView);

  useEffect(() => {
    const actions: Record<string, () => void> = { b: toggleSidebar, j: toggleCalcPanel };
    TABS.forEach((tab, index) => {
      actions[String(index + 1)] = () => {
        if (tabEnabled(tab.id, useProjectStore.getState().opened !== null)) setMainView(tab.view);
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
