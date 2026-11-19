// Editor UI state that is not part of the model (not saved): the storey shown on the plan,
// the active tool (spec 10 step 2b), a beam waiting for its end point and a wall being drawn
// (step 3b), and the supports picked with the Foundation tool (step 4b).
import { create } from "zustand";
import type { LineRef } from "../canvas/snapping";
import type { WorldPoint } from "../canvas/transform";

export type Tool = "select" | "column" | "beam" | "slab" | "wall" | "foundation";

export type FoundationType = "pad" | "strip" | "combined";

/** Foundation tool choices (toolbar): the type and the soil (null = none chosen yet). */
export interface FoundationOptions {
  type: FoundationType;
  soilId: string | null;
}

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
  /** The Copy storey dialog is open (spec 10 step 5). */
  copyStoreyOpen: boolean;
  setCopyStoreyOpen: (open: boolean) => void;
  /** The wall polyline clicked so far (Enter or double-click sends it). */
  wallPoints: WallPoint[];
  wallOptions: WallOptions;
  /** Columns and walls picked with the Foundation tool, in click order (spec 10 step 4b). */
  foundationSupports: string[];
  foundationOptions: FoundationOptions;
  /** What the last tool action did ("9 columns selected …"), for the status bar. */
  toolNotice: string | null;
  setFoundationSupports: (ids: string[], notice?: string | null) => void;
  setFoundationOptions: (options: FoundationOptions) => void;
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
  copyStoreyOpen: false,
  setCopyStoreyOpen: (copyStoreyOpen) => set({ copyStoreyOpen }),
  wallPoints: [],
  wallOptions: { storeyTo: null, isCore: false },
  slabCantilever: null,
  lengthEntry: false,
  foundationSupports: [],
  foundationOptions: { type: "pad", soilId: null },
  toolNotice: null,
  setFoundationSupports: (foundationSupports, toolNotice = null) =>
    set({ foundationSupports, toolNotice }),
  setFoundationOptions: (foundationOptions) => set({ foundationOptions }),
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
      foundationSupports: [],
      toolNotice: null,
    }),
  setTool: (tool) =>
    set({
      tool,
      beamStart: null,
      wallPoints: [],
      slabCantilever: null,
      lengthEntry: false,
      foundationSupports: [],
      toolNotice: null,
    }),
  setBeamStart: (beamStart) => set({ beamStart, lengthEntry: false }),
  setChain: (chain) => set({ chain }),
  reset: () =>
    set({
      currentStoreyId: null,
      tool: "select",
      beamStart: null,
      pendingDelete: null,
      copyStoreyOpen: false,
      wallPoints: [],
      wallOptions: { storeyTo: null, isCore: false },
      slabCantilever: null,
      lengthEntry: false,
      foundationSupports: [],
      foundationOptions: { type: "pad", soilId: null },
      toolNotice: null,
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
