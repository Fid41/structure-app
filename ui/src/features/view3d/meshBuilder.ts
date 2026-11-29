// Merged meshes for the 3D scene (spec 13 step 1, founder): all prisms of one kind (and the
// ghosted foundations apart) extruded into one geometry, so the scene is a few draw calls.
// Faces are not shared (flat shading). Each vertex carries a colour, and each element keeps
// its vertex ranges, so step 2 recolours elements (status, hover, selection) by writing
// those ranges without rebuilding; each triangle maps back to its element for picking.
import { BufferAttribute, BufferGeometry, ShapeUtils, Vector2 } from "three";
import type { Prism, PrismKind } from "./sceneGeometry";

export interface MergedMesh {
  key: string; // kind, or "foundation-ghost"
  kind: PrismKind;
  ghost: boolean;
  geometry: BufferGeometry;
  /** First vertex and vertex count of each element's faces (one or more prisms). */
  ranges: Map<string, [number, number][]>;
  /** The element of each triangle (picking, step 2). */
  triangleElement: string[];
}

type Rgb = readonly [number, number, number];

export function buildMeshes(
  prisms: readonly Prism[],
  colourOf: (kind: PrismKind) => Rgb,
): MergedMesh[] {
  const groups = new Map<string, Prism[]>();
  for (const p of prisms) {
    const key = p.ghost ? `${p.kind}-ghost` : p.kind;
    const list = groups.get(key);
    if (list) list.push(p);
    else groups.set(key, [p]);
  }
  return [...groups].map(([key, list]) => merge(key, list, colourOf));
}

function merge(
  key: string,
  prisms: readonly Prism[],
  colourOf: (kind: PrismKind) => Rgb,
): MergedMesh {
  const positions: number[] = [];
  const ranges = new Map<string, [number, number][]>();
  const triangleElement: string[] = [];
  for (const p of prisms) {
    const start = positions.length / 3;
    const ring = p.outline.map((q) => new Vector2(q.x_mm, q.y_mm));
    if (ShapeUtils.isClockWise(ring)) ring.reverse(); // anticlockwise: top faces point up
    const vertex = (i: number, z: number) => {
      const q = ring[i];
      if (q) positions.push(q.x, q.y, z);
    };
    for (const [a = 0, b = 0, c = 0] of ShapeUtils.triangulateShape(ring, [])) {
      vertex(a, p.top_mm);
      vertex(b, p.top_mm);
      vertex(c, p.top_mm);
      vertex(a, p.bottom_mm);
      vertex(c, p.bottom_mm);
      vertex(b, p.bottom_mm);
    }
    for (let i = 0; i < ring.length; i++) {
      const j = (i + 1) % ring.length;
      vertex(i, p.bottom_mm);
      vertex(j, p.bottom_mm);
      vertex(j, p.top_mm);
      vertex(i, p.bottom_mm);
      vertex(j, p.top_mm);
      vertex(i, p.top_mm);
    }
    const count = positions.length / 3 - start;
    for (let t = 0; t < count / 3; t++) triangleElement.push(p.id);
    const list = ranges.get(p.id);
    if (list) list.push([start, count]);
    else ranges.set(p.id, [[start, count]]);
  }
  const vertexCount = positions.length / 3;
  const colours = new Float32Array(vertexCount * 3);
  const first = prisms[0];
  const [r, g, b] = colourOf(first ? first.kind : "column");
  for (let v = 0; v < vertexCount; v++) colours.set([r, g, b], v * 3);
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new BufferAttribute(new Float32Array(positions), 3));
  geometry.setAttribute("color", new BufferAttribute(colours, 3));
  geometry.computeVertexNormals();
  geometry.computeBoundingSphere();
  return {
    key,
    kind: first ? first.kind : "column",
    ghost: key.endsWith("-ghost"),
    geometry,
    ranges,
    triangleElement,
  };
}
