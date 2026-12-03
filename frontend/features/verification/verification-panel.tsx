"use client";

import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { FileCheck2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { apiUrl, request } from "@/lib/api/client";
import { actionError } from "@/features/scenarios/live-actions";
import type { Snapshot } from "@/features/viewer/data";
import type { LinkTo } from "@/features/viewer/panels";
import {
  displayCertificate,
  inspectEnvelope,
  resultList,
  statusLabels,
  type FormalRecord,
  type ResultPage,
} from "./records";

const labels: Record<string, string> = {
  schedule: "Schedule feasibility",
  recovery: "Hypothetical recovery schedule",
  infeasibility: "Schedule contradiction",
  dependency: "Directed dependency path",
  reachable: "Reachable activities",
  access: "Access-window precedence",
};

function Certificate({ result, root }: { result: FormalRecord; root: string }) {
  const [open, setOpen] = useState(false);
  const query = useQuery({
    queryKey: [
      "formal-certificate",
      result.project_id,
      result.verification_id,
      result.certificate_digest,
    ],
    enabled: open,
    retry: false,
    queryFn: async ({ signal }) => {
      const response = await fetch(
        apiUrl(root + "/" + result.verification_id + "/certificate"),
        { signal, cache: "no-store" },
      );
      if (!response.ok)
        throw new Error(
          "Certificate retrieval failed (HTTP " + response.status + ").",
        );
      const raw = await response.text();
      const decoded = inspectEnvelope(raw, result);
      return {
        raw,
        spec: decoded.spec_version,
        ...displayCertificate(raw),
      };
    },
  });
  function download(raw: string) {
    const url = URL.createObjectURL(
      new Blob([raw], { type: "application/json" }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = "passage-" + result.verification_id + ".json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return (
    <details onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>Inspect constraints and certificate</summary>
      {open && query.isPending && <p role="status">Loading certificate…</p>}
      {query.isError && <p role="alert">{actionError(query.error)}</p>}
      {query.data && (
        <div className="space-y-2">
          <p>
            Formal specification {query.data.spec}. Times and durations are in
            microseconds.
          </p>
          <h4>Certificate witness</h4>
          <pre className="source-excerpt">{query.data.witness}</pre>
          <h4>Encoded constraints</h4>
          <pre className="source-excerpt">{query.data.constraints}</pre>
          <p className="mono break-all">
            Input SHA-256 · {result.input_digest}
          </p>
          <p className="mono break-all">
            Certificate SHA-256 · {result.certificate_digest}
          </p>
          <Button onClick={() => download(query.data.raw)}>
            Download certificate JSON
          </Button>
        </div>
      )}
    </details>
  );
}

export function VerificationPanel({
  snapshot,
  section,
  run,
  href,
}: {
  snapshot: Snapshot;
  section: string;
  run: string | null;
  href: LinkTo;
}) {
  const { project_id: project, world_version: version } = snapshot;
  const root =
    "/api/v1/projects/" + encodeURIComponent(project) + "/verifications";
  const query = useInfiniteQuery({
    queryKey: ["formal-results", project, version],
    initialPageParam: 0,
    getNextPageParam: (last: ResultPage) => last.next_offset ?? undefined,
    queryFn: async ({ signal, pageParam }) => {
      const data = await request(
        root + "?world_version=" + version + "&offset=" + pageParam,
        resultList,
        signal,
      );
      if (
        data.items.some(
          (r) => r.project_id !== project || r.world_version !== version,
        )
      )
        throw new Error(
          "Verification results belong to a different project or world version.",
        );
      return data;
    },
    retry: false,
  });
  const kinds =
    section === "scenarios"
      ? ["recovery", "infeasibility"]
      : section === "graph"
        ? ["access", "dependency", "reachable"]
        : null;
  const records = query.data?.pages
    .flatMap((p) => p.items)
    .filter(
      (r) =>
        (!kinds || kinds.includes(r.certificate_type)) &&
        (section === "scenarios"
          ? !!r.scenario_id
          : !r.scenario_id && (!run || r.analysis_id === run)),
    );
  return (
    <section className="panel space-y-3" aria-label="Formal verification">
      <h2>
        <FileCheck2 size={18} /> Formal verification at v{version}
      </h2>
      {query.isPending && <p role="status">Loading verification records…</p>}
      {query.isError && <p role="alert">{actionError(query.error)}</p>}
      {records?.length === 0 && (
        <p>
          {query.hasNextPage
            ? "No matching records on the loaded pages."
            : "No formal verification records for this selection."}
        </p>
      )}
      {records?.map((r) => (
        <article className="space-y-2 border-t pt-3" key={r.verification_id}>
          <h3>
            {labels[r.certificate_type] ?? r.certificate_type} ·{" "}
            {statusLabels[r.status]}
          </h3>
          {r.status === "STALE" && r.recorded_status && (
            <p>
              Recorded at v{version} as{" "}
              {statusLabels[r.recorded_status].toLowerCase()}.
            </p>
          )}
          {r.verified_proposition && <p>{r.verified_proposition}</p>}
          {r.detail && <p>{r.detail}</p>}
          <small className="block break-all">
            Analysis {r.analysis_id}
            {r.scenario_id && " · Scenario " + r.scenario_id}
          </small>
          {r.subject_id && r.certificate_type === "access" && (
            <Link
              className="source-link"
              href={
                href("/graph", { run: r.analysis_id }) +
                "#proof-" +
                r.subject_id
              }
            >
              View spatial proof
            </Link>
          )}
          <small className="block break-all">
            Verification {r.verification_id} · {r.execution_ms.toFixed(2)} ms
          </small>
          {r.theorem_ids.map((id) => (
            <code className="block break-all" key={id}>
              {id}
            </code>
          ))}
          {r.assumptions.length > 0 && (
            <details>
              <summary>Assumptions ({r.assumptions.length})</summary>
              <ul>
                {r.assumptions.map((v) => (
                  <li key={v}>{v}</li>
                ))}
              </ul>
            </details>
          )}
          {r.unsupported_constraints.map((v) => (
            <p key={v}>{v}</p>
          ))}
          {r.evidence_ids.length > 0 && (
            <details>
              <summary>Source evidence ({r.evidence_ids.length})</summary>
              <ul>
                {r.evidence_ids.map((id) => {
                  const evidence = snapshot.evidence.find(
                    (e) => e.evidence_id === id,
                  );
                  const artifact = snapshot.artifacts.find(
                    (a) => a.artifact_id === evidence?.artifact_id,
                  );
                  return (
                    <li key={id}>
                      <Link
                        className="source-link"
                        href={href("/evidence", { ref: id })}
                      >
                        {artifact?.file_name ?? id}{" "}
                        {evidence && "· " + evidence.source_kind}
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </details>
          )}
          <Certificate root={root} result={r} />
          <p className="muted">
            Engineering interventions require human approval.
          </p>
        </article>
      ))}
      {query.hasNextPage && (
        <Button
          disabled={query.isFetchingNextPage}
          onClick={() => void query.fetchNextPage()}
        >
          Load more records
        </Button>
      )}
    </section>
  );
}
