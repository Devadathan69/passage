import { z } from "zod";

const id = z.uuid();
const date = z.iso.datetime({ offset: true });
const point = z.tuple([z.number(), z.number()]);
const p3 = z.tuple([z.number(), z.number(), z.number()]);
const version = z.number().int().nonnegative();
const scope = { project_id: id, world_version: version };
const interval = z.object({ start: date, end: date });
const pose = z.object({
  x_m: z.number(),
  y_m: z.number(),
  theta_rad: z.number(),
});
const confidence = z.object({
  score: z.number().min(0).max(1),
  basis: z.array(z.string()),
});
const evidence = z.object({
  ...scope,
  evidence_id: id,
  artifact_id: id,
  source_version: z.number(),
  source_kind: z.string(),
  locator: z.object({ type: z.string() }).catchall(z.unknown()),
});
const element = z.object({
  entity_id: id,
  ifc_global_id: z.string().nullish(),
  mesh_node_ids: z.array(z.string()).default([]),
  planning_role: z.string(),
  footprint: z.array(point).min(3),
  holes: z.array(z.array(point)).default([]),
  z_min: z.number(),
  z_max: z.number(),
  evidence_ids: z.array(id),
  state: z.string(),
  valid_from: date.nullish(),
  valid_to: date.nullish(),
});
export const manifestSchema = z.object({
  ...scope,
  geometry_version_id: id,
  model_artifact_id: id.nullish(),
  axis_convention: z.literal("XYZ_Z_UP"),
  render_transform: z.literal("x,z,-y"),
  units: z.literal("m"),
  elements: z.array(element),
  coverage_complete: z.boolean().default(false),
});
const relation = z.object({
  ...scope,
  relationship_id: id,
  source_id: id,
  target_id: id,
  type: z.string(),
  layer: z.string(),
  review_status: z.string(),
  proof_id: id.nullish(),
  evidence_ids: z.array(id).default([]),
});
const activity = z.object({
  activity_id: id,
  duration_s: z.number(),
  planned: interval.nullish(),
  evidence_ids: z.array(id),
});
const delivery = z.object({
  order_line_id: id,
  kind: z.string(),
  expected_at: date.nullish(),
  expected_interval: interval.nullish(),
  delivered_at: date.nullish(),
  recorded_at: date,
  evidence_ids: z.array(id),
});
export const snapshotSchema = z.object({
  schema_version: z.literal("1.0"),
  ...scope,
  effective_at: date,
  project: z.object({
    ...scope,
    name: z.string(),
    timezone: z.string(),
    synthetic: z.boolean(),
  }),
  entities: z.array(
    z.object({
      entity_id: id,
      canonical_tag: z.string(),
      display_name: z.string(),
      type: z.string(),
    }),
  ),
  geometry: manifestSchema.nullish(),
  equipment: z.array(
    z.object({
      entity_id: id,
      length_m: z.number(),
      width_m: z.number(),
      height_m: z.number(),
      lateral_clearance_m: z.number(),
      evidence_ids: z.array(id),
    }),
  ),
  evidence: z.array(evidence),
  artifacts: z.array(
    z.object({
      artifact_id: id,
      file_name: z.string(),
      sha256: z.string().regex(/^[a-f0-9]{64}$/),
      revision: z.number(),
      kind: z.string(),
    }),
  ),
  relationships: z.array(relation),
  activities: z.array(activity),
  deliveries: z.array(delivery),
  order_lines: z.array(
    z.object({
      order_line_id: id,
      equipment_id: id,
      order_reference: z.string(),
      line_reference: z.string(),
      supplier: z.string(),
      quantity: z.number(),
    }),
  ),
  planned_site_changes: z.array(
    z.object({
      change_id: id,
      activity_id: id,
      effective_at: date,
      kind: z.string(),
      geometry_entity_ids: z.array(id),
    }),
  ),
  movements: z
    .array(
      z.object({
        activity_id: id,
        equipment_id: id,
        start: pose,
        target: pose,
      }),
    )
    .default([]),
});
export const meshSchema = z
  .object({
    entity_id: id,
    node_id: z.string(),
    vertices_m: z.array(p3).min(3),
    triangles: z
      .array(
        z.tuple([
          z.number().int().nonnegative(),
          z.number().int().nonnegative(),
          z.number().int().nonnegative(),
        ]),
      )
      .min(1),
  })
  .refine(
    (m) => m.triangles.every((t) => t.every((i) => i < m.vertices_m.length)),
    "Mesh index outside vertex buffer",
  );
