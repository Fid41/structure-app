// The 3D view of the building (spec 13 step 1), view-only: the engine's model as merged
// prisms per element type, z up in world mm, lights, the structural grid lines and a light
// ground grid at the base level, orbit controls (left rotate, right pan, wheel zoom), a view
// cube, Top / Front / Side / Iso presets and zoom to fit (F). Loaded on demand (its own
// chunk). Colours are the theme's tokens by element type; status colours, hover and picking
// come in step 2. Display only: nothing here feeds the engineering.
import { GizmoHelper, GizmoViewcube, OrbitControls } from "@react-three/drei";
import { Canvas, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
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
import { useGridsStoreysStore, type ModelView } from "../grids-storeys/gridsStoreysStore";
import { buildMeshes } from "./meshBuilder";
import { buildPrisms, sceneBox, type PrismKind, type SceneBox } from "./sceneGeometry";
import { cameraPose } from "./camera";
import { useView3dStore, type CameraRequest } from "./view3dStore";

const FOV_deg = 40;
const GHOST_OPACITY = 0.35;
const PRESETS: { kind: CameraRequest; label: string }[] = [
  { kind: "top", label: "Top" },
  { kind: "front", label: "Front" },
  { kind: "side", label: "Side" },
  { kind: "iso", label: "Iso" },
];

function typeColours(colours: CanvasColours): (kind: PrismKind) => [number, number, number] {
  const style = getComputedStyle(document.documentElement);
  const token = (name: string, fallback: string) => style.getPropertyValue(name).trim() || fallback;
  const rgb = (value: string): [number, number, number] => {
    const c = new Color(value);
    return [c.r, c.g, c.b];
  };
  const solid = rgb(token("--token-text-muted", colours.grid));
  const light = rgb(token("--token-border", colours.grid));
  return (kind) => (kind === "slab" || kind === "foundation" ? light : solid);
}

export function View3D() {
  const view = useGridsStoreysStore((s) => s.view);
  const colours = useCanvasColours();
  const prisms = useMemo(() => (view === null ? [] : buildPrisms(view)), [view]);
  const box = useMemo(() => sceneBox(prisms), [prisms]);
  const meshes = useMemo(() => buildMeshes(prisms, typeColours(colours)), [prisms, colours]);
  const ask = useView3dStore((s) => s.ask);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() !== "f" || event.ctrlKey || event.altKey || event.metaKey) return;
      if (event.shiftKey || isTyping(event.target)) return;
      ask("fit");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [ask]);

  return (
    <section aria-label="3D view" className="relative min-h-0 min-w-0 flex-1 bg-bg">
      <Canvas
        camera={{
          fov: FOV_deg,
          up: [0, 0, 1],
          near: 50,
          far: 2_000_000,
          position: [20000, -30000, 20000],
        }}
        dpr={[1, 2]}
      >
        <color attach="background" args={[colours.background]} />
        <ambientLight intensity={0.7} />
        <directionalLight position={[1, -2, 3]} intensity={0.9} />
        {meshes.map((m) => (
          <mesh key={m.key} name={`mesh-${m.key}`} geometry={m.geometry}>
            <meshStandardMaterial
              vertexColors
              side={DoubleSide}
              transparent={m.ghost}
              opacity={m.ghost ? GHOST_OPACITY : 1}
              depthWrite={!m.ghost}
            />
          </mesh>
        ))}
        {view !== null && <GridLines view={view} colour={colours.grid} />}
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
      {prisms.length === 0 && (
        <p className="pointer-events-none absolute left-3 top-3 text-sm text-text-muted">
          No elements yet. Place them on the 2D plan.
        </p>
      )}
    </section>
  );
}

/** The structural grid lines (engine ends) at the base level. */
function GridLines({ view, colour }: { view: ModelView; colour: string }) {
  const geometry = useMemo(() => {
    const z = view.storeys[0]?.bottom_mm ?? 0;
    const points: number[] = [];
    for (const g of view.grids)
      if (g.visible)
        for (const l of g.lines)
          points.push(l.start.x_mm, l.start.y_mm, z, l.end.x_mm, l.end.y_mm, z);
    const geo = new BufferGeometry();
    geo.setAttribute("position", new BufferAttribute(new Float32Array(points), 3));
    return geo;
  }, [view]);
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
