"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { z } from "zod";

import { onboardingJobSchema } from "@/components/project-intake";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { actionError } from "@/features/scenarios/live-actions";
import { snapshotSchema } from "@/features/viewer/data";
import { request } from "@/lib/api/client";

const inputClass = "min-h-10 w-full rounded-lg border border-border bg-background px-3";
const poseSchema = z.tuple([z.number(), z.number(), z.number()]);

function parsePose(value: FormDataEntryValue | null) {
  const parts = String(value ?? "").split(",").map((part) => part.trim());
  const [x_m, y_m, theta_rad] = poseSchema.parse(parts.map((part) => part ? Number(part) : NaN));
  return { x_m, y_m, theta_rad };
}

export function ProjectPlanning({ project, version }: { project: string; version: number }) {
  const [mode, setMode] = useState<"movement" | "change">("movement");
  const queryClient = useQueryClient();
  const path = `/api/v1/projects/${project}`;
  const snapshot = useQuery({
    queryKey: ["planning-snapshot", project, version],
    queryFn: ({ signal }) => request(`${path}/snapshot?version=${version}`, snapshotSchema, signal),
    enabled: version > 0,
  });
  const edit = useMutation({
    mutationFn: (fields: FormData) => {
      const activity_id = String(fields.get("activity"));
      const evidence_ids = fields.getAll("evidence").map(String);
      const height = String(fields.get("height") ?? "").trim();
      const movement = mode === "movement" ? {
        activity_id,
        evidence_ids,
        equipment_id: String(fields.get("equipment")),
        floor_id: String(fields.get("floor")),
        start: parsePose(fields.get("start")),
        target: parsePose(fields.get("target")),
        vertical_limit_m: height ? Number(height) : null,
        uncertainty_margin_m: Number(fields.get("margin")),
      } : undefined;
      const site_changes = mode === "change" ? [{
        activity_id,
        evidence_ids,
        kind: String(fields.get("kind")),
        effective_at: z.iso.datetime({ offset: true }).parse(fields.get("effective")),
        geometry_entity_ids: [String(fields.get("solid"))],
      }] : undefined;
      return request(`${path}/planning-context`, onboardingJobSchema, undefined, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          expected_world_version: version, confirmed: fields.has("confirmed"), movement, site_changes,
        }),
      });
    },
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["onboarding-jobs", project] }),
  });

  if (snapshot.isError) return <p role="alert">{actionError(snapshot.error)}</p>;
  const data = snapshot.data;
  if (!data?.geometry || !data.activities.length) return null;
  const names = new Map(data.entities.map((entity) => [entity.entity_id, entity.display_name]));
  const options = (ids: string[]) => [...new Set(ids)].map((id) => <option key={id} value={id}>{names.get(id) ?? id}</option>);
  const files = new Map(data.artifacts.map((source) => [source.artifact_id, source.file_name]));
  const floors = data.geometry.elements.filter((item) => item.planning_role === "FLOOR");
  const hasMovementInputs = floors.length > 0 && data.equipment.length > 0;

  return (
    <Card>
      <details>
        <summary className="font-semibold">Planning context</summary>
        <p className="my-2 text-sm text-muted-foreground">
          {data.geometry.coverage_complete ? "The imported floor passed its coverage checks." : "View-only coverage. Movement results may be inconclusive."}
        </p>
        <form className="grid gap-3 text-sm" onSubmit={(event) => {
          event.preventDefault();
          edit.mutate(new FormData(event.currentTarget));
        }}>
          <label>Input
            <select className={inputClass} value={mode} onChange={(event) => {
              setMode(event.target.value === "change" ? "change" : "movement");
              edit.reset();
            }}>
              <option value="movement">Equipment movement</option>
              <option value="change">Planned geometry change</option>
            </select>
          </label>
          <label>Activity
            <select className={inputClass} name="activity" required>{options(data.activities.map((item) => item.activity_id))}</select>
          </label>
          {mode === "movement" ? (
            <>
              <div className="grid gap-3 sm:grid-cols-2">
                <label>Equipment envelope
                  <select className={inputClass} name="equipment" required>{options(data.equipment.map((item) => item.entity_id))}</select>
                </label>
                <label>Floor<select className={inputClass} name="floor" required>{options(floors.map((item) => item.entity_id))}</select></label>
              </div>
              {!hasMovementInputs && <p>Import a supported floor and an evidence-backed packaged envelope first.</p>}
              <div className="grid gap-3 sm:grid-cols-2">
                <label>Start pose (x m, y m, angle rad)<input className={inputClass} name="start" required /></label>
                <label>Target pose (x m, y m, angle rad)<input className={inputClass} name="target" required /></label>
                <label>Verified height limit (m)<input className={inputClass} name="height" type="number" step="any" min="0.001" /></label>
                <label>Uncertainty margin (m)<input className={inputClass} name="margin" type="number" step="any" min="0" defaultValue="0" required /></label>
              </div>
            </>
          ) : (
            <>
              <label>Geometry change
                <select className={inputClass} name="kind">
                  <option value="ADD_PARTITION">Add partition</option>
                  <option value="REMOVE_OBSTACLE">Remove obstacle</option>
                  <option value="INSTALL_EQUIPMENT">Install equipment</option>
                </select>
              </label>
              <label>Affected solid
                <select className={inputClass} name="solid" required>{options(data.geometry.elements
                  .filter((item) => ["OBSTACLE", "EQUIPMENT"].includes(item.planning_role)).map((item) => item.entity_id))}</select>
              </label>
              <label>Effective time with UTC offset
                <input className={inputClass} name="effective" placeholder="2026-12-14T08:00:00+05:30" required />
              </label>
            </>
          )}
          <label>Supporting evidence
            <select className="w-full rounded-lg border border-border bg-background px-3 py-2" name="evidence" multiple required>
              {data.evidence.map((item) => (
                <option key={item.evidence_id} value={item.evidence_id}>
                  {files.get(item.artifact_id) ?? item.artifact_id} · {item.source_kind} · {item.evidence_id}
                </option>
              ))}
            </select>
          </label>
          <label><input type="checkbox" name="confirmed" required /> I reviewed these inputs against the selected evidence.</label>
          {edit.isError && <p role="alert" className="text-destructive">
            {edit.error instanceof z.ZodError ? "Enter poses as three finite numbers or enter a timestamp with its UTC offset." : actionError(edit.error)}
          </p>}
          {edit.isSuccess && <p role="status">Saved to the planning job queue.</p>}
          <Button type="submit" disabled={edit.isPending || (mode === "movement" && !hasMovementInputs)}>Save planning context</Button>
        </form>
      </details>
    </Card>
  );
}
