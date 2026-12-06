import { z } from "zod";
import { apiUrl, request } from "@/lib/api/client";

const fields = z.record(z.string(), z.unknown());
const job = z.object({
  job_id: z.uuid(), world_version: z.number(), status: z.string(),
  progress: z.number().nullable(), error: z.object({ message: z.string() }).nullable(),
});
const summary = z.object({ dataset_id: z.uuid(), name: z.string(), source_count: z.number(), job });
const source = z.object({
  source_id: z.uuid(), path: z.string(), format: z.string(), status: z.string(), size_bytes: z.number(),
  model_artifact_id: z.uuid().nullable(), node_count: z.number(), edge_count: z.number(),
});
const detail = source.extend({
  artifact_id: z.uuid(), media_type: z.string(), sha256: z.string(), summary: z.string(), metadata: fields,
  preview: z.object({ kind: z.string(), items: z.array(fields) }).nullable(),
  links: z.array(z.object({ source_id: z.uuid(), path: z.string(), kind: z.string(), locator: fields,
    node_id: z.string().optional(), status: z.string().optional() })),
  file_references: z.array(z.object({ path: z.string(), kind: z.string(), locator: fields })).optional(),
  references: z.array(z.object({ global_id: z.string(), locator: fields })).optional(),
});
const node = z.object({
  id: z.string(), label: z.string(), kind: z.string(), global_id: z.string().nullish(),
  step_id: z.number().nullish(), mesh_node_id: z.string().nullish(), locator: fields.optional(),
  attributes: fields.optional(),
}).passthrough();
const graph = z.object({
  nodes: z.array(node),
  edges: z.array(z.object({ source: z.string(), target: z.string(), kind: z.string(), step_id: z.number().nullish(),
    ifc_type: z.string().optional(), locator: fields.optional(), attributes: fields.optional() }).passthrough()),
  cross_links: z.array(z.object({ source_id: z.uuid(), path: z.string(), node_id: z.string().optional(), kind: z.string(),
    status: z.string(), value: z.string(), locator: fields.optional() })),
  total_nodes: z.number(), total_edges: z.number(), truncated: z.boolean(),
});
const alignment = z.object({
  source_id: z.uuid(), path: z.string(), model_artifact_id: z.uuid(),
  offset: z.tuple([z.number(), z.number(), z.number()]), matching_controls: z.number(), evidence: fields,
});
const catalog = summary.extend({ sources: z.array(source) });
const uploaded = z.object({ artifact_id: z.uuid() });

export type DatasetSource = z.infer<typeof source>;
export type DatasetDetail = z.infer<typeof detail>;
export type DatasetNode = z.infer<typeof node>;
export type DatasetGraph = z.infer<typeof graph>;
export type DatasetFile = { path: string; file: File; artifactId?: string };

const projectPath = (project: string) => `/api/v1/projects/${project}`;
const datasetPath = (project: string, dataset?: string) => `${projectPath(project)}/datasets${dataset ? `/${dataset}` : ""}`;
const sourcePath = (project: string, dataset: string, sourceId: string) => `${datasetPath(project, dataset)}/sources/${sourceId}`;

export const datasetApi = {
  list: (project: string, signal?: AbortSignal) => request(datasetPath(project), z.array(summary), signal),
  catalog: (project: string, dataset: string, signal?: AbortSignal) => request(datasetPath(project, dataset), catalog, signal),
  source: (project: string, dataset: string, sourceId: string, signal?: AbortSignal) =>
    request(sourcePath(project, dataset, sourceId), detail, signal),
  graph: (project: string, dataset: string, sourceId: string, query: string, nodeId?: string, signal?: AbortSignal) => {
    const params = new URLSearchParams(nodeId ? { node: nodeId } : { q: query });
    return request(`${sourcePath(project, dataset, sourceId)}/graph?${params}`, graph, signal);
  },
  alignments: (project: string, dataset: string, sourceId: string, signal?: AbortSignal) =>
    request(`${sourcePath(project, dataset, sourceId)}/alignments`, z.array(alignment), signal),
  artifact: (project: string, artifact: string) => apiUrl(`${projectPath(project)}/artifacts/${artifact}`),
  preview: (project: string, dataset: string, sourceId: string) => apiUrl(`${sourcePath(project, dataset, sourceId)}/preview`),
  upload: (project: string, file: File, signal?: AbortSignal) => request(
    `${projectPath(project)}/artifacts?${new URLSearchParams({ kind: "SOURCE", filename: file.name })}`,
    uploaded,
    signal,
    { method: "POST", body: file, headers: { "Content-Type": "application/octet-stream" } },
    null,
  ),
  start: (project: string, name: string, files: DatasetFile[], key: string, signal?: AbortSignal) => request(
    datasetPath(project), job, signal, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({
      name, idempotency_key: key, sources: files.map(({ path, artifactId }) => ({ path, artifact_id: artifactId })),
    }) }, 60_000,
  ),
};

export function displaySize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KiB`;
  if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(1)} MiB`;
  return `${(bytes / 1024 ** 3).toFixed(1)} GiB`;
}

export function relationshipLabel(kind: string) {
  return kind.replaceAll("_", " ").toLowerCase().replace(/^./, (initial) => initial.toUpperCase());
}
