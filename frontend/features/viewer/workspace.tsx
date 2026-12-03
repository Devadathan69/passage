"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { z } from "zod";
import {
  ArrowRight,
  Box,
  Clock3,
  FileCheck2,
  FolderOpen,
  GitBranch,
  Route,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Button } from "@/components/ui/button";
import { api, ApiError, request, artifactBytes } from "@/lib/api/client";
import { useProjectSelection } from "@/lib/project-selection";
import {
  analysisSchema,
  readReplay,
  replaySchema,
  sameWorld,
  snapshotSchema,
  when,
  type MeshData,
  type World,
} from "./data";
import { EvidenceLinks, Panels, pretty, type LinkTo } from "./panels";
import { Viewport } from "./viewport";
import { LiveScenario } from "@/features/scenarios/live-actions";
import { VerificationPanel } from "@/features/verification/verification-panel";
import { decodeMeshes } from "./artifact-meshes";
import { ReplayFile } from "./replay-file";

const localExample = "/atlas/workspace.json";
export function TwinWorkspace({ section }: { section: string }) {
  return (
    <Suspense fallback={<p role="status">Loading workspace…</p>}>
      <Workspace section={section} />
    </Suspense>
  );
}

function Workspace({ section }: { section: string }) {
  const params = useSearchParams(),
    router = useRouter(),
    pathname = usePathname();
  const selected = useProjectSelection((s) => s.id);
  const local = params.get("example") === "local";
  const example = params.get("example") === "atlas" || local;
  const client = useQueryClient();
  const file = params.get("file");
  const project = params.get("project") ?? selected;
  const run = params.get("run");
  const effective = params.get("at");
  const href: LinkTo = (path, changes = {}) => {
    const p = new URLSearchParams(params.toString());
    if (project && !example) p.set("project", project);
    for (const [key, value] of Object.entries(changes)) {
      if (value) p.set(key, value);
      else p.delete(key);
    }
    return path + (p.size ? "?" + p.toString() : "");
  };
  const load = useQuery({
    queryKey: [
      "twin-workspace",
      params.get("example"),
      file,
      project,
      run,
      params.get("version"),
      effective,
    ],
    enabled: example || !!project,
    queryFn: async ({ signal }) => {
      if (local) {
        const imported = client.getQueryData<z.infer<typeof replaySchema>>([
          "imported-replay",
          file,
        ]);
        if (!imported)
          throw new Error(
            "Reopen the local replay file for this browser session.",
          );
        return imported;
      }
      if (example) {
        const r = await fetch(localExample, { signal });
        if (!r.ok) throw new Error("The Atlas replay could not be loaded.");
        return readReplay(await r.json());
      }
      const meta = await api.project(project!, signal);
      const requested = params.get("version");
      const version =
        requested === null ? meta.world_version : Number(requested);
      if (
        !Number.isSafeInteger(version) ||
        version < 0 ||
        version > meta.world_version
      )
        throw new Error("Unknown project version.");
      const root = "/api/v1/projects/" + encodeURIComponent(project!);
      const projection = new URLSearchParams({ version: String(version) });
      if (effective) {
        if (!Number.isFinite(Date.parse(effective)))
          throw new Error("Unknown projection time.");
        projection.set("at", effective);
      }
      const s = await request(
        root + "/snapshot?" + projection.toString(),
        snapshotSchema,
        signal,
      );
      if (
        !sameWorld(s, { project_id: project!, world_version: version }) ||
        !sameWorld(s, s.project) ||
        (s.geometry && !sameWorld(s, s.geometry))
      )
        throw new Error(
          "The response contains mismatched world versions. Refresh the project.",
        );
      if (effective && Date.parse(s.effective_at) !== Date.parse(effective)) {
        throw new Error(
          "The platform returned a different effective time for this projection.",
        );
      }
      const analysis = run
        ? await request(
            root + "/analyses/" + encodeURIComponent(run),
            analysisSchema,
            signal,
          )
        : null;
      if (analysis && !sameWorld(s, analysis))
        throw new Error("This analysis is stale for the selected version.");
      const w: World = {
        snapshot: s,
        analysis,
        frames: [],
        windows: null,
        graph: null,
        recovery: null,
        scenarios: [],
      };
      let meshes: MeshData[] = [];
      let meshNote = "";
      if (s.geometry?.model_artifact_id) {
        try {
          const bytes = await artifactBytes(
            s.project_id,
            s.geometry.model_artifact_id,
            signal,
          );
          const artifact = s.artifacts.find(
            (a) => a.artifact_id === s.geometry?.model_artifact_id,
          );
          const digest = Array.from(
            new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)),
            (b) => b.toString(16).padStart(2, "0"),
          ).join("");
          if (!artifact || digest !== artifact.sha256)
            throw new Error("Mesh artifact checksum mismatch.");
          meshes = decodeMeshes(bytes);
        } catch (error) {
          meshNote =
            error instanceof Error
              ? error.message
              : "Mesh artifact unavailable.";
        }
      }
      return {
        worlds: [w],
        meshes,
        meshNote,
        source_text: {} as Record<string, string>,
        hypothetical_overrides: false,
      };
    },
    retry: false,
  });
  const [runId, setRunId] = useState("");
  const [projectionTime, setProjectionTime] = useState("");
  if (!example && !project)
    return (
      <section className="panel">
        <Box className="text-primary" />
        <h2>Open a project twin</h2>
        <p>
          Inspect the authored Atlas floor, or select a project from the
          connected backend.
        </p>
        <div className="flex flex-wrap gap-3">
          <Link className="action-link" href={pathname + "?example=atlas"}>
            Open Atlas example <ArrowRight size={16} />
          </Link>
          <Link className="source-link" href="/">
            Select a live project
          </Link>
        </div>
      </section>
    );
  if (load.isPending)
    return <p role="status">Loading versioned project geometry and records…</p>;
  if (load.isError) {
    const error = load.error;
    const message =
      error instanceof ApiError && error.status === 501
        ? "The platform has reserved this endpoint. Snapshot publishing is pending."
        : error instanceof ApiError && [401, 403].includes(error.status)
          ? "Access to this project is restricted."
          : error.message;
    return (
      <section className="panel">
        <h2>Workspace unavailable</h2>
        <p role="alert">{message}</p>
        {local && <ReplayFile />}
        <div className="flex gap-3">
          <Button onClick={() => void load.refetch()}>Retry</Button>
          <Link className="source-link" href={pathname + "?example=atlas"}>
            Open synthetic Atlas example
          </Link>
        </div>
      </section>
    );
  }
  const data = load.data,
    requestedVersion = params.get("version");
  const world =
    requestedVersion === null
      ? data.worlds.at(-1)
      : data.worlds.find(
          (w) => String(w.snapshot.world_version) === requestedVersion,
        );
  if (!world)
    return (
      <div className="panel">
        <p>This version is unavailable.</p>
        <Link className="source-link" href={href(pathname, { version: "" })}>
          Open latest version
        </Link>
      </div>
    );
  const s = world.snapshot;
  const frameIndex = Math.max(
    0,
    Math.min(world.frames.length - 1, Number(params.get("frame") ?? 0) || 0),
  );
  const frame = world.frames[frameIndex];
  const entity =
    s.entities.find((e) => e.entity_id === params.get("entity")) ??
    s.entities.find((e) => e.type === "ASSET") ??
    s.entities[0];
  const uid = entity?.entity_id ?? "";
  const equip = s.equipment.find((e) => e.entity_id === uid);
  const pieces = (frame?.elements ?? s.geometry?.elements ?? []).filter(
    (e) => e.entity_id === uid,
  );
  const evidenceIds = new Set([
    ...(equip?.evidence_ids ?? []),
    ...pieces.flatMap((e) => e.evidence_ids),
  ]);
  const choices = (s.geometry?.elements ?? []).map((e) => e.entity_id);
  const tab = (path: string) => href("/" + path);
  const setParam = (changes: Record<string, string>) =>
    router.replace(href(pathname, changes), { scroll: false });
  return (
    <div className="space-y-5">
      <header className="work-head">
        <div>
          <p className="eyebrow">
            {local
              ? "Imported synthetic replay"
              : example
                ? "Synthetic fixture replay"
                : "Connected project"}{" "}
            · {s.project.timezone}
          </p>
          <h1>{s.project.name}</h1>
          <p className="muted">
            {example
              ? data.hypothetical_overrides
                ? "Hypothetical input comparison"
                : "Equipment move-in review"
              : "Versioned construction workspace"}
          </p>
        </div>
        <label className="label">
          World version{" "}
          <select
            value={s.world_version}
            onChange={(e) =>
              setParam({ version: e.target.value, frame: "0", ref: "" })
            }
          >
            {data.worlds.map((w) => (
              <option
                key={w.snapshot.world_version}
                value={w.snapshot.world_version}
              >
                v{w.snapshot.world_version}
                {example
                  ? w.snapshot.world_version === 0
                    ? " · Original ETA"
                    : " · Revised ETA"
                  : ""}
              </option>
            ))}
          </select>
        </label>
      </header>
      <nav aria-label="Project records" className="review-tabs">
        {[
          ["twin", "Twin"],
          ["timeline", "Timeline"],
          ["graph", "Dependencies"],
          ["findings", "Findings"],
          ["scenarios", "Recovery"],
          ["evidence", "Evidence"],
          ["procurement", "Procurement"],
        ].map(([path, label]) => (
          <Link
            aria-current={section === path ? "page" : undefined}
            key={path}
            href={tab(path)}
          >
            {label}
          </Link>
        ))}
      </nav>
      {!example && (
        <div className="panel space-y-2">
          <p>
            Published projection at {when(s.effective_at, s.project.timezone)}
          </p>
          <form
            className="flex flex-wrap items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (projectionTime)
                setParam({
                  at: new Date(projectionTime).toISOString(),
                  run: "",
                });
            }}
          >
            <label className="label">
              Projection time on this device
              <input
                type="datetime-local"
                value={projectionTime}
                required
                onChange={(e) => setProjectionTime(e.target.value)}
              />
            </label>
            <Button type="submit">Load projection</Button>
          </form>
          <form
            className="flex flex-wrap items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              setParam({ run: runId.trim() });
            }}
          >
            <label className="label">
              Persisted analysis run ID
              <input
                value={runId}
                onChange={(e) => setRunId(e.target.value)}
                placeholder="Run UUID"
              />
            </label>
            <Button type="submit">Load run</Button>
          </form>
        </div>
      )}
      {"meshNote" in data && !!data.meshNote && (
        <p role="status">Showing the plan. {data.meshNote}</p>
      )}
      {section === "twin" ? (
        <>
          <div className="workspace-columns">
            <div className="space-y-3">
              {s.geometry ? (
                <Viewport
                  snapshot={s}
                  meshes={data.meshes}
                  frame={frame}
                  selected={uid}
                  select={(entity) => setParam({ entity })}
                />
              ) : (
                <div className="panel">
                  <h2>No imported model</h2>
                  <p>This snapshot has no geometry manifest.</p>
                </div>
              )}
              {frame && (
                <div className="panel">
                  <h2>
                    <Clock3 size={17} /> Site state
                  </h2>
                  <div className="flex flex-wrap gap-2">
                    {world.frames.map((f, i) => (
                      <Button
                        key={f.effective_at}
                        aria-pressed={i === frameIndex}
                        onClick={() => setParam({ frame: String(i) })}
                      >
                        {when(f.effective_at, s.project.timezone)}
                      </Button>
                    ))}
                  </div>
                  <p className="state-text">
                    <Route size={16} />
                    {pretty(frame.motion.status)}
                  </p>
                  <p className="muted">{frame.motion.explored_domain}</p>
                </div>
              )}
            </div>
            <aside className="panel inspector">
              <h2>
                <Box size={17} /> Asset inspector
              </h2>
              <label className="label">
                Selected record
                <select
                  value={uid}
                  onChange={(e) => setParam({ entity: e.target.value })}
                >
                  {s.entities
                    .filter(
                      (e) =>
                        choices.includes(e.entity_id) || e.entity_id === uid,
                    )
                    .map((e) => (
                      <option key={e.entity_id} value={e.entity_id}>
                        {e.canonical_tag}
                      </option>
                    ))}
                </select>
              </label>
              <h3>{entity?.display_name ?? "No element selected"}</h3>
              {equip && (
                <dl>
                  <dt>Packaged dimensions</dt>
                  <dd>
                    {equip.length_m} × {equip.width_m} × {equip.height_m} m
                  </dd>
                  <dt>Lateral allowance</dt>
                  <dd>{equip.lateral_clearance_m} m per side</dd>
                </dl>
              )}
              {pieces[0]?.ifc_global_id && (
                <dl>
                  <dt>IFC GlobalId</dt>
                  <dd className="mono break-all">{pieces[0].ifc_global_id}</dd>
                </dl>
              )}
              <EvidenceLinks
                records={s.evidence.filter((e) =>
                  evidenceIds.has(e.evidence_id),
                )}
                href={href}
              />
              <Link className="record-link" href={tab("graph")}>
                <GitBranch size={15} />
                Inspect dependencies
              </Link>
              <Link className="record-link" href={tab("scenarios")}>
                <FolderOpen size={15} />
                Compare recovery options
              </Link>
            </aside>
          </div>
          {world.analysis && (
            <section className="panel">
              <h2>
                <FileCheck2 size={18} /> Analysis at v{s.world_version}
              </h2>
              <p>{world.analysis.summary}</p>
              <Link className="source-link" href={tab("findings")}>
                Review findings <ArrowRight size={14} />
              </Link>
            </section>
          )}
        </>
      ) : (
        <Panels
          section={section}
          world={world}
          href={href}
          reference={params.get("ref") ?? ""}
          sources={data.source_text}
          live={!example}
        />
      )}
      {section === "scenarios" && !example && <LiveScenario snapshot={s} />}
      {!example && ["twin", "timeline", "graph", "findings", "scenarios"].includes(section) && (
        <VerificationPanel snapshot={s} section={section} run={run} href={href} />
      )}
      {example && (section === "scenarios" || section === "twin") && (
        <ReplayFile />
      )}
    </div>
  );
}
