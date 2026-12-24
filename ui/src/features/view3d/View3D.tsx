// The 3D view of the building (spec 13 step 1), view-only: the engine's model as merged
// prisms per element type, z up in world mm, lights, the structural grid lines and a light
// ground grid at the base level, orbit controls (left rotate, right pan, wheel zoom), a view
// cube, Top / Front / Side / Iso presets and zoom to fit (F). Loaded on demand (its own
// chunk). Step 2: colour by status or type (legend), hover tint and label, click to select
// (the shared selection; the storey from the hit height), storey and type filters. Hover and
// selection repaint only the elements that changed. Step 3: edge lines (one merged line
// geometry per type; the plan's current storey drawn stronger through a vertex alpha), the
// grid lines at the current storey's floor, and Type colours until anything is designed
// unless the user chose. Display only: nothing here feeds the engineering.
import { GizmoHelper, GizmoViewcube, OrbitControls } from "@react-three/drei";
import { Canvas, useThree } from "@react-three/fiber";
import type { ThreeEvent } from "@react-three/fiber";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  BufferAttribute,
  BufferGeometry,
  Color,
  DoubleSide,
  MOUSE,
  PerspectiveCamera,
  Vector3,
} from "three";
import { Button } from "../../components/Button";
import { isTyping } from "../canvas/usePanZoom";
import { useCanvasColours, type CanvasColours } from "../canvas/useCanvasColours";
import { ELEMENT_STATUSES, type ElementStatus } from "../../components/status";
import { useGridsStoreysStore, type ModelView } from "../grids-storeys/gridsStoreysStore";
import { selectedOfKind, useSelectionStore } from "../selection/selectionStore";
import { fitsPane, useLayoutStore } from "../shell/layoutStore";
import {
  baseColour,
  effectiveColourMode,
  lookOf,
  owners,
  paint,
  type ColourMode,
  type Palette,
} from "./colours";
import { buildEdges, markCurrentStorey, type MergedEdges } from "./edgeBuilder";
import { useEditorStore } from "../editor/editorStore";
import { buildMeshes, type MergedMesh, type Rgb } from "./meshBuilder";
import { Filters3D, KINDS, Legend3D } from "./Overlays3D";
import { applyPick, elementAt, hoverText, isClick } from "./pick";
import {
  buildPrisms,
  gridLinePoints,
  sceneBox,
  type Prism,
  type PrismKind,
  type SceneBox,
} from "./sceneGeometry";
import { cameraPose } from "./camera";
import { useView3dStore, type CameraRequest } from "./view3dStore";

const FOV_deg = 40;
const GHOST_OPACITY = 0.35;
/** Edges of not-designed elements are dashed in the status colouring (spec 28): their grey is
 * the footings' type grey. World mm, display only. */
const UNDESIGNED_DASH_mm = 150;
const UNDESIGNED_GAP_mm = 100;
const PRESETS: { kind: CameraRequest; label: string }[] = [
  { kind: "top", label: "Top" },
  { kind: "front", label: "Front" },
  { kind: "side", label: "Side" },
  { kind: "iso", label: "Iso" },
];

const STATUS_TOKEN: Record<ElementStatus, string> = {
  pass: "--token-status-ok",
  fail: "--token-status-fail",
  out_of_date: "--token-status-warn",
  not_designed: "--token-text-secondary",
  override_fail: "--token-status-fail", // plain fail red; the legend and label say "override"
};

/** Colour by type (spec 28): the Figma member colours; footings in the rebar grey. */
const MEMBER_TOKEN: Record<PrismKind, string> = {
  column: "--token-member-column",
  beam: "--token-member-beam",
  slab: "--token-member-slab",
  wall: "--token-member-wall",
  foundation: "--token-accent-rebar",
};

