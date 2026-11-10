import { focusRing } from "../../components/styles";
import { EngineStatus } from "../engine/EngineStatus";
import { useLayoutStore } from "./layoutStore";

/**
 * Counts are placeholders until validation and design exist (specs 12, 17).
 * Each item carries a glyph and a label, so it reads without colour.
 */
export function StatusBar() {
  const drawerOpen = useLayoutStore((state) => state.bottomDrawerOpen);
  const setDrawerOpen = useLayoutStore((state) => state.setBottomDrawerOpen);

  return (
    <footer className="flex h-7 items-center gap-4 border-t border-border bg-surface px-3 text-xs text-text-muted">
      <button
        type="button"
        aria-expanded={drawerOpen}
        onClick={() => setDrawerOpen(!drawerOpen)}
        className={`rounded px-1 hover:text-text ${focusRing}`}
      >
        ✗ Errors <span className="font-mono tabular-nums">0</span>
      </button>
      <span>
        ⟳ Out of date <span className="font-mono tabular-nums">0</span>
      </span>
      <span>
        ✗ Fails <span className="font-mono tabular-nums">0</span>
      </span>
      <span>– Autosave not available</span>
      <div className="ml-auto">
        <EngineStatus />
      </div>
    </footer>
  );
}