const motion = z.object({
  ...scope,
  status: z.string(),
  poses: z.array(pose),
  explored_domain: z.string().nullish(),
  blocking_geometry_ids: z.array(id),
  limitations: z.array(z.string()),
  confidence: confidence.nullish(),
});
const finding = z.object({
  ...scope,
  finding_id: id,
  affected_ids: z.array(id),
  category: z.string(),
  severity: z.string(),
  determination: z.string(),
  summary: z.string(),
  proposed_action: z.string(),
  evidence: z.array(evidence),
  actual: z.unknown(),
  required: z.unknown(),
  proof_ids: z.array(id),
  review_status: z.string(),
});
const proof = z.object({
  ...scope,
  proof_id: id,
  relationship_id: id,
  status: z.string(),
  review_status: z.string(),
  conditional_constraint: z.string(),
  alternative_route_coverage: z.string().nullish(),
  evidence: z.array(evidence),
  limitations: z.array(z.string()),
  confidence,
  before: z.object({ outcome: z.string() }).nullish(),
  after: z.object({ outcome: z.string() }).nullish(),
});
const impact = z.object({
  ...scope,
  status: z.string(),
  unresolved_constraints: z.array(z.string()),
  critical_path_ids: z.array(id).default([]),
  schedule: z
    .array(
      z.object({
        activity_id: id,
        projected_start: date.nullish(),
        projected_finish: date.nullish(),
        total_float_s: z.number().nullish(),
      }),
    )
    .default([]),
  affected_activities: z.array(
    z.object({ activity_id: id, finish_delta_s: z.number().nullable() }),
  ),
});
export const analysisSchema = z.object({
  ...scope,
  run_id: id,
  status: z.string(),
  summary: z.string(),
  finding_records: z.array(finding).default([]),
  discovery: z
    .object({
      ...scope,
      proposed_relationships: z.array(relation),
      proofs: z.array(proof),
      review_reasons: z.array(z.string()),
    })
    .nullish(),
  impact: impact.nullish(),
});
const frame = z.object({
  effective_at: date,
  active_ids: z.array(id),
  elements: z.array(element).optional(),
  motion,
});
const candidate = z.object({
  ...scope,
  scenario_id: id,
  status: z.string(),
  rank: z.number().nullish(),
  unresolved_requirements: z.array(z.string()),
  required_approvals: z.array(z.string()),
  impact: impact.nullish(),
});
const worldSchema = z.object({
  snapshot: snapshotSchema,
  frames: z.array(frame),
  analysis: analysisSchema.nullable(),
  windows: z
    .object({
      ...scope,
      windows: z.array(
        z.object({
          earliest_start: date,
          latest_start: date,
          latest_finish: date,
        }),
      ),
      limitations: z.array(z.string()),
    })
    .nullable(),
  graph: z.object({ ...scope, relationships: z.array(relation) }).nullable(),
  recovery: z.object({ ...scope, candidates: z.array(candidate) }).nullable(),
  scenarios: z.array(
    z.object({
      ...scope,
      scenario_id: id,
      changes: z.array(
        z.object({
          kind: z.string(),
          parameters: z.record(z.string(), z.unknown()),
        }),
      ),
    }),
  ),
});
export const replaySchema = z
  .object({
    schema_version: z.literal("1.0"),
    synthetic: z.literal(true),
    hypothetical_overrides: z.boolean(),
    worlds: z.array(worldSchema).min(1),
    meshes: z.array(meshSchema),
    source_text: z.record(id, z.string()),
  })
  .refine(
    (data) =>
      data.worlds.every(
        (w) =>
          w.snapshot.project.synthetic &&
          w.snapshot.project_id === data.worlds[0].snapshot.project_id &&
          sameWorld(w.snapshot, w.snapshot.project) &&
          (!w.snapshot.geometry ||
            sameWorld(w.snapshot, w.snapshot.geometry)) &&
          [
            w.analysis,
            w.windows,
            w.graph,
            w.recovery,
            ...w.scenarios,
            ...(w.recovery?.candidates ?? []),
            w.analysis?.impact,
            w.analysis?.discovery,
            ...(w.analysis?.finding_records ?? []),
            ...(w.analysis?.discovery?.proofs ?? []),
          ].every((x) => !x || sameWorld(w.snapshot, x)) &&
          w.snapshot.evidence.every(
            (e) =>
              e.project_id === w.snapshot.project_id &&
              e.world_version <= w.snapshot.world_version,
          ) &&
          w.frames.every((f) => sameWorld(w.snapshot, f.motion)),
      ),
    "Mixed projects or world versions",
  );
export type World = z.infer<typeof worldSchema>;

export async function readReplay(input: unknown) {
  const data = replaySchema.parse(input);
  const versions = new Set<number>();
  const artifacts = new Map<string, string>();
  for (const world of data.worlds) {
    if (versions.has(world.snapshot.world_version))
      throw new Error("Duplicate replay version.");
    versions.add(world.snapshot.world_version);
    for (const artifact of world.snapshot.artifacts) {
      const previous = artifacts.get(artifact.artifact_id);
      if (previous && previous !== artifact.sha256)
        throw new Error("One replay artifact ID has different source bytes.");
      artifacts.set(artifact.artifact_id, artifact.sha256);
    }
  }
  for (const [id, text] of Object.entries(data.source_text)) {
    const bytes = new TextEncoder().encode(text);
    const hash = Array.from(
      new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)),
      (b) => b.toString(16).padStart(2, "0"),
    ).join("");
    if (hash !== artifacts.get(id))
      throw new Error(
        "Replay source checksum differs from its registered artifact.",
      );
  }
  return data;
}
export type Snapshot = z.infer<typeof snapshotSchema>;
export type MeshData = z.infer<typeof meshSchema>;
export type Element = z.infer<typeof element>;
export type Frame = z.infer<typeof frame>;
export type Evidence = z.infer<typeof evidence>;
export function sameWorld(
  a: { project_id: string; world_version: number },
  b: { project_id: string; world_version: number },
) {
  return a.project_id === b.project_id && a.world_version === b.world_version;
}
export function when(value: string, zone: string) {
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: zone,
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(new Date(value));
}
