// The Storeys tab (base level and the storey table) and the Grids tab (spec 09 step 2; split
// into two tabs by the UI restructure, unit 3.5f).
import { Trash2 } from "lucide-react";
import { useState } from "react";
import { Button } from "../../components/Button";
import { IconButton } from "../../components/IconButton";
import { Panel } from "../../components/Panel";
import { CommitMetres } from "../project/CommitFields";
import { ConfirmDelete } from "./ConfirmDelete";
import { GridEditor } from "./GridEditor";
import { StoreyTable } from "./StoreyTable";
import { selectedOfKind, useSelectionStore } from "../selection/selectionStore";
import { useGridsStoreysStore } from "./gridsStoreysStore";

const LOADING = <p className="p-4 text-sm text-text-muted">Loading grids and storeys…</p>;

export function StoreysScreen() {
  const view = useGridsStoreysStore((s) => s.view);
  const setBaseLevel = useGridsStoreysStore((s) => s.setBaseLevel);
  if (!view) return LOADING;
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-auto p-4">
      <h2 className="text-base font-semibold">Storeys</h2>
      <Panel title="Storeys">
        <div className="flex flex-col gap-3">
          <div className="w-44">
            <CommitMetres
              label="Base level (lowest storey)"
              text={view.base_level_text}
              onCommit={setBaseLevel}
            />
          </div>
          <StoreyTable storeys={view.storeys} unit={view.length_unit_label} />
        </div>
      </Panel>
    </div>
  );
}

export function GridsScreen() {
  const view = useGridsStoreysStore((s) => s.view);
  const { addGrid, deleteGrid } = useGridsStoreysStore();
  // Opens on the grid selected in the model tree, if any (unit 3.5c).
  const [chosen, setChosen] = useState<string | null>(
    () => selectedOfKind(useSelectionStore.getState().selectedIds, "grid")[0] ?? null,
  );
  const [deleting, setDeleting] = useState<string | null>(null);
  if (!view) return LOADING;
  const grid = view.grids.find((g) => g.id === chosen) ?? view.grids[0] ?? null;

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-auto p-4">
      <h2 className="text-base font-semibold">Grids</h2>
      <Panel title="Grids">
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <div role="group" aria-label="Grids" className="flex flex-wrap gap-1">
              {view.grids.map((g) => (
                <button
                  key={g.id}
                  type="button"
                  aria-pressed={g.id === grid?.id}
                  onClick={() => setChosen(g.id)}
                  className={`rounded border px-2 py-1 text-sm ${g.id === grid?.id ? "border-accent text-text" : "border-border text-text-muted"}`}
                >
                  {g.id} · {g.grid_type}
                </button>
              ))}
            </div>
            <Button onClick={() => void addGrid("orthogonal")}>Add orthogonal grid</Button>
            <Button onClick={() => void addGrid("skewed")}>Add skewed grid</Button>
            {grid && (
              <IconButton
                icon={Trash2}
                label={`Delete grid ${grid.id}`}
                onClick={() => setDeleting(grid.id)}
              />
            )}
          </div>
          {grid ? (
            <GridEditor
              grid={grid}
              unit={view.length_unit_label}
              bayExample={view.bay_entry_example}
            />
          ) : (
            <p className="text-sm text-text-muted">No grids yet.</p>
          )}
        </div>
      </Panel>
      <ConfirmDelete
        what={deleting ? `grid ${deleting}` : null}
        onCancel={() => setDeleting(null)}
        onConfirm={() => {
          if (deleting) void deleteGrid(deleting);
          setDeleting(null);
        }}
      />
    </div>
  );
}
