"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { ApiError, request } from "@/lib/api/client";
import type { Snapshot } from "@/features/viewer/data";

const job = z.object({
  job_id: z.uuid(),
  project_id: z.uuid(),
  world_version: z.number().int(),
  status: z.string(),
  progress: z.number().nullish(),
  result_id: z.uuid().nullish(),
});
const result = z.object({
  project_id: z.uuid(),
  world_version: z.number().int(),
  scenario_id: z.uuid(),
});
export function actionError(e: unknown) {
  if (e instanceof ApiError && e.status === 501)
    return "This operation is awaiting platform integration.";
  if (e instanceof ApiError && e.status === 409)
    return "This version changed. Refresh before submitting another proposal.";
  if (e instanceof ApiError && [401, 403].includes(e.status))
    return "Project access is restricted.";
  return e instanceof Error
    ? e.message
    : "The operation could not be completed.";
}
export function JobProgress({ id, project }: { id: string; project: string }) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ["job", project, id],
    queryFn: async ({ signal }) => {
      const value = await request(
        "/api/v1/jobs/" + encodeURIComponent(id),
        job,
        signal,
      );
      if (value.project_id !== project || value.job_id !== id)
        throw new Error("Job scope differs from the request.");
      return value;
    },
    retry: false,
    refetchInterval: (q) =>
      !q.state.error &&
      q.state.data &&
      ["QUEUED", "RUNNING", "FAILED_RETRYABLE"].includes(q.state.data.status) &&
      q.state.dataUpdateCount < 25
        ? Math.min(1000 * 2 ** Math.min(q.state.dataUpdateCount, 4), 12000)
        : false,
  });
  const completedVersion = query.data?.status === "SUCCEEDED" ? query.data.world_version : null;
  useEffect(() => {
    if (completedVersion !== null) {
      void client.invalidateQueries({ queryKey: ["formal-results", project, completedVersion] });
    }
  }, [client, completedVersion, project]);
  return (
    <div className="panel" role="status">
      <h3>Job {id}</h3>
      <p>
        {query.isPending
          ? "Reading job status…"
          : query.isError
            ? actionError(query.error)
            : query.data.status}
      </p>
      {query.data?.result_id && <p>Result {query.data.result_id}</p>}
      <Button disabled={query.isFetching} onClick={() => void query.refetch()}>
        Refresh status
      </Button>
    </div>
  );
}
export function LiveScenario({ snapshot: s }: { snapshot: Snapshot }) {
  const [kind, setKind] = useState<"UPDATE_ETA" | "RESCHEDULE_ACTIVITY">(
    "UPDATE_ETA",
  );
  const [uid, setUid] = useState(""),
    [when, setWhen] = useState(""),
    [source, setSource] = useState("");
  const [note, setNote] = useState(""),
    [pending, setPending] = useState(false),
    [jobId, setJobId] = useState("");
  const root = "/api/v1/projects/" + encodeURIComponent(s.project_id);
  const targets =
    kind === "UPDATE_ETA"
      ? s.equipment.map((e) => e.entity_id)
      : s.activities.map((a) => a.activity_id);
  const target = targets.includes(uid) ? uid : (targets[0] ?? "");
  const eid = source || s.evidence[0]?.evidence_id || "";
  async function evaluate() {
    if (!target || !eid || !when) return;
    setPending(true);
    setNote("");
    setJobId("");
    try {
      const proposal = {
        parent_version: s.world_version,
        changes: [
          {
            entity_id: target,
            kind,
            parameters: {
              [kind === "UPDATE_ETA" ? "expected_at" : "start"]: new Date(
                when,
              ).toISOString(),
            },
            evidence_ids: [eid],
          },
        ],
      };
      const branch = await request(root + "/scenarios", result, undefined, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(proposal),
      });
      if (
        branch.project_id !== s.project_id ||
        branch.world_version !== s.world_version
      )
        throw new Error("Scenario version mismatch.");
      const task = await request(
        root +
          "/scenarios/" +
          encodeURIComponent(branch.scenario_id) +
          "/evaluate",
        job,
        undefined,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ expected_version: s.world_version }),
        },
      );
      if (
        task.project_id !== s.project_id ||
        task.world_version !== s.world_version
      )
        throw new Error("Evaluation job version mismatch.");
      setJobId(task.job_id);
    } catch (e) {
      setNote(actionError(e));
    } finally {
      setPending(false);
    }
  }
  return (
    <section className="panel space-y-3">
      <h2>Evaluate a hypothetical change</h2>
      <label className="label">
        Change
        <select
          value={kind}
          onChange={(e) => setKind(e.target.value as typeof kind)}
        >
          <option value="UPDATE_ETA">Update arrival estimate</option>
          <option value="RESCHEDULE_ACTIVITY">Reschedule activity</option>
        </select>
      </label>
      <label className="label">
        Affected record
        <select value={target} onChange={(e) => setUid(e.target.value)}>
          {targets.map((t) => (
            <option key={t} value={t}>
              {s.entities.find((e) => e.entity_id === t)?.canonical_tag ?? t}
            </option>
          ))}
        </select>
      </label>
      <label className="label">
        Proposed time ({Intl.DateTimeFormat().resolvedOptions().timeZone})
        <input
          type="datetime-local"
          value={when}
          onChange={(e) => setWhen(e.target.value)}
        />
      </label>
      <label className="label">
        Supporting reference
        <select value={eid} onChange={(e) => setSource(e.target.value)}>
          {s.evidence.map((e) => (
            <option key={e.evidence_id} value={e.evidence_id}>
              {e.source_kind} · {e.evidence_id.slice(0, 8)}
            </option>
          ))}
        </select>
      </label>
      <Button
        disabled={pending || !target || !eid || !when}
        onClick={() => void evaluate()}
      >
        {pending ? "Submitting…" : "Create and evaluate scenario"}
      </Button>
      {note && <p role="alert">{note}</p>}
      {jobId && <JobProgress id={jobId} project={s.project_id} />}
    </section>
  );
}
