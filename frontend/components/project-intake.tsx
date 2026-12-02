"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { actionError } from "@/features/scenarios/live-actions";
import { artifactBytes, request } from "@/lib/api/client";
import { errorSchema, projectSchema } from "@/lib/api/schemas";
import { useProjectSelection } from "@/lib/project-selection";

const artifact = z.object({
  artifact_id: z.uuid(),
  file_name: z.string(),
  kind: z.string(),
  revision: z.number(),
  mime_type: z.string(),
  sha256: z.string(),
});
const candidate = z.object({
  global_id: z.string(), step_id: z.number(), name: z.string().nullish(),
  ifc_class: z.string(), tag: z.string().nullish(), planning_role: z.string().nullish(),
});
const preflight = z.object({
  artifact_sha256: z.string(), schema_name: z.string(),
  selected_storey_global_id: z.string().nullish(), storeys: z.array(candidate),
  entities: z.array(candidate), relations: z.array(z.unknown()), properties: z.array(z.unknown()),
  limitations: z.array(z.string()), coverage_limitations: z.array(z.string()),
  review_reasons: z.array(z.string()),
});
const job = z.object({
  job_id: z.uuid(), operation: z.string(), status: z.string(), world_version: z.number(),
  result_id: z.uuid().nullish(), error: errorSchema.nullish(),
});
const review = z.object({
  message: z.string(), candidate_entity_ids: z.array(z.uuid()), artifact_id: z.uuid(),
  review_status: z.string(), replacement_job_id: z.uuid().nullish(),
});
const formats = {
  IFC: ["IFC model", "IFC", ".ifc"],
  SCHEDULE: ["Schedule", "SCHEDULE", ".csv,.xlsx"],
  PROCUREMENT: ["Purchase order", "DOCUMENT", ".csv,.xlsx"],
  DATASHEET: ["Equipment datasheet", "DOCUMENT", ".pdf,.txt,.md"],
  CONNECTIVITY: ["Connectivity table", "DOCUMENT", ".csv,.xlsx"],
  ETA_UPDATE: ["Delivery update", "EMAIL", ".eml,.pdf,.txt,.md"],
  EVIDENCE: ["Supporting evidence", "DOCUMENT", ".pdf,.txt,.md,.csv,.xlsx,.json"],
} as const;

type Role = keyof typeof formats;
type Job = z.infer<typeof job>;

const inputClass = "min-h-10 w-full rounded-lg border border-border bg-background px-3";
const pending = ["QUEUED", "RUNNING", "FAILED_RETRYABLE"];

export function CreateProject({ onCreate }: { onCreate?: () => void }) {
  const queryClient = useQueryClient();
  const selectProject = useProjectSelection((state) => state.selectProject);
  const create = useMutation({
    mutationFn: (fields: FormData) => request("/api/v1/projects", projectSchema, undefined, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: String(fields.get("name") ?? "").trim(),
        timezone: String(fields.get("timezone") ?? "").trim(),
        synthetic: fields.has("synthetic"),
      }),
    }),
    onSuccess: (data) => {
      selectProject(data.project_id);
      onCreate?.();
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
    },
  });

  return (
    <Card>
      <h2 className="font-semibold">Create project</h2>
      <form className="mt-3 grid gap-3 text-sm" onSubmit={(event) => {
        event.preventDefault();
        create.mutate(new FormData(event.currentTarget));
      }}>
        <label>Project name<input className={inputClass} name="name" required maxLength={120} /></label>
        <label>Project timezone<input className={inputClass} name="timezone" required defaultValue="Asia/Kolkata" /></label>
        <label><input type="checkbox" name="synthetic" /> Synthetic project</label>
        {create.isError && <p role="alert" className="text-destructive">{actionError(create.error)}</p>}
        <Button type="submit" disabled={create.isPending}>Create project</Button>
      </form>
    </Card>
  );
}

