import { useEffect } from "react";
import { useLayoutStore } from "./layoutStore";

/** Global layout shortcuts: Ctrl+B toggles the sidebar, Ctrl+J the calc panel. */
export function useShellShortcuts(): void {
  const toggleSidebar = useLayoutStore((state) => state.toggleSidebar);
  const toggleCalcPanel = useLayoutStore((state) => state.toggleCalcPanel);

  useEffect(() => {
    const actions: Record<string, () => void> = { b: toggleSidebar, j: toggleCalcPanel };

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
  }, [toggleSidebar, toggleCalcPanel]);
}
