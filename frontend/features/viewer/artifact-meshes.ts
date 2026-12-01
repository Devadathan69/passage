import type { MeshData } from "./data";
import { z } from "zod";

const part = z.object({
  componentType: z.number(),
  type: z.string(),
  count: z.number().int().positive(),
  bufferView: z.number().int().nonnegative(),
  byteOffset: z.number().int().nonnegative().default(0),
});
const documentSchema = z.object({
  asset: z.object({ version: z.literal("2.0") }),
  accessors: z.array(part),
  buffers: z
    .array(
      z.object({
        byteLength: z.number().int().positive(),
        uri: z.never().optional(),
      }),
    )
    .length(1),
  bufferViews: z.array(
    z.object({
      buffer: z.literal(0),
      byteOffset: z.number().int().nonnegative().default(0),
      byteLength: z.number().int().nonnegative(),
      byteStride: z.never().optional(),
    }),
  ),
  nodes: z.array(
    z.object({
      name: z.string(),
      mesh: z.number().int().nonnegative(),
      extras: z.object({ entity_id: z.uuid() }),
      matrix: z.never().optional(),
      rotation: z.never().optional(),
      translation: z.never().optional(),
      scale: z.never().optional(),
    }),
  ),
  meshes: z.array(
    z.object({
      primitives: z
        .array(
          z.object({
            attributes: z.object({ POSITION: z.number().int().nonnegative() }),
            indices: z.number().int().nonnegative(),
          }),
        )
        .length(1),
    }),
  ),
});

/** Read the flat GLB emitted by the PASSAGE IFC importer. Reject references to external buffers. */
export function decodeMeshes(bytes: ArrayBuffer): MeshData[] {
  if (bytes.byteLength < 28 || bytes.byteLength > 32 * 1024 * 1024)
    throw new Error("Unsupported mesh artifact size.");
  const d = new DataView(bytes);
  if (
    d.getUint32(0, true) !== 0x46546c67 ||
    d.getUint32(4, true) !== 2 ||
    d.getUint32(8, true) !== bytes.byteLength ||
    d.getUint32(16, true) !== 0x4e4f534a
  )
    throw new Error("Invalid IFC-derived GLB.");
  const length = d.getUint32(12, true),
    head = 20 + length;
  if (head + 8 > bytes.byteLength || d.getUint32(head + 4, true) !== 0x004e4942)
    throw new Error("Missing embedded mesh geometry.");
  const doc = documentSchema.parse(
    JSON.parse(new TextDecoder().decode(new Uint8Array(bytes, 20, length))),
  );
  const bin = head + 8,
    binLength = d.getUint32(head, true);
  if (
    bin + binLength !== bytes.byteLength ||
    doc.buffers[0].byteLength > binLength
  )
    throw new Error("Invalid mesh buffer size.");
  function array(index: number, kind: "VEC3" | "SCALAR") {
    const a = doc.accessors[index],
      v = a && doc.bufferViews[a.bufferView];
    if (
      !v ||
      a.type !== kind ||
      a.componentType !== (kind === "VEC3" ? 5126 : 5125)
    )
      throw new Error("Unsupported mesh accessor.");
    const n = a.count * (kind === "VEC3" ? 3 : 1),
      offset = bin + v.byteOffset + a.byteOffset;
    if (
      n > 2250000 ||
      a.byteOffset + 4 * n > v.byteLength ||
      v.byteOffset + v.byteLength > binLength ||
      offset % 4
    )
      throw new Error("Invalid mesh accessor range.");
    return kind === "VEC3"
      ? new Float32Array(bytes, offset, n)
      : new Uint32Array(bytes, offset, n);
  }
  return doc.nodes.map((node) => {
    const p = doc.meshes[node.mesh]?.primitives[0];
    if (!p) throw new Error("Unlinked mesh node.");
    const verts = array(p.attributes.POSITION, "VEC3"),
      indices = array(p.indices, "SCALAR");
    const vertices_m: MeshData["vertices_m"] = [],
      triangles: MeshData["triangles"] = [];
    if (indices.length % 3) throw new Error("Invalid triangle count.");
    for (let i = 0; i < verts.length; i += 3) {
      if (!Number.isFinite(verts[i] + verts[i + 1] + verts[i + 2]))
        throw new Error("Invalid vertex.");
      vertices_m.push([verts[i], -verts[i + 2], verts[i + 1]]);
    }
    for (let i = 0; i < indices.length; i += 3) {
      if (
        Math.max(indices[i], indices[i + 1], indices[i + 2]) >=
        vertices_m.length
      )
        throw new Error("Invalid triangle.");
      triangles.push([indices[i], indices[i + 1], indices[i + 2]]);
    }
    return {
      node_id: node.name,
      entity_id: node.extras.entity_id,
      vertices_m,
      triangles,
    };
  });
}