function ImportJob({ item, path, project, version, sources }: {
  item: Job;
  path: string;
  project: string;
  version: number;
  sources: z.infer<typeof artifact>[];
}) {
  const queryClient = useQueryClient();
  const download = useMutation({
    mutationFn: async (id: string) => {
      const source = sources.find((candidate) => candidate.artifact_id === id);
      const bytes = await artifactBytes(project, id);
      const url = URL.createObjectURL(new Blob([bytes], { type: source?.mime_type }));
      const link = document.createElement("a");
      link.href = url;
      link.download = source?.file_name ?? id;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    },
  });
  const hasMatch = item.result_id && ["WAITING_FOR_REVIEW", "FAILED_FINAL"].includes(item.status);
  const matchKey = ["import-review", project, item.result_id];
  const match = useQuery({
    queryKey: matchKey,
    queryFn: ({ signal }) => request(`${path}/matches/${item.result_id}`, review, signal),
    enabled: Boolean(hasMatch && item.operation === "IMPORT"),
    retry: false,
  });
  function refresh() {
    void queryClient.invalidateQueries({ queryKey: matchKey });
    void queryClient.invalidateQueries({ queryKey: ["project", project] });
    void queryClient.invalidateQueries({ queryKey: ["onboarding-jobs", project] });
  }
  const reject = useMutation({
    mutationFn: (reason: string) => request(`${path}/reviews`, z.object({ event_id: z.uuid() }), undefined, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        target_id: item.result_id, target_type: "MATCH",
        expected_version: version, decision: "REJECTED", reason,
      }),
    }),
    onSuccess: refresh,
  });
  const correct = useMutation({
    mutationFn: (artifact_id: string) => request(`${path}/matches/${item.result_id}/corrections`, job, undefined, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ expected_version: version, artifact_id }),
    }),
    onSuccess: refresh,
  });
  const original = sources.find((source) => source.artifact_id === match.data?.artifact_id);
  const replacements = original ? sources.filter(
    (source) => source.kind === original.kind && source.sha256 !== original.sha256,
  ) : [];
  return (
    <li className="rounded border border-border p-3">
      <p><strong>{item.operation.replaceAll("_", " ")}</strong> · {item.status.replaceAll("_", " ").toLowerCase()} · base version {item.world_version}</p>
      {item.error && <p>{item.error.message}</p>}
      {match.data && (
        <div className="mt-1">
          <p>{match.data.message}</p>
          {match.data.candidate_entity_ids.length > 0 && (
            <p className="break-all">Candidate IDs {match.data.candidate_entity_ids.join(", ")}</p>
          )}
          <Button disabled={download.isPending} onClick={() => download.mutate(match.data.artifact_id)}>
            Download original source
          </Button>
          {download.isError && <p role="alert">{actionError(download.error)}</p>}
          {match.data.review_status === "REVIEW_REQUIRED" && (
            <form className="mt-2 flex flex-wrap items-end gap-2" onSubmit={(event) => {
              event.preventDefault();
              reject.mutate(String(new FormData(event.currentTarget).get("reason") ?? "").trim());
            }}>
              <label>Review reason<input className={inputClass} name="reason" required maxLength={2000} /></label>
              <Button type="submit" disabled={reject.isPending}>Reject unresolved match</Button>
            </form>
          )}
          {match.data.review_status === "REJECTED" && !match.data.replacement_job_id && (
            <form className="mt-2 flex flex-wrap items-end gap-2" onSubmit={(event) => {
              event.preventDefault();
              correct.mutate(String(new FormData(event.currentTarget).get("replacement") ?? ""));
            }}>
              <label>Upload and select corrected source
                <select className={inputClass} name="replacement" required defaultValue="">
                  <option value="">Select a replacement</option>
                  {replacements.map((source) => <option key={source.artifact_id} value={source.artifact_id}>{source.file_name}</option>)}
                </select>
              </label>
              <Button type="submit" disabled={correct.isPending || !replacements.length}>Queue correction</Button>
            </form>
          )}
          {(reject.isError || correct.isError) && <p role="alert">{actionError(reject.error ?? correct.error)}</p>}
        </div>
      )}
      {item.status === "SUCCEEDED" && item.result_id && (
        <Link className="underline" href={`/twin?project=${project}&version=${item.world_version + 1}&run=${item.result_id}`}>
          Open twin, timeline and evidence
        </Link>
      )}
    </li>
  );
}

export const onboardingJobSchema = job;

