"use client";

import Link from "next/link";
import dynamic from "next/dynamic";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { ArrowUpRight, FileText, GitBranch } from "lucide-react";
import type { Evidence, World } from "./data";
import { when } from "./data";
import { artifactBytes } from "@/lib/api/client";
import { actionError } from "@/features/scenarios/live-actions";
import { ActivityTimeline } from "../timeline/activity-timeline";

const DependencyMap = dynamic(() => import("../graph/dependency-map"), {
  ssr: false,
  loading: () => <p role="status">Loading relationship map.</p>,
});

export type LinkTo = (path: string, changes?: Record<string, string>) => string;
export const pretty = (value: string) =>
  value.toLowerCase().replaceAll("_", " ");
export function EvidenceLinks({
  records,
  href,
}: {
  records: Evidence[];
  href: LinkTo;
}) {
  return (
    <div className="flex flex-wrap gap-2">
      {records.map((e, i) => (
        <Link
          className="source-link"
          key={e.evidence_id}
          href={href("/evidence", { ref: e.evidence_id })}
        >
          <FileText size={13} />
          {pretty(e.source_kind)} {i + 1}
        </Link>
      ))}
    </div>
  );
}
export function Panels({
  section,
  world,
  href,
  reference,
  sources,
  live,
}: {
  section: string;
  world: World;
  href: LinkTo;
  reference: string;
  sources: Record<string, string>;
  live: boolean;
}) {
  const { snapshot: s, analysis, recovery } = world;
  const [category, setCategory] = useState("ALL");
  const [severity, setSeverity] = useState("ALL");
  const chosen =
    s.evidence.find((e) => e.evidence_id === reference) ?? s.evidence[0];
  const artifact = s.artifacts.find(
    (a) => a.artifact_id === chosen?.artifact_id,
  );
  const sourceFile = useQuery({
    queryKey: [
      "evidence-text",
      live,
      s.project_id,
      s.world_version,
      artifact?.sha256,
    ],
    enabled:
      live &&
      section === "evidence" &&
      !!artifact &&
      !(artifact.artifact_id in sources) &&
      !!artifact.file_name.match(/\.(txt|md|csv|eml|ifc|json)$/i),
    retry: false,
    queryFn: async ({ signal }) => {
      if (!artifact) throw new Error("Missing artifact metadata.");
      const bytes = await artifactBytes(
        s.project_id,
        artifact.artifact_id,
        signal,
      );
      const hash = Array.from(
        new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)),
        (b) => b.toString(16).padStart(2, "0"),
      ).join("");
      if (hash !== artifact.sha256)
        throw new Error("Source checksum mismatch.");
      return new TextDecoder().decode(bytes);
    },
  });
  const tag = (uid: string) =>
    s.entities.find((e) => e.entity_id === uid)?.canonical_tag ?? uid;
  const tz = s.project.timezone;
  const date = (v?: string | null) => (v ? when(v, tz) : "Unspecified");
  if (section === "evidence") {
    const e =
      s.evidence.find((e) => e.evidence_id === reference) ?? s.evidence[0];
    if (!e) return <p>No source references in this version.</p>;
    const a = artifact,
      raw = sources[e.artifact_id] ?? sourceFile.data;
    let excerpt = raw;
    const loc = e.locator;
    if (
      raw &&
      loc.type === "text_span" &&
      typeof loc.start === "number" &&
      typeof loc.end === "number"
    )
      excerpt = raw.slice(loc.start, loc.end);
    if (raw && loc.type === "row" && typeof loc.row === "number")
      excerpt = raw.split(/\r?\n/)[loc.row - 1];
    if (raw && loc.type === "entity" && typeof loc.ifc_global_id === "string") {
      const gid = loc.ifc_global_id;
      excerpt = raw
        .split(/\r?\n/)
        .filter((l) => l.includes(gid))
        .join("\n");
    }
    return (
      <div className="workspace-columns">
        <div className="panel">
          <h2>Source references</h2>
          {s.evidence.map((ref) => (
            <Link
              key={ref.evidence_id}
              className="record-link"
              aria-current={
                e.evidence_id === ref.evidence_id ? "true" : undefined
              }
              href={href("/evidence", { ref: ref.evidence_id })}
            >
              {
                s.artifacts.find((a) => a.artifact_id === ref.artifact_id)
                  ?.file_name
              }
              <small>
                {pretty(ref.source_kind)} · revision {ref.source_version}
              </small>
            </Link>
          ))}
        </div>
        <article className="panel">
          <h2>{a?.file_name ?? "Source artifact"}</h2>
          <p className="muted">
            Revision {e.source_version} · {pretty(loc.type)}
          </p>
          <pre className="source-excerpt">
            {excerpt ??
              (sourceFile.isError
                ? actionError(sourceFile.error)
                : sourceFile.isFetching
                  ? "Loading source bytes…"
                  : "No text preview for this artifact.")}
          </pre>
          <details>
            <summary>Source locator and checksum</summary>
            <pre>{JSON.stringify(loc, null, 2)}</pre>
            <code className="break-all">{a?.sha256}</code>
          </details>
        </article>
      </div>
    );
  }
  if (section === "graph") {
    const rels = [
      ...(world.graph?.relationships ?? s.relationships),
      ...(analysis?.discovery?.proposed_relationships ?? []),
    ];
    return (
      <div className="grid gap-4">
        <DependencyMap world={world} href={href} />
        <section className="panel">
          <h2>Dependency inspector</h2>
          {rels.length === 0 && <p>No typed relationships in this version.</p>}
          {rels.map((r) => (
            <div className="data-row" key={r.relationship_id}>
              <div>
                <span className="mono">{tag(r.source_id)}</span>{" "}
                <span className="muted">→</span>{" "}
                <span className="mono">{tag(r.target_id)}</span>
                <small>
                  {pretty(r.type)} · {pretty(r.layer)} ·{" "}
                  {pretty(r.review_status)}
                </small>
              </div>
              {r.proof_id && (
                <a className="source-link" href={"#proof-" + r.proof_id}>
                  Inspect proof <ArrowUpRight size={13} />
                </a>
              )}
            </div>
          ))}
        </section>
        {analysis?.discovery?.proofs.map((p) => (
          <section
            id={"proof-" + p.proof_id}
            className="panel"
            key={p.proof_id}
          >
            <h2>
              <GitBranch size={18} /> Conditional precedence
            </h2>
            <p>{p.conditional_constraint}</p>
            <p>{p.alternative_route_coverage}</p>
            <small>
              {pretty(p.before?.outcome ?? "unknown")} →{" "}
              {pretty(p.after?.outcome ?? "unknown")}
            </small>
            <small>
              {pretty(p.status)} · {pretty(p.review_status)} · evidence rubric{" "}
              {p.confidence.score.toFixed(2)}
            </small>
            <EvidenceLinks records={p.evidence} href={href} />
            <p className="muted">{p.limitations.join(" ")}</p>
          </section>
        ))}
      </div>
    );
  }
  if (section === "findings") {
    const all = analysis?.finding_records ?? [];
    const filtered = all.filter(
      (f) =>
        (category === "ALL" || f.category === category) &&
        (severity === "ALL" || f.severity === severity),
    );
    return (
      <section className="panel">
        <h2>Findings at v{s.world_version}</h2>
        {all.length > 0 && (
          <div className="flex flex-wrap gap-3">
            <label className="label">
              Category
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value)}
              >
                {["ALL", ...new Set(all.map((f) => f.category))].map((v) => (
                  <option key={v} value={v}>
                    {pretty(v)}
                  </option>
                ))}
              </select>
            </label>
            <label className="label">
              Severity
              <select
                value={severity}
                onChange={(e) => setSeverity(e.target.value)}
              >
                {["ALL", ...new Set(all.map((f) => f.severity))].map((v) => (
                  <option key={v} value={v}>
                    {pretty(v)}
                  </option>
                ))}
              </select>
            </label>
          </div>
        )}
        {all.length > 0 && filtered.length === 0 && (
          <p>No findings match these filters.</p>
        )}
        {!analysis && <p>Load a persisted analysis run to review findings.</p>}
        {analysis && analysis.finding_records.length === 0 && (
          <p>The recorded run returned no findings. {analysis.summary}</p>
        )}
        {filtered.map((f) => (
          <article className="finding" key={f.finding_id}>
            <small>
              {pretty(f.severity)} · {pretty(f.category)} ·{" "}
              {pretty(f.review_status)}
            </small>
            <h3>{f.summary}</h3>
            <p>
              Recorded: {String(f.actual)}
              <br />
              Required: {String(f.required)}
            </p>
            <p>{f.proposed_action}</p>
            <div className="flex flex-wrap gap-2">
              {f.affected_ids.map((id) => (
                <Link
                  className="source-link"
                  key={id}
                  href={href("/twin", { entity: id })}
                >
                  {tag(id)} <ArrowUpRight size={13} />
                </Link>
              ))}
              {f.proof_ids.length > 0 && (
                <Link
                  className="source-link"
                  href={href("/graph") + "#proof-" + f.proof_ids[0]}
                >
                  View proof
                </Link>
              )}
            </div>
            <EvidenceLinks records={f.evidence} href={href} />
          </article>
        ))}
      </section>
    );
  }
  if (section === "scenarios" && live && !recovery) return null;
  if (section === "scenarios")
    return (
      <section className="panel">
        <h2>Recovery comparison</h2>
        <p className="muted">
          Ranked by modeled project finish, then total schedule disruption. All
          changes require approval.
        </p>
        {!recovery && <p>No evaluated recovery scenarios in this version.</p>}
        {recovery?.candidates.map((c) => {
          const changes =
            world.scenarios.find((s) => s.scenario_id === c.scenario_id)
              ?.changes ?? [];
          const finish = c.impact?.schedule.reduce<string | null>(
            (latest, a) =>
              a.projected_finish &&
              (!latest || Date.parse(a.projected_finish) > Date.parse(latest))
                ? a.projected_finish
                : latest,
            null,
          );
          return (
            <article key={c.scenario_id} className="finding">
              <small>
                {c.rank ? "Rank " + c.rank + " · " : ""}
                {pretty(c.status)} · hypothetical
              </small>
              <h3>{changes.map((ch) => pretty(ch.kind)).join(", ")}</h3>
              {finish && (
                <p>
                  Projected finish · {date(finish)} ({tz})
                </p>
              )}
              {changes.map((ch) => (
                <p key={ch.kind}>
                  {Object.entries(ch.parameters)
                    .map(([k, v]) => pretty(k) + " " + date(String(v)))
                    .join(" · ")}{" "}
                  ({tz})
                </p>
              ))}
              {c.impact?.affected_activities.map((a) => (
                <small key={a.activity_id}>
                  {tag(a.activity_id)} ·{" "}
                  {a.finish_delta_s === null
                    ? "unknown"
                    : (a.finish_delta_s / 86400).toFixed(1) +
                      " d from baseline"}
                </small>
              ))}
              <p>{c.unresolved_requirements.join(" ")}</p>
              <p className="muted">
                Review by {c.required_approvals.join(", ")}
              </p>
            </article>
          );
        })}
      </section>
    );
  if (section === "timeline")
    return (
      <section className="panel">
        <h2>Construction timeline</h2>
        <small>All times in {tz}</small>
        <ActivityTimeline world={world} />
        <h3>Access after forecast arrival</h3>
        {world.windows ? (
          world.windows.windows.length ? (
            world.windows.windows.map((w) => (
              <p key={w.earliest_start}>
                {date(w.earliest_start)} – {date(w.latest_start)} start · finish
                by {date(w.latest_finish)}
              </p>
            ))
          ) : (
            <p>No full-duration modeled window in the evaluated horizon.</p>
          )
        ) : (
          <p>No computed access windows loaded.</p>
        )}
        {analysis?.impact && (
          <p>
            Schedule: {pretty(analysis.impact.status)}.{" "}
            {analysis.impact.unresolved_constraints.join(" ")}
          </p>
        )}
      </section>
    );
  if (section === "procurement")
    return (
      <section className="panel">
        <h2>Equipment and deliveries</h2>
        {s.order_lines.map((o) => (
          <article className="finding" key={o.order_line_id}>
            <small>
              {o.order_reference} · line {o.line_reference}
            </small>
            <Link
              className="source-link"
              href={href("/twin", { entity: o.equipment_id })}
            >
              {tag(o.equipment_id)} <ArrowUpRight size={13} />
            </Link>
            <p>
              {o.supplier} · quantity {o.quantity}
            </p>
            {s.deliveries
              .filter((d) => d.order_line_id === o.order_line_id)
              .map((d) => (
                <div key={d.recorded_at}>
                  <p>
                    {pretty(d.kind)} ·{" "}
                    {d.expected_interval
                      ? date(d.expected_interval.start) +
                        " – " +
                        date(d.expected_interval.end)
                      : date(d.delivered_at ?? d.expected_at)}
                  </p>
                  <EvidenceLinks
                    records={s.evidence.filter((e) =>
                      d.evidence_ids.includes(e.evidence_id),
                    )}
                    href={href}
                  />
                </div>
              ))}
          </article>
        ))}
      </section>
    );
  return null;
}