/** The scene's colours from the theme tokens (re-read when the theme changes). */
function readPalette(colours: CanvasColours): Palette {
  const style = getComputedStyle(document.documentElement);
  const rgb = (name: string): Rgb => {
    const c = new Color(style.getPropertyValue(name).trim() || colours.grid);
    return [c.r, c.g, c.b];
  };
  const status = Object.fromEntries(
    ELEMENT_STATUSES.map((st) => [st, rgb(STATUS_TOKEN[st])]),
  ) as Record<ElementStatus, Rgb>;
  const type = Object.fromEntries(KINDS.map((k) => [k, rgb(MEMBER_TOKEN[k])])) as Record<
    PrismKind,
    Rgb
  >;
  return { status, type, accent: rgb("--token-brand-primary") };
}

const NEUTRAL: Rgb = [0.5, 0.5, 0.5];

/** Paints the meshes: everything when the scene, mode or palette change; otherwise only the
 * elements whose hover or selection changed. */
function usePainting(
  meshes: MergedMesh[],
  prismById: Map<string, Prism>,
  mode: ColourMode,
  palette: Palette,
  hovered: string | null,
  selected: readonly string[],
) {
  const last = useRef<{ key: unknown[]; hovered: string | null; selected: Set<string> } | null>(
    null,
  );
  useLayoutEffect(() => {
    const owner = owners(meshes);
    const chosen = new Set(selected);
    const look = (id: string) => {
      const prism = prismById.get(id);
      const base = prism ? baseColour(prism, mode, palette) : NEUTRAL;
      return lookOf(base, { hovered: id === hovered, selected: chosen.has(id) }, palette);
    };
    const key = [meshes, mode, palette];
    const before = last.current;
    const same = before !== null && before.key.every((k, i) => k === key[i]);
    const ids = same
      ? new Set([...before.selected, ...chosen, before.hovered, hovered])
      : new Set(owner.keys());
    for (const id of ids) {
      if (id === null) continue;
      const mesh = owner.get(id);
      if (mesh) paint(mesh, id, look(id));
    }
    last.current = { key, hovered, selected: chosen };
  }, [meshes, prismById, mode, palette, hovered, selected]);
}

/** Draws the current storey's edges stronger; only the old and new storey are rewritten. */
function useCurrentStoreyEdges(edges: MergedEdges[], current: string | null) {
  const last = useRef<{ edges: MergedEdges[]; current: string | null } | null>(null);
  useLayoutEffect(() => {
    const before = last.current;
    markCurrentStorey(edges, before?.edges === edges ? before.current : null, current);
    last.current = { edges, current };
  }, [edges, current]);
}

