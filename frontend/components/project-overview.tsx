"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { ArrowRight, FolderKanban } from "lucide-react";
import { useState } from "react";

import { CreateProject, ProjectIntake } from "@/components/project-intake";
import { ProjectPlanning } from "@/components/project-planning";
import { ProjectVersions } from "@/components/project-versions";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { WorkspaceState } from "@/components/workspace-state";
import { ApiError, api } from "@/lib/api/client";
import { useProjectSelection } from "@/lib/project-selection";

function QueryError({ error, retry }: { error: Error; retry: () => void }) {
  const restricted = error instanceof ApiError && [401, 403].includes(error.status);
  return (
    <Card>
      <p role="alert" className="mb-3 text-sm text-destructive">
        {restricted ? "Project access is restricted." : "Project data could not be loaded."}
      </p>
      <Button onClick={retry}>Try again</Button>
    </Card>
  );
}

function ProjectMetadata({ id }: { id: string }) {
  const project = useQuery({
    queryKey: ["project", id],
    queryFn: ({ signal }) => api.project(id, signal),
  });

  if (project.isPending) return <p role="status" className="text-sm">Loading project…</p>;
  if (project.isError) {
    return <QueryError error={project.error} retry={() => void project.refetch()} />;
  }

  const { data } = project;
  return (
    <div className="grid min-w-0 gap-4">
      <Card aria-labelledby="project-title">
        <h2 className="text-lg font-semibold" id="project-title">{data.name}</h2>
        {data.synthetic && <p className="mt-1 text-sm text-warning">Synthetic project</p>}
        <dl className="mt-4 grid gap-4 text-sm sm:grid-cols-2">
          {[
            ["World version", String(data.world_version)],
            ["Project timezone", data.timezone],
            ["Model units", data.model_unit],
            ["Project ID", data.project_id],
          ].map(([term, value]) => (
            <div key={term} className="min-w-0">
              <dt className="text-muted-foreground">{term}</dt>
              <dd className="mt-1 break-words font-medium">{value}</dd>
            </div>
          ))}
        </dl>
      </Card>
      <Link className="action-link w-fit" href={`/datasets?project=${id}`}>Open dataset workspace <ArrowRight size={16} aria-hidden="true" /></Link>
      <ProjectIntake key={"sources-" + id} project={id} version={data.world_version} />
      <ProjectPlanning key={"planning-" + id} project={id} version={data.world_version} />
      <ProjectVersions key={`versions-${id}-${data.world_version}`} project={id} version={data.world_version} />
    </div>
  );
}

export function ProjectOverview() {
  const [offset, setOffset] = useState(0);
  const selected = useProjectSelection((state) => state.id);
  const selectProject = useProjectSelection((state) => state.selectProject);
  const projects = useQuery({
    queryKey: ["projects", offset],
    queryFn: ({ signal }) => api.projects(offset, signal),
  });

  if (projects.isPending) return <p role="status" className="text-sm">Loading projects…</p>;
  if (projects.isError) {
    return <QueryError error={projects.error} retry={() => void projects.refetch()} />;
  }
  if (!projects.data.projects.length && offset === 0) {
    return <CreateProject />;
  }

  const nextOffset = projects.data.next_offset;
  return (
    <div className="grid items-start gap-4 xl:grid-cols-[20rem_minmax(0,1fr)]">
      <div className="grid gap-4">
        <Card aria-labelledby="project-list-title">
          <div className="mb-3 flex items-center gap-2">
            <FolderKanban aria-hidden="true" size={17} className="text-primary" />
            <h2 className="font-semibold" id="project-list-title">Projects</h2>
          </div>
          <ul className="space-y-2">
            {projects.data.projects.map((project) => (
              <li key={project.project_id}>
                <Button
                  aria-pressed={selected === project.project_id}
                  className="w-full justify-between text-left"
                  onClick={() => selectProject(project.project_id)}
                >
                  <span className="min-w-0 truncate">{project.name}</span>
                  <ArrowRight aria-hidden="true" size={15} className="shrink-0" />
                </Button>
              </li>
            ))}
          </ul>
          {(offset > 0 || nextOffset != null) && (
            <div className="mt-3 flex flex-wrap gap-2">
              <Button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 20))}>
                Previous
              </Button>
              <Button disabled={nextOffset == null} onClick={() => {
                if (nextOffset != null) setOffset(nextOffset);
              }}>
                Next
              </Button>
            </div>
          )}
        </Card>
        <CreateProject onCreate={() => setOffset(0)} />
      </div>
      {selected ? (
        <ProjectMetadata id={selected} />
      ) : (
        <WorkspaceState title="Select a project">Choose a project to view its metadata.</WorkspaceState>
      )}
    </div>
  );
}
