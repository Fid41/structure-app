// Camera poses of the 3D view (spec 13 step 1): Top / Front / Side / Iso presets and zoom
// to fit, at a distance where the box round the building fills the view. Display only.
import type { SceneBox } from "./sceneGeometry";
import type { CameraRequest } from "./view3dStore";

/** Camera position, up and target for a preset, at a distance that fits the box. */
export function cameraPose(
  box: SceneBox,
  kind: CameraRequest,
  fov_deg: number,
  aspect: number,
  direction?: [number, number, number],
): {
  position: [number, number, number];
  up: [number, number, number];
  target: [number, number, number];
} {
  const target: [number, number, number] = [
    (box.min[0] + box.max[0]) / 2,
    (box.min[1] + box.max[1]) / 2,
    (box.min[2] + box.max[2]) / 2,
  ];
  const radius =
    Math.hypot(box.max[0] - box.min[0], box.max[1] - box.min[1], box.max[2] - box.min[2]) / 2;
  const half = (Math.min(fov_deg, fov_deg * Math.max(aspect, 1e-6)) * Math.PI) / 360;
  const distance = Math.max(radius, 1) / Math.sin(half);
  const dir: Record<CameraRequest, [number, number, number]> = {
    top: [0, 0, 1],
    front: [0, -1, 0],
    side: [1, 0, 0],
    iso: [1 / Math.sqrt(3), -1 / Math.sqrt(3), 1 / Math.sqrt(3)],
    fit: [1 / Math.sqrt(3), -1 / Math.sqrt(3), 1 / Math.sqrt(3)],
  };
  const d = direction ?? dir[kind];
  return {
    position: [
      target[0] + d[0] * distance,
      target[1] + d[1] * distance,
      target[2] + d[2] * distance,
    ],
    up: kind === "top" ? [0, 1, 0] : [0, 0, 1],
    target,
  };
}
