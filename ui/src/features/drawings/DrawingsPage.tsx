import { Maximize2, Minimize2, PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { useEffect } from "react";
import { IconButton } from "../../components/IconButton";
import { useResultsKey } from "../results/tableParts";
import { useLayoutStore } from "../shell/layoutStore";
import { selectedOfKind, selectionKey, useSelectionStore } from "../selection/selectionStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { DrawingSheet } from "./DrawingSheet";
import { shownId, useDrawingsStore, type DrawingHead } from "./drawingsStore";

const KINDS: readonly (readonly [DrawingHead["kind"], string])[] = [
  ["beam", "Beams"],
  ["slab", "Slabs"],
  ["column", "Columns"],
  ["foundation", "Foundations"],
];

/** Typing in a field: F stays a letter. */
function typing(target: EventTarget | null): boolean {
  return (
    target instanceof HTMLElement &&
    (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName))
  );
}

/** Drawings tab (spec 26 step 2, unit 6.4a-2): the member drawings the engine made from the
 * stored designs, one sheet at a time. A list row opens its drawing and selects its members
 * everywhere; rows naming a selected element are tinted. The sheet fills the centre; the
 * drawing's edits are in the right dock's Drawing tab, opened with the page. The list folds to
 * a strip; F shows the sheet alone over the whole window (Esc or F restores). */
export function DrawingsPage() {
  const resultsKey = useResultsKey();
  const { list, openId, drawing, refused, label, load, open, pickLabel } = useDrawingsStore();
  const { listCollapsed, setListCollapsed, fullScreen, setFullScreen } = useDrawingsStore();
  const selected = useSelectionStore((s) => s.selectedIds);
  const select = useSelectionStore((s) => s.select);
  const command = useGridsStoreysStore((s) => s.command);
  useEffect(() => load(resultsKey), [load, resultsKey]);
  useEffect(() => {
    useLayoutStore.getState().openDrawingTab();
    return () => {
      useLayoutStore.getState().leaveDrawingTab();
      useDrawingsStore.getState().setFullScreen(false);
    };
  }, []);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.altKey || e.metaKey || typing(e.target)) return;
      const on = useDrawingsStore.getState().fullScreen;
      if (e.key === "f" || e.key === "F") setFullScreen(!on);
      else if (e.key === "Escape" && on) setFullScreen(false);
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [setFullScreen]);

  const chosen = new Set(selectedOfKind(selected, "element"));
  const shown = shownId(list, openId);
  const head = list?.drawings.find((d) => d.id === shown);

  return (
    <section aria-label="Member drawings" className="flex min-h-0 flex-1">
      {listCollapsed ? (
        <div className="flex w-10 shrink-0 flex-col items-center border-r border-border py-1.5">
          <IconButton
            icon={PanelLeftOpen}
            label="Expand drawing list"
            aria-expanded={false}
            onClick={() => setListCollapsed(false)}
          />
        </div>
      ) : (
        <nav
          aria-label="Drawings"
          className="w-56 shrink-0 overflow-auto border-r border-border p-2 text-sm"
        >
          <div className="flex justify-end">
            <IconButton
              icon={PanelLeftClose}
              label="Collapse drawing list"
              aria-expanded
              onClick={() => setListCollapsed(true)}
            />
          </div>
          {list?.drawings.length === 0 && (
            <p className="text-text-muted">No drawings: run Design to make them.</p>
          )}
          {KINDS.map(([kind, heading]) => {
            const heads = list?.drawings.filter((d) => d.kind === kind) ?? [];
            if (heads.length === 0) return null;
            return (
              <div key={kind} className="mb-2">
                <h3 className="text-xs text-text-muted">{heading}</h3>
                <ul>
                  {heads.map((d) => (
                    <li key={d.id}>
                      <button
                        type="button"
                        aria-current={d.id === shown ? "true" : undefined}
                        onClick={() => {
                          open(d.id);
                          select(d.members.map((m) => selectionKey("element", m)));
                        }}
                        className={`w-full rounded px-1 py-0.5 text-left ${
                          d.members.some((m) => chosen.has(m)) ? "bg-selection" : "hover:bg-bg"
                        } ${d.id === shown ? "border-l-2 border-accent font-semibold" : ""}`}
                      >
                        {d.title}
                        {d.reason !== "" && (
                          <span className="block text-xs">
                            <span aria-hidden="true" className="text-status-fail-text">
                              ✗{" "}
                            </span>
                            Not available
                          </span>
                        )}
                        {d.out_of_date && (
                          <span className="block text-xs">
                            <span aria-hidden="true" className="text-status-warn-text">
                              ⟳{" "}
                            </span>
                            Out of date
                          </span>
                        )}
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
        </nav>
      )}
      <div className="flex min-w-0 flex-1 flex-col gap-1 p-2">
        <header className="flex flex-wrap items-baseline gap-2">
          <h2 className="text-base font-semibold">
            {drawing?.title_lines.join(" ") ?? head?.title ?? "Member drawings"}
          </h2>
          {list && (
            <span className="rounded border border-border px-1.5 py-0.5 text-xs text-text-muted">
              {list.code_label}
            </span>
          )}
        </header>
        {drawing?.out_of_date && (
          <p role="status" className="font-semibold text-status-fail-text">
            <span aria-hidden="true">✗ </span>OUT OF DATE: inputs changed since this design. Re-run
            Design before issuing.
          </p>
        )}
        {(drawing ?? head)?.provisional_marks && (
          <p className="font-semibold">
            PROVISIONAL MARKS: may change when all members are designed
          </p>
        )}
        {refused && (
          <p role="alert" className="border-l-4 border-status-fail pl-2">
            {head ? "Drawing not available" : "Drawings not available"}: {refused}
          </p>
        )}
        {drawing && !refused && (
          <div
            data-testid="sheet-area"
            className={
              fullScreen
                ? "fixed inset-0 z-40 flex flex-col bg-bg"
                : "relative flex min-h-0 flex-1 flex-col"
            }
          >
            <DrawingSheet drawing={drawing} label={label} onPick={pickLabel} onMove={command} />
            <IconButton
              icon={fullScreen ? Minimize2 : Maximize2}
              label={fullScreen ? "Exit full screen (F or Esc)" : "Full screen (F)"}
              aria-pressed={fullScreen}
              onClick={() => setFullScreen(!fullScreen)}
              className="absolute bottom-2 right-2"
            />
          </div>
        )}
      </div>
    </section>
  );
}