export function ProjectIntake({ project, version }: { project: string; version: number }) {
  const queryClient = useQueryClient();
  const path = `/api/v1/projects/${project}`;
  const [role, setRole] = useState<Role>("IFC");
  const [selected, setSelected] = useState<Record<string, Role>>({});
  const [storey, setStorey] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [sheet, setSheet] = useState("");
  const ifc = Object.keys(selected).find((id) => selected[id] === "IFC");
  const sources = useQuery({
    queryKey: ["artifacts", project],
    queryFn: ({ signal }) => request(`${path}/artifacts?limit=100`, z.array(artifact), signal),
  });
  const jobs = useQuery({
    queryKey: ["onboarding-jobs", project],
    queryFn: async ({ signal }) => {
      const items = await request(`${path}/jobs`, z.array(job), signal);
      if (items.some((item) => item.world_version >= version && item.status === "SUCCEEDED")) {
        void queryClient.invalidateQueries({ queryKey: ["project", project] });
      }
      return items.filter((item) => ["IMPORT", "PLANNING_CONTEXT"].includes(item.operation));
    },
    refetchInterval: (query) => query.state.data?.some((item) => pending.includes(item.status)) ? 1500 : false,
  });
  const inspect = useQuery({
    queryKey: ["ifc-preflight", project, ifc, storey],
    queryFn: ({ signal }) => request(
      `${path}/artifacts/${ifc}/ifc-preflight?${new URLSearchParams(storey ? { storey_global_id: storey } : {})}`,
      preflight, signal, {}, 55_000,
    ),
    enabled: Boolean(ifc),
    retry: false,
  });

  function assign(id: string, next: Role | "") {
    if (next === "IFC" || selected[id] === "IFC") {
      setStorey("");
      setConfirm(false);
    }
    setSelected((previous) => {
      const draft = { ...previous };
      if (next === "IFC") Object.keys(draft).filter((key) => draft[key] === "IFC").forEach((key) => delete draft[key]);
      if (next) draft[id] = next;
      else delete draft[id];
      return draft;
    });
  }

  const upload = useMutation({
    mutationFn: ({ file, intent }: { file: File; intent: Role }) => {
      const form = new FormData();
      const kind = intent === "ETA_UPDATE" && !file.name.toLowerCase().endsWith(".eml")
        ? "DOCUMENT"
        : formats[intent][1];
      form.set("file", file);
      form.set("kind", kind);
      return request(`${path}/artifacts`, artifact, undefined, { method: "POST", body: form }, 90_000);
    },
    onSuccess: (data, { intent }) => {
      assign(data.artifact_id, intent);
      void queryClient.invalidateQueries({ queryKey: ["artifacts", project] });
    },
  });

  const start = useMutation({
    mutationFn: () => request(`${path}/imports`, job, undefined, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        expected_world_version: version,
        artifact_ids: Object.keys(selected),
        document_roles: Object.fromEntries(Object.entries(selected).filter(([, intent]) => intent !== "IFC")),
        options: {
          ...(ifc ? {
            storey_global_id: inspect.data?.selected_storey_global_id,
            declared_complete_storey: confirm,
          } : {}),
          ...(sheet.trim() ? { sheet: sheet.trim() } : {}),
        },
      }),
    }),
    onSuccess: () => {
      setSelected({});
      setStorey("");
      setConfirm(false);
      void queryClient.invalidateQueries({ queryKey: ["onboarding-jobs", project] });
    },
  });

  function uploadFile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const file = new FormData(form).get("source");
    if (file instanceof File && file.size) upload.mutate(
      { file, intent: role }, { onSuccess: () => form.reset() },
    );
  }

  return (
    <Card aria-labelledby="intake-title">
      <h2 id="intake-title" className="font-semibold">Project sources</h2>
      <form className="my-3 grid gap-3 text-sm sm:grid-cols-[1fr_1fr_auto]" onSubmit={uploadFile}>
        <label>Source type
          <select className={inputClass} value={role} onChange={(event) => setRole(event.target.value as Role)}>
            {Object.entries(formats).map(([key, [label]]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
        <label>File
          <input type="file" className={inputClass} name="source" accept={formats[role][2]} required />
        </label>
        <Button type="submit" className="self-end" disabled={upload.isPending}>Upload</Button>
        {upload.isError && <p role="alert" className="text-destructive sm:col-span-3">{actionError(upload.error)}</p>}
      </form>
      {sources.isError && <p role="alert">{actionError(sources.error)}</p>}
      {!!sources.data?.filter((item) => ["IFC", "DOCUMENT", "EMAIL", "SCHEDULE"].includes(item.kind)).length && (
        <ul aria-label="Uploaded sources" className="mb-4 max-h-72 space-y-2 overflow-y-auto text-sm">
          {sources.data.filter((item) => ["IFC", "DOCUMENT", "EMAIL", "SCHEDULE"].includes(item.kind)).map((item) => (
            <li key={item.artifact_id} className="grid items-center gap-2 rounded border border-border p-2 sm:grid-cols-[1fr_12rem]">
              <span className="min-w-0 break-all">
                {item.file_name} · revision {item.revision}
                <span className="block text-muted-foreground" title={item.sha256}>SHA-256 {item.sha256.slice(0, 12)}</span>
              </span>
              <select className={inputClass} aria-label={`Import role for ${item.file_name}`} value={selected[item.artifact_id] ?? ""}
                onChange={(event) => assign(item.artifact_id, event.target.value as Role | "")}>
                <option value="">Skip</option>
                {Object.entries(formats).filter(([key]) => (item.kind === "IFC") === (key === "IFC"))
                  .map(([key, [label]]) => <option key={key} value={key}>{label}</option>)}
              </select>
            </li>
          ))}
        </ul>
      )}
      {ifc && inspect.isPending && <p role="status">Inspecting IFC…</p>}
      {inspect.isError && <p role="alert">{actionError(inspect.error)}</p>}
      {ifc && inspect.data && (
        <div className="mb-4 space-y-3 text-sm">
          <label>IFC storey
            <select className={inputClass} value={storey || inspect.data.selected_storey_global_id || ""}
              onChange={(event) => { setStorey(event.target.value); setConfirm(false); }}>
              <option value="">Choose a storey</option>
              {inspect.data.storeys.map((item) => (
                <option key={item.step_id} value={item.global_id}>{item.name || item.global_id}</option>
              ))}
            </select>
          </label>
          <p>{inspect.data.schema_name} · {inspect.data.entities.length} entities · {inspect.data.relations.length} relationships · {inspect.data.properties.length} properties</p>
          <details>
            <summary>IFC identity candidates</summary>
            <ul className="mt-2 max-h-48 overflow-y-auto">
              {inspect.data.entities.map((item) => (
                <li className="break-all" key={item.step_id}>
                  {item.name || item.ifc_class} · {item.global_id}{item.tag ? ` · ${item.tag}` : ""}{item.planning_role ? ` · ${item.planning_role}` : ""}
                </li>
              ))}
            </ul>
          </details>
          <ul className="list-disc pl-5">
            {[...inspect.data.review_reasons, ...inspect.data.limitations, ...inspect.data.coverage_limitations]
              .map((item, index) => <li key={index}>{item}</li>)}
          </ul>
          <label className="flex items-start gap-2">
            <input type="checkbox" checked={confirm} onChange={(event) => setConfirm(event.target.checked)}
              disabled={!inspect.data.selected_storey_global_id || Boolean(inspect.data.review_reasons.length || inspect.data.coverage_limitations.length)} />
            I verified that this source covers the selected floor and its collision geometry.
          </label>
          <p className="text-muted-foreground">{confirm ? "The importer will still validate coverage and geometry." : "Import with view-only coverage."}</p>
        </div>
      )}
      {!!Object.values(selected).some((intent) => ["SCHEDULE", "PROCUREMENT", "CONNECTIVITY"].includes(intent)) && (
        <label className="mb-3 block text-sm">XLSX sheet name, if needed
          <input className={inputClass} value={sheet} onChange={(event) => setSheet(event.target.value)} />
        </label>
      )}
      <Button disabled={start.isPending || upload.isPending || !Object.keys(selected).length ||
        Boolean(ifc && (!inspect.data?.selected_storey_global_id || inspect.data.review_reasons.length))}
        onClick={() => start.mutate()}>
        Import {Object.keys(selected).length || ""} selected sources
      </Button>
      {start.isError && <p className="mt-2 text-sm text-destructive" role="alert">{actionError(start.error)}</p>}
      <div className="mt-5 space-y-2 text-sm">
        <div className="flex items-center justify-between">
          <h3 className="font-semibold">Import and planning jobs</h3>
          <Button disabled={jobs.isFetching} onClick={() => void jobs.refetch()}>Refresh jobs</Button>
        </div>
        {jobs.isError && <p role="alert">{actionError(jobs.error)}</p>}
        {!!jobs.data?.length && <ul className="space-y-2">{jobs.data.map((item) => (
          <ImportJob key={item.job_id} item={item} path={path} project={project} version={version} sources={sources.data ?? []} />
        ))}</ul>}
      </div>
    </Card>
  );
}
