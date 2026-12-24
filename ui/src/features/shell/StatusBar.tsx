import { focusRing } from "../../components/styles";
import { AnalysisStatus } from "../analysis/AnalysisStatus";
import { CursorReadout } from "../canvas/CursorReadout";
import { ToolStatus } from "../canvas/ToolStatus";
import { EngineStatus } from "../engine/EngineStatus";
import { useProjectStore } from "../project/projectStore";
import { useErrorStore } from "../errors/errorStore";
import { SaveStatusText } from "../project/SaveStatusText";
import { useReportStale, useValidationStore } from "../validation/validationStore";
import { useLayoutStore } from "./layoutStore";

/**
 * The model check's errors and warnings (spec 12 step 2; a click opens the Model check tab),
 * the app's messages only while there are any, autosave state from the engine; out of date
 * and fails are placeholders until design exists (spec 17). Each item carries a glyph and a
 * label, so it reads without colour.
 */
export function StatusBar() {
  const openDrawer = useLayoutStore((state) => state.openDrawer);
  const messages = useErrorStore((state) => state.errors.length);
  // elements whose last design failed (engine statuses; spec 18)
  const fails = useProjectStore(
    (state) =>
      state.opened?.project.results.filter(
        (r) => r.status === "fail" || r.status === "override_fail",
      ).length ?? 0,
  );
  const report = useValidationStore((state) => state.report);
  const stale = useReportStale();
  const errors = report?.error_count ?? 0;
  const warnings = report?.warning_count ?? 0;

  return (
    <footer className="flex h-7 items-center gap-4 border-t border-border bg-surface px-3 text-xs text-text-muted">
      <button
        type="button"
        aria-label={
          report === null
            ? "Model check: not checked yet"
            : `Model check: ${report.summary_text}${stale ? ", out of date" : ""}`
        }
        onClick={() => openDrawer("check")}
        className={`flex items-center gap-2 rounded px-1 hover:text-text ${focusRing}`}
      >
        {report === null ? (
          <span>– Not checked</span>
        ) : (
          <>
            <span className={errors > 0 ? "text-status-fail-text" : ""}>
              ✗ Errors <span className="font-mono tabular-nums">{errors}</span>
            </span>
            <span className={warnings > 0 ? "text-status-warn-text" : ""}>
              ⚠ Warnings <span className="font-mono tabular-nums">{warnings}</span>
            </span>
            {stale && <span className="text-status-warn-text">⟳ out of date</span>}
          </>
        )}
      </button>
      {messages > 0 && (
        <button
          type="button"
          onClick={() => openDrawer("messages")}
          className={`rounded px-1 text-status-fail-text hover:text-text ${focusRing}`}
        >
          Messages <span className="font-mono tabular-nums">{messages}</span>
        </button>
      )}
      <AnalysisStatus />
      <span className={fails > 0 ? "text-status-fail-text" : undefined}>
        ✗ Fails <span className="font-mono tabular-nums">{fails}</span>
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