/** `model` replaces the open project's view (the dev performance page only). */
export function View3D({ model }: { model?: ModelView }) {
  const storeView = useGridsStoreysStore((s) => s.view);
  const view = model ?? storeView;
  const colours = useCanvasColours();
  const filter = useView3dStore((s) => s.storeys);
  const hiddenKinds = useView3dStore((s) => s.hiddenKinds);
  const choice = useLayoutStore((s) => s.colour3dChoice);
  const mode = effectiveColourMode(choice, view);
  const currentStorey = useEditorStore((s) => s.currentStoreyId);
  const selectedIds = useSelectionStore((s) => s.selectedIds);
  const selected = useMemo(() => selectedOfKind(selectedIds, "element"), [selectedIds]);
  const palette = useMemo(() => readPalette(colours), [colours]);
  const prisms = useMemo(() => (view === null ? [] : buildPrisms(view, filter)), [view, filter]);
  const prismById = useMemo(() => {
    const map = new Map<string, Prism>();
    for (const p of prisms) if (!map.has(p.id)) map.set(p.id, p);
    return map;
  }, [prisms]);
  const box = useMemo(() => sceneBox(prisms), [prisms]);
  const meshes = useMemo(() => buildMeshes(prisms, () => NEUTRAL), [prisms]);
  const edges = useMemo(() => buildEdges(prisms), [prisms]);
  useCurrentStoreyEdges(edges, currentStorey);
  const [hover, setHover] = useState<{ id: string; x: number; y: number } | null>(null);
  usePainting(meshes, prismById, mode, palette, hover?.id ?? null, selected);
  const ask = useView3dStore((s) => s.ask);
  const down = useRef<{ x: number; y: number } | null>(null);
  const hoveredPrism = hover === null ? undefined : prismById.get(hover.id);

  const onMove = (mesh: MergedMesh) => (e: ThreeEvent<PointerEvent>) => {
    e.stopPropagation();
    const id = elementAt(mesh, e.faceIndex);
    setHover(id === null ? null : { id, x: e.nativeEvent.offsetX, y: e.nativeEvent.offsetY });
  };
  const onClick = (mesh: MergedMesh) => (e: ThreeEvent<MouseEvent>) => {
    e.stopPropagation();
    const at = { x: e.nativeEvent.clientX, y: e.nativeEvent.clientY };
    const prism = prismById.get(elementAt(mesh, e.faceIndex) ?? "");
    if (view === null || prism === undefined || !isClick(down.current, at)) return;
    applyPick(view, { prism, z_mm: e.point.z }, e.nativeEvent.shiftKey);
  };

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() !== "f" || event.ctrlKey || event.altKey || event.metaKey) return;
      if (event.shiftKey || isTyping(event.target) || !fitsPane("3d")) return;
      ask("fit");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [ask]);

  return (
    <section
      aria-label="3D view"
      className="relative min-h-0 min-w-0 flex-1 bg-bg"
      onPointerDownCapture={(e) => (down.current = { x: e.clientX, y: e.clientY })}
    >
      <Canvas
        onPointerMissed={(e: MouseEvent) => {
          if (view !== null && isClick(down.current, { x: e.clientX, y: e.clientY }))
            applyPick(view, null, e.shiftKey);
        }}
        camera={{
          fov: FOV_deg,
          up: [0, 0, 1],
          near: 50,
          far: 2_000_000,
          position: [20000, -30000, 20000],
        }}
        dpr={[1, 2]}
        flat // no tone mapping: lit faces show their token colour
      >
        <color attach="background" args={[colours.background]} />
        {/* Sky/ground fill plus a key and a fill light: tops at about the token colour,
            sides at 60-70 %, so faces facing different ways shade apart. */}
        <hemisphereLight args={["white", "white", 2.4]} />
        <directionalLight position={[1, -2, 3]} intensity={1.25} />
        <directionalLight position={[-2, 1, 1]} intensity={0.6} />
        {meshes
          .filter((m) => !hiddenKinds.includes(m.kind))
          .map((m) => (
            <mesh
              key={m.key}
              name={`mesh-${m.key}`}
              geometry={m.geometry}
              onPointerMove={onMove(m)}
              onPointerOut={() => setHover(null)}
              onClick={onClick(m)}
            >
              <meshStandardMaterial
                vertexColors
                side={DoubleSide}
                transparent={m.ghost}
                opacity={m.ghost ? GHOST_OPACITY : 1}
                depthWrite={!m.ghost}
              />
            </mesh>
          ))}
        {edges
          .filter((e) => !hiddenKinds.includes(e.kind))
          .map((e) => (
            <lineSegments
              key={e.key}
              name={`edges-${e.key}`}
              geometry={e.geometry}
              raycast={noRaycast}
              ref={(o) => {
                if (e.undesigned) o?.computeLineDistances();
              }}
            >
              {e.undesigned && mode === "status" ? (
                <lineDashedMaterial
                  key="dashed"
                  color={colours.grid}
                  vertexColors
                  transparent
                  depthWrite={false}
                  dashSize={UNDESIGNED_DASH_mm}
                  gapSize={UNDESIGNED_GAP_mm}
                />
              ) : (
                <lineBasicMaterial
                  key="solid"
                  color={colours.grid}
                  vertexColors
                  transparent
                  depthWrite={false}
                />
              )}
            </lineSegments>
          ))}
        {view !== null && <GridLines view={view} storeyId={currentStorey} colour={colours.grid} />}
        {box !== null && <GroundGrid box={box} colour={colours.grid} />}
        <OrbitControls
          makeDefault
          mouseButtons={{ LEFT: MOUSE.ROTATE, MIDDLE: MOUSE.DOLLY, RIGHT: MOUSE.PAN }}
        />
        <CameraRequests box={box} />
        <GizmoHelper alignment="top-right" margin={[72, 72]}>
          <GizmoViewcube />
        </GizmoHelper>
      </Canvas>
      <div className="absolute bottom-3 left-3 flex gap-1" role="toolbar" aria-label="3D views">
        {PRESETS.map((p) => (
          <Button key={p.kind} variant="secondary" onClick={() => ask(p.kind)}>
            {p.label}
          </Button>
        ))}
        <Button variant="secondary" onClick={() => ask("fit")}>
          Zoom to fit (F)
        </Button>
      </div>
      {view !== null && <Filters3D view={view} />}
      <Legend3D />
      {hover !== null && hoveredPrism !== undefined && (
        <p
          role="status"
          className="pointer-events-none absolute rounded border border-border bg-surface px-1.5 py-0.5 text-xs"
          style={{ left: hover.x + 12, top: hover.y + 12 }}
        >
          {hoverText(hoveredPrism)}
        </p>
      )}
      {prisms.length === 0 && (
        <p className="pointer-events-none absolute left-3 top-3 text-sm text-text-muted">
          No elements yet. Place them on the 2D plan.
        </p>
      )}
    </section>
  );
}

