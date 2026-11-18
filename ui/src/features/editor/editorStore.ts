// Editor UI state that is not part of the model (not saved): the storey shown on the plan,
// the active tool (spec 10 step 2b) and a beam waiting for its end point.
import { create } from "zustand";
import type { WorldPoint } from "../canvas/transform";

export type Tool = "select" | "column" | "beam";

/** Where a placement goes: a snapped plan point in world mm, or an existing node. */
export type PlacementLocation = { x_mm: number; y_mm: number } | { node: string };

/** The first click of a beam: what is sent and where to draw the rubber band from. */
export interface BeamStart {
  location: PlacementLocation;
  point: WorldPoint;
}

/** A delete waiting for the user's confirmation, with the engine's preview. */
export interface PendingDelete {
  elements: string[];
  dependents: string[];
  loads: string[];
}

interface EditorState {
  /** The storey picked in the top bar; null = the lowest storey. */
  currentStoreyId: string | null;
  tool: Tool;
  beamStart: BeamStart | null;
  /** Chain mode: the end of a beam starts the next one (spec 10 §2). */
  chain: boolean;
  pendingDelete: PendingDelete | null;
  setPendingDelete: (pending: PendingDelete | null) => void;
  setCurrentStorey: (id: string) => void;
  setTool: (tool: Tool) => void;
  setBeamStart: (start: BeamStart | null) => void;
  setChain: (chain: boolean) => void;
  reset: () => void;
}

export const useEditorStore = create<EditorState>()((set) => ({
  currentStoreyId: null,
  tool: "select",
  beamStart: null,
  chain: true,
  pendingDelete: null,
  setPendingDelete: (pendingDelete) => set({ pendingDelete }),
  setCurrentStorey: (id) => set({ currentStoreyId: id, beamStart: null }),
  setTool: (tool) => set({ tool, beamStart: null }),
  setBeamStart: (beamStart) => set({ beamStart }),
  setChain: (chain) => set({ chain }),
  reset: () => set({ currentStoreyId: null, tool: "select", beamStart: null, pendingDelete: null }),
}));

/** The storey to show: the picked one while it exists, else the lowest (stored first). */
export function shownStoreyId(
  currentStoreyId: string | null,
  storeys: readonly { id: string }[],
): string | null {
  if (currentStoreyId !== null && storeys.some((s) => s.id === currentStoreyId)) {
    return currentStoreyId;
  }
  return storeys[0]?.id ?? null;
}
