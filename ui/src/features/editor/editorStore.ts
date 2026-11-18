// Editor UI state that is not part of the model (not saved): the storey shown on the plan,
// the active tool (spec 10 step 2b), a beam waiting for its end point and a wall being drawn
// (step 3b).
import { create } from "zustand";
import type { LineRef } from "../canvas/snapping";
import type { WorldPoint } from "../canvas/transform";

export type Tool = "select" | "column" | "beam" | "slab" | "wall";

/** Where a placement goes: a snapped plan point in world mm, or an existing node. */
export type PlacementLocation = { x_mm: number; y_mm: number } | { node: string };

/** The first click of a beam: what is sent and where to draw the rubber band from. */
export interface BeamStart {
  location: PlacementLocation;
  point: WorldPoint;
  /** Grid lines through the start (from its snap): a free end can run along one. */
  lines: LineRef[];
}

/** A clicked wall point: what is sent and where it is drawn. */
export interface WallPoint {
  location: PlacementLocation;
  point: WorldPoint;
}

/** Wall tool options (toolbar): the top storey (null = the shown storey) and the core flag. */
export interface WallOptions {
  storeyTo: string | null;
  isCore: boolean;
}

/** The Tab box for a cantilever slab (spec 10 step 3c): the beam and the cursor point
 * (its side) when Tab was pressed. */
export interface SlabCantileverTarget {
  support: string;
  toward: WorldPoint;
}

/** A delete waiting for the user's confirmation, with the engine's preview. */
export interface PendingDelete {
  elements: string[];
  dependents: string[];
  loads: string[];
  /** "B7 will become an unsupported cantilever": shown, not deleted. */
  warnings: string[];
}

interface EditorState {
  /** The storey picked in the top bar; null = the lowest storey. */
  currentStoreyId: string | null;
  tool: Tool;
  beamStart: BeamStart | null;
  /** Chain mode: the end of a beam starts the next one (spec 10 §2). */
  chain: boolean;
  pendingDelete: PendingDelete | null;
  /** The wall polyline clicked so far (Enter or double-click sends it). */
  wallPoints: WallPoint[];
  wallOptions: WallOptions;
  /** The cantilever slab box is open for this beam (null = closed). */
  slabCantilever: SlabCantileverTarget | null;
  setSlabCantilever: (target: SlabCantileverTarget | null) => void;
  setWallPoints: (points: WallPoint[]) => void;
  setWallOptions: (options: WallOptions) => void;
  /** The Tab length box for a free (cantilever) end is open (spec 10 step 2d). */
  lengthEntry: boolean;
  setLengthEntry: (open: boolean) => void;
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
  wallPoints: [],
  wallOptions: { storeyTo: null, isCore: false },
  slabCantilever: null,
  lengthEntry: false,
  setSlabCantilever: (slabCantilever) => set({ slabCantilever }),
  setWallPoints: (wallPoints) => set({ wallPoints }),
  setWallOptions: (wallOptions) => set({ wallOptions }),
  setLengthEntry: (lengthEntry) => set({ lengthEntry }),
  setPendingDelete: (pendingDelete) => set({ pendingDelete }),
  setCurrentStorey: (id) =>
    set({
      currentStoreyId: id,
      beamStart: null,
      wallPoints: [],
      slabCantilever: null,
      lengthEntry: false,
    }),
  setTool: (tool) =>
    set({ tool, beamStart: null, wallPoints: [], slabCantilever: null, lengthEntry: false }),
  setBeamStart: (beamStart) => set({ beamStart, lengthEntry: false }),
  setChain: (chain) => set({ chain }),
  reset: () =>
    set({
      currentStoreyId: null,
      tool: "select",
      beamStart: null,
      pendingDelete: null,
      wallPoints: [],
      wallOptions: { storeyTo: null, isCore: false },
      slabCantilever: null,
      lengthEntry: false,
    }),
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
