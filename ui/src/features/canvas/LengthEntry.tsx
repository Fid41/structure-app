// Tab length box for a free (cantilever) beam end (spec 10 step 2d). Opens with Tab once a
// beam start is placed; Enter sends the length as typed (project unit, the engine
// converts) toward the cursor, or along a grid line the start and the cursor's snap share;
// Esc closes it and keeps the start.
import { useState, type KeyboardEvent } from "react";
import { Input } from "../../components/Input";
import { useEditorStore } from "../editor/editorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { useCanvasStore } from "./canvasStore";
import { freeEnd, typedLength } from "./placement";

export const NO_DIRECTION_HINT = "Point the cursor the way the cantilever goes";

export function LengthEntry({ storeyId }: { storeyId: string }) {
  const unit = useGridsStoreysStore((s) => s.view?.cursor.unit_label ?? "");
  const [text, setText] = useState("");

  async function submit(): Promise<void> {
    const editor = useEditorStore.getState();
    const start = editor.beamStart;
    const length = typedLength(text);
    if (start === null || length === null) return;
    const { snap, cursor, setHint } = useCanvasStore.getState();
    const end = freeEnd(start, snap, cursor, length);
    if (end === null) {
      setHint(NO_DIRECTION_HINT);
      return;
    }
    const store = useGridsStoreysStore.getState();
    const ok = await store.command({
      type: "add_beam",
      storey_id: storeyId,
      start: start.location,
      end,
    });
    const after = useEditorStore.getState();
    if (!ok) {
      after.setLengthEntry(false);
      return;
    }
    // Chain: the next beam starts at the tip (the new beam is the last in the view).
    const tip = useGridsStoreysStore.getState().view?.beams.at(-1);
    after.setBeamStart(
      after.chain && tip?.free_end
        ? { location: { node: tip.end_node }, point: tip.free_end, lines: [] }
        : null,
    );
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>): void {
    if (event.key === "Enter") {
      event.preventDefault();
      void submit();
    } else if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      useEditorStore.getState().setLengthEntry(false);
    }
  }

  return (
    <div className="absolute bottom-3 left-3 w-56 rounded border border-border bg-surface p-2 shadow">
      <Input
        autoFocus
        label="Cantilever length (Enter to place, Esc to close)"
        unit={unit}
        inputMode="decimal"
        value={text}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={onKeyDown}
      />
    </div>
  );
}
