"use client";

import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { z } from "zod";
import { api } from "@/lib/api/client";
import { useProjectSelection } from "@/lib/project-selection";
import { JobProgress, actionError } from "@/features/scenarios/live-actions";
import { Button } from "./ui/button";

export function ProjectOperations({
  section,
}: {
  section: "activity" | "settings";
}) {
  return (
    <Suspense fallback={<p role="status">Loading project context.</p>}>
      <Operations section={section} />
    </Suspense>
  );
}
function Operations({ section }: { section: "activity" | "settings" }) {
  const params = useSearchParams();
  const current = useProjectSelection((s) => s.id);
  const synthetic = params.has("example");
  const project = synthetic ? null : (params.get("project") ?? current);
  const [input, setInput] = useState(""),
    [job, setJob] = useState("");
  const metadata = useQuery({
    queryKey: ["project-settings", project],
    enabled: !!project && section === "settings",
    queryFn: ({ signal }) => api.project(project!, signal),
    retry: false,
  });
  return (
    <div className="space-y-4">
      <h1>{section === "settings" ? "Project settings" : "Agent activity"}</h1>
      {!project ? (
        <section className="panel">
          <h2>{synthetic ? "Synthetic Atlas replay" : "Select a project"}</h2>
          <p>
            {synthetic
              ? "The replay is read-only. Live project settings and durable jobs belong to a connected project."
              : "Choose a connected project to inspect its configuration or check a job."}
          </p>
          <Link className="source-link" href="/">
            Open project overview
          </Link>
        </section>
      ) : section === "activity" ? (
        <section className="panel space-y-3">
          <h2>Look up a job</h2>
          <form
            className="flex flex-wrap items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (z.uuid().safeParse(input.trim()).success)
                setJob(input.trim());
            }}
          >
            <label className="label">
              Job ID
              <input
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Job UUID"
                required
              />
            </label>
            <Button
              type="submit"
              disabled={!z.uuid().safeParse(input.trim()).success}
            >
              Check status
            </Button>
          </form>
          {job && <JobProgress project={project} id={job} />}
        </section>
      ) : (
        <section className="panel">
          <h2>Published project configuration</h2>
          {metadata.isPending ? (
            <p role="status">Reading metadata.</p>
          ) : metadata.isError ? (
            <p role="alert">{actionError(metadata.error)}</p>
          ) : metadata.data?.project_id === project ? (
            <dl className="inspector">
              <dt>Project</dt>
              <dd>{metadata.data.name}</dd>
              <dt>World version</dt>
              <dd>{metadata.data.world_version}</dd>
              <dt>Timezone</dt>
              <dd>{metadata.data.timezone}</dd>
              <dt>Model units</dt>
              <dd>{metadata.data.model_unit}</dd>
              <dt>Local origin</dt>
              <dd>{metadata.data.origin.join(", ")} m</dd>
            </dl>
          ) : (
            <p role="alert">Project identity differs from the request.</p>
          )}
          <Button
            onClick={() => void metadata.refetch()}
            disabled={metadata.isFetching}
          >
            Refresh
          </Button>
        </section>
      )}
    </div>
  );
}
