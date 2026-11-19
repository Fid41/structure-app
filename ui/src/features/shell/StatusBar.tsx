import { focusRing } from "../../components/styles";
import { CursorReadout } from "../canvas/CursorReadout";
import { ToolStatus } from "../canvas/ToolStatus";
import { EngineStatus } from "../engine/EngineStatus";
import { useErrorStore } from "../errors/errorStore";
import { SaveStatusText } from "../project/SaveStatusText";
import { useLayoutStore } from "./layoutStore";

/**
 * Errors counts the Errors panel entries; autosave state comes from the engine; the other
 * counts are placeholders until validation and design exist (specs 12, 17).
 * Each item carries a glyph and a label, so it reads without colour.
 */
export function StatusBar() {
  const drawerOpen = useLayoutStore((state) => state.bottomDrawerOpen);
  const setDrawerOpen = useLayoutStore((state) => state.setBottomDrawerOpen);
  const errorCount = useErrorStore((state) => state.errors.length);

  return (
    <footer className="flex h-7 items-center gap-4 border-t border-border bg-surface px-3 text-xs text-text-muted">
      <button
        type="button"
        aria-expanded={drawerOpen}
        onClick={() => setDrawerOpen(!drawerOpen)}
        className={`rounded px-1 hover:text-text ${errorCount > 0 ? "text-status-fail" : ""} ${focusRing}`}
      >
        ✗ Errors <span className="font-mono tabular-nums">{errorCount}</span>
      </button>
      <span>
        ⟳ Out of date <span className="font-mono tabular-nums">0</span>
      </span>
      <span>
        ✗ Fails <span className="font-mono tabular-nums">0</span>
      </span>
      <SaveStatusText />
      <div className="ml-auto flex items-center gap-4">
        <ToolStatus />
        <CursorReadout />
        <EngineStatus />
      </div>
    </footer>
  );
}