/** Edges are never picked: clicks go to the faces. */
const noRaycast = () => undefined;

/** The structural grid lines (engine ends) at the current storey's floor. */
function GridLines({
  view,
  storeyId,
  colour,
}: {
  view: ModelView;
  storeyId: string | null;
  colour: string;
}) {
  const geometry = useMemo(() => {
    const geo = new BufferGeometry();
    const points = new Float32Array(gridLinePoints(view, storeyId));
    geo.setAttribute("position", new BufferAttribute(points, 3));
    return geo;
  }, [view, storeyId]);
  return (
    <lineSegments name="grid-lines" geometry={geometry}>
      <lineBasicMaterial color={colour} transparent opacity={0.6} />
    </lineSegments>
  );
}

const GROUND_CELL_mm = 1000;
const GROUND_MARGIN_mm = 5000;

/** A light 1 m ground grid under the building at its lowest level (display only). */
function GroundGrid({ box, colour }: { box: SceneBox; colour: string }) {
  const width = Math.max(box.max[0] - box.min[0], box.max[1] - box.min[1]) + 2 * GROUND_MARGIN_mm;
  const cells = Math.ceil(width / GROUND_CELL_mm);
  const size = cells * GROUND_CELL_mm;
  const centre: [number, number, number] = [
    (box.min[0] + box.max[0]) / 2,
    (box.min[1] + box.max[1]) / 2,
    box.min[2],
  ];
  return (
    <gridHelper
      name="ground-grid"
      args={[size, cells, colour, colour]}
      position={centre}
      rotation={[Math.PI / 2, 0, 0]}
      material-transparent
      material-opacity={0.25}
    />
  );
}

/** Applies camera requests (presets, fit) about the scene box. */
function CameraRequests({ box }: { box: SceneBox | null }) {
  const { camera, controls } = useThree();
  const request = useView3dStore((s) => s.request);
  useEffect(() => {
    if (request === null || box === null || !(camera instanceof PerspectiveCamera)) return;
    const orbit = controls as { target?: Vector3; update?: () => void } | null;
    // Zoom to fit keeps the direction the building is seen from.
    const from = orbit?.target ? camera.position.clone().sub(orbit.target) : null;
    const direction: [number, number, number] | undefined =
      request.kind === "fit" && from && from.length() > 0
        ? [from.x / from.length(), from.y / from.length(), from.z / from.length()]
        : undefined;
    const pose = cameraPose(box, request.kind, camera.fov, camera.aspect, direction);
    camera.position.set(...pose.position);
    camera.up.set(...pose.up);
    camera.lookAt(...pose.target);
    camera.updateProjectionMatrix();
    orbit?.target?.set(...pose.target);
    orbit?.update?.();
  }, [request, box, camera, controls]);
  // The first view of a model: isometric, fitted.
  const shown = useRef(false);
  useEffect(() => {
    if (box === null || shown.current) return;
    shown.current = true;
    useView3dStore.getState().ask("iso");
  }, [box]);
  return null;
}
