// Tab box for a cantilever slab (spec 10 step 3c). With the slab tool next to a beam outside
// every panel, Tab opens it for that beam and the cursor point (its side); Enter sends the
// clear projection from the beam's outer face as typed (project unit; the engine converts
// and checks the back slab); Esc closes it. A refusal goes to the Errors panel.
import { useState, type KeyboardEvent } from "react";
import { Input } from "../../components/Input";
import { useEditorStore } from "../editor/editorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { typedLength } from "./placement";

export function CantileverSlabEntry({ storeyId }: { storeyId: string }) {
  const unit = useGridsStoreysStore((s) => s.view?.cursor.unit_label ?? "");
  const target = useEditorStore((s) => s.slabCantilever);
  const [text, setText] = useState("");

  function submit(): void {
    const projection = typedLength(text);
    if (target === null || projection === null) return;
    useEditorStore.getState().setSlabCantilever(null);
    void useGridsStoreysStore.getState().command({
      type: "add_cantilever_slab",
      storey_id: storeyId,
      support: target.support,
      projection,
      toward_x_mm: target.toward.x_mm,
      toward_y_mm: target.toward.y_mm,
    });
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>): void {
    if (event.key === "Enter") {
      event.preventDefault();
      submit();
    } else if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      useEditorStore.getState().setSlabCantilever(null);
    }
  }

  return (
    <div className="absolute bottom-3 left-3 w-64 rounded border border-border bg-surface p-2 shadow">
      <Input
        autoFocus
        label={`Cantilever slab off ${target?.support ?? ""}: projection from the beam face (Enter to place, Esc to close)`}
        unit={unit}
        inputMode="decimal"
        value={text}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={onKeyDown}
      />
    </div>
  );
}
