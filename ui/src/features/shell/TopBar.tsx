import { useId } from "react";
import { Button, type ButtonVariant } from "../../components/Button";
import { Select } from "../../components/Select";
import { focusRing } from "../../components/styles";
import { Tooltip } from "../../components/Tooltip";
import { useProjectStore } from "../project/projectStore";
import { useQuickBeamStore } from "../quick-beam/quickBeamStore";
import { shownStoreyId, useEditorStore } from "../editor/editorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { ThemeToggle } from "./ThemeToggle";

/** Model actions are wired by later specs; until then each says why it is unavailable. */
const MODEL_REASON = "Available when you create a building model (spec 10+)";
const MODEL_ACTIONS = ["Validate", "Analyse", "Design", "Re-run out-of-date"] as const;
const PDF_REASON = "Run a design first";

export function TopBar() {
  const canExport = useQuickBeamStore((s) => s.result !== null && s.resultRequest !== null);
  const openExport = useQuickBeamStore((s) => s.setExportOpen);
  const opened = useProjectStore((s) => s.opened);
  const busy = useProjectStore((s) => s.busy);
  const closeProject = useProjectStore((s) => s.closeProject);

  return (
    <header className="flex items-end gap-3 border-b border-border bg-surface px-3 py-2 text-text">
      <h1 className="max-w-64 self-center truncate text-sm font-semibold">
        {opened ? opened.project.settings.name || "Untitled" : "No project open"}
      </h1>
      <span className="self-center rounded border border-border px-2 py-0.5 text-xs text-text-muted">
        {/* The engine's short code label, as on the calc sheet header. */}
        {opened ? opened.code_label : "No code"}
      </span>
      {opened && (
        <Button className="self-center" disabled={busy} onClick={() => void closeProject()}>
          Close project
        </Button>
      )}
      <StoreyPicker />
      <div className="ml-auto flex items-center gap-2" role="toolbar" aria-label="Model actions">
        {MODEL_ACTIONS.map((action) => (
          <DisabledAction
            key={action}
            label={action}
            reason={MODEL_REASON}
            variant={action === "Design" ? "primary" : "secondary"}
          />
        ))}
        {canExport ? (
          // Single element (the shown quick beam); multi-element reports are spec 24.
          <Tooltip content="Export the calc sheet of the shown result">
            <Button variant="secondary" onClick={() => openExport(true)}>
              PDF
            </Button>
          </Tooltip>
        ) : (
          <DisabledAction label="PDF" reason={PDF_REASON} variant="secondary" />
        )}
      </div>
      <div className="self-center border-l border-border pl-2">
        <ThemeToggle />
      </div>
    </header>
  );
}

interface DisabledActionProps {
  label: string;
  reason: string;
  variant: ButtonVariant;
}

/** A disabled action with its reason as a tooltip and as the button's description. A
 * disabled button gets no pointer or focus events, so the focusable wrapper is the trigger. */
function DisabledAction({ label, reason, variant }: DisabledActionProps) {
  const reasonId = useId();
  return (
    <Tooltip content={reason}>
      <span tabIndex={0} className={`inline-flex cursor-not-allowed rounded ${focusRing}`}>
        <Button
          variant={variant}
          disabled
          aria-describedby={reasonId}
          className="pointer-events-none"
        >
          {label}
        </Button>
        <span id={reasonId} className="sr-only">
          {reason}
        </span>
      </span>
    </Tooltip>
  );
}

/** The storey shown on the plan, listed top-down as in the storey table. */
function StoreyPicker() {
  const storeys = useGridsStoreysStore((s) => s.view?.storeys ?? null);
  const current = useEditorStore((s) => s.currentStoreyId);
  const setCurrent = useEditorStore((s) => s.setCurrentStorey);
  if (!storeys || storeys.length === 0) {
    return (
      <Select
        label="Storey"
        options={[{ value: "", label: "No storeys" }]}
        disabled
        className="w-48"
      />
    );
  }
  const options = [...storeys]
    .reverse()
    .map((s) => ({ value: s.id, label: `${s.name} (${s.level_text})` }));
  return (
    <Select
      label="Storey"
      options={options}
      value={shownStoreyId(current, storeys) ?? ""}
      onChange={(event) => setCurrent(event.target.value)}
      className="w-48"
    />
  );
}
