"use client";

import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { actionError } from "@/features/scenarios/live-actions";
import { request } from "@/lib/api/client";

const side = z.object({
  value: z.unknown(), evidence_ids: z.array(z.uuid()), truncated: z.boolean(),
}).nullable();
const comparison = z.object({
  from_version: z.number(), to_version: z.number(), change_count: z.number(),
  changes_truncated: z.boolean(), impact_truncated: z.boolean(), limitations: z.array(z.string()),
  changes: z.array(z.object({
    kind: z.string(), key: z.string(), operation: z.string(), before: side, after: side,
  })),
  impact_candidates: z.array(z.object({
    activity_id: z.uuid(), seed_id: z.uuid(), path_world_version: z.number(),
    path: z.array(z.object({ relationship_id: z.uuid(), type: z.string() })),
  })),
});
type Side = z.infer<typeof side>;

function Values({ label, side, project, version }: { label: string; side: Side; project: string; version: number }) {
  if (!side) return <p>{label} · no record</p>;
  return (
    <div>
      <h4 className="font-medium">{label}</h4>
      {side.value !== null && <pre className="my-1 max-h-40 overflow-auto whitespace-pre-wrap break-all text-xs">
        {JSON.stringify(side.value, null, 2)}
      </pre>}
      {side.truncated && <p>Some details exceed the comparison limit.</p>}
      {!!side.evidence_ids.length && (
        <Link className="underline" href={`/evidence?project=${project}&version=${version}`}>
          Browse version {version} evidence
        </Link>
      )}
    </div>
  );
}

export function ProjectVersions({ project, version }: { project: string; version: number }) {
  const compare = useMutation({
    mutationFn: (fields: FormData) => {
      const query = new URLSearchParams({
        from_version: String(fields.get("from")), to_version: String(fields.get("to")), limit: "30",
      });
      return request(`/api/v1/projects/${project}/version-diff?${query}`, comparison);
    },
  });
  const data = compare.data;
  if (version === 0) return null;
  return (
    <Card>
      <details>
        <summary className="font-semibold">Compare world versions</summary>
        <form className="mt-3 flex flex-wrap items-end gap-3 text-sm" onSubmit={(event) => {
          event.preventDefault();
          compare.mutate(new FormData(event.currentTarget));
        }}>
          {(["from", "to"] as const).map((name) => (
            <label key={name} className="capitalize">{name} version
              <input className="block min-h-10 w-24 rounded-lg border border-border bg-background px-3"
                type="number" name={name} min={0} max={version} required
                defaultValue={name === "to" ? version : version - 1} />
            </label>
          ))}
          <Button type="submit" disabled={compare.isPending}>Compare</Button>
        </form>
        {compare.isError && <p className="mt-2 text-sm" role="alert">{actionError(compare.error)}</p>}
        {data && (
          <div className="mt-3 space-y-3 text-sm" aria-live="polite">
            <p>Versions {data.from_version} → {data.to_version} · {data.change_count} source changes</p>
            <ul className="max-h-80 space-y-2 overflow-y-auto">
              {data.changes.map((change) => (
                <li key={`${change.kind}:${change.key}`} className="rounded border border-border p-2">
                  <details>
                    <summary className="break-all">{change.operation} · {change.kind} · {change.key}</summary>
                    <div className="mt-1 grid min-w-0 gap-2 sm:grid-cols-2">
                      <Values label="Before" side={change.before} project={project} version={data.from_version} />
                      <Values label="After" side={change.after} project={project} version={data.to_version} />
                    </div>
                  </details>
                </li>
              ))}
            </ul>
            <p>{data.impact_candidates.length} candidate affected activities</p>
            {!!data.impact_candidates.length && (
              <ul className="max-h-40 overflow-auto">
                {data.impact_candidates.map((item) => (
                  <li className="break-all" key={`${item.activity_id}:${item.path_world_version}`}>
                    {item.activity_id} · version {item.path_world_version} · {item.path.length} causal steps
                  </li>
                ))}
              </ul>
            )}
            {data.changes_truncated || data.impact_truncated ? <p>Comparison results were truncated.</p> : null}
            <ul className="list-disc pl-4 text-muted-foreground">
              {data.limitations.map((item) => <li key={item}>{item}</li>)}
            </ul>
          </div>
        )}
      </details>
    </Card>
  );
}
