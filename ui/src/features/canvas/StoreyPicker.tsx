// The storey shown on the plan (spec 09; moved from the tab row to the canvas toolbar beside
// the 2D Plan / 3D / Split switch in spec 28). Listed top-down as in the storey table; the
// explorer's storey click sets the same storey.
import { Select } from "../../components/Select";
import { shownStoreyId, useEditorStore } from "../editor/editorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";

export function StoreyPicker() {
  const storeys = useGridsStoreysStore((s) => s.view?.storeys ?? null);
  const current = useEditorStore((s) => s.currentStoreyId);
  const setCurrent = useEditorStore((s) => s.setCurrentStorey);
  if (!storeys || storeys.length === 0) {
    return (
      <Select
        label="Storey"
        hideLabel
        options={[{ value: "", label: "No storeys" }]}
        disabled
        className="w-40"
      />
    );
  }
  const options = [...storeys]
    .reverse()
    .map((s) => ({ value: s.id, label: `${s.name} (${s.level_text})` }));
  return (
    <Select
      label="Storey"
      hideLabel
      options={options}
      value={shownStoreyId(current, storeys) ?? ""}
      onChange={(event) => setCurrent(event.target.value)}
      className="w-40"
    />
  );
}
