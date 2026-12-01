"use client";

import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Camera, Upload } from "lucide-react";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { api, ApiError, request } from "@/lib/api/client";
import { useProjectSelection } from "@/lib/project-selection";
import { JobProgress } from "@/features/scenarios/live-actions";
import type { ReviewDecisionRequest } from "@/lib/api/generated";

const point = z.tuple([z.number(), z.number()]);
const proposalSchema = z.object({
  schema_version: z.literal("1.0"),
  project_id: z.uuid(),
  world_version: z.number().int(),
  observation_id: z.uuid(),
  artifact_id: z.uuid(),
  source_sha256: z
    .string()
    .regex(/^[a-f0-9]{64}$/)
    .nullish(),
  observed_at: z.string(),
  footprint: z.array(point).nullable(),
  image_footprint_px: z.array(point),
  review_status: z.string(),
  reprojection_error_px: z.number().nullable(),
  limitations: z.array(z.string()),
  evidence: z.array(z.object({ artifact_id: z.uuid() })),
});
const jobSchema = z.object({
  project_id: z.uuid(),
  world_version: z.number().int(),
  job_id: z.uuid(),
  status: z.string(),
});
const artifactSchema = z.object({
  artifact_id: z.uuid(),
  project_id: z.uuid(),
  world_version: z.number().int(),
  sha256: z.string(),
});
const reviewReceipt = z.object({
  schema_version: z.literal("1.0"),
  project_id: z.uuid(),
  world_version: z.number().int(),
  target_id: z.uuid(),
  decision: z.enum(["APPROVED", "REJECTED"]),
  event_id: z.uuid(),
});
type Proposal = z.infer<typeof proposalSchema>;
async function digest(file: File) {
  const bytes = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return [...new Uint8Array(bytes)]
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}
function message(error: unknown) {
  if (error instanceof ApiError && error.status === 501)
    return "The connected platform has reserved this operation. No observation was committed.";
  if (error instanceof ApiError && [401, 403].includes(error.status))
    return "Project access is restricted.";
  return error instanceof Error ? error.message : "Capture request failed.";
}

export function CapturePanel() {
  return (
    <Suspense fallback={<p role="status">Opening capture workspace.</p>}>
      <CaptureForm />
    </Suspense>
  );
}
function CaptureForm() {
  const params = useSearchParams();
  const current = useProjectSelection((s) => s.id);
  const selected = params.has("example")
    ? null
    : (params.get("project") ?? current);
  const [image, setImage] = useState<File | null>(null),
    [url, setUrl] = useState(""),
    [size, setSize] = useState([0, 0]);
  const [proposal, setProposal] = useState<Proposal | null>(null),
    [status, setStatus] = useState(""),
    [busy, setBusy] = useState(false);
  const [observed, setObserved] = useState(""),
    [confirmed, setConfirmed] = useState(false);
  const [live, setLive] = useState(false),
    [reason, setReason] = useState(""),
    [job, setJob] = useState("");
  useEffect(
    () => () => {
      if (url) URL.revokeObjectURL(url);
    },
    [url],
  );
  function select(file?: File) {
    setLive(false);
    setReason("");
    setJob("");
    setImage(null);
    setUrl("");
    setSize([0, 0]);
    setProposal(null);
    setConfirmed(false);
    if (
      file &&
      (file.size > 24 * 1024 * 1024 ||
        !["image/png", "image/jpeg"].includes(file.type))
    ) {
      setStatus("Choose a PNG or JPEG of 24 MiB or less.");
      return;
    }
    setImage(file ?? null);
    setUrl(file ? URL.createObjectURL(file) : "");
    setStatus("");
  }
  async function loadLocal(file: File) {
    setLive(false);
    setReason("");
    setJob("");
    setBusy(true);
    setProposal(null);
    try {
      if (file.size > 1024 * 1024)
        throw new Error("Proposal exceeds the supported size.");
      const raw = JSON.parse(await file.text());
      const p = proposalSchema.parse(raw);
      if (!image) throw new Error("Choose the original image first.");
      if (!p.source_sha256 || (await digest(image)) !== p.source_sha256)
        throw new Error(
          "Choose the original photo matching the proposal checksum.",
        );
      setProposal(p);
      setStatus("Local proposal loaded for inspection.");
    } catch (error) {
      setStatus(message(error));
    } finally {
      setBusy(false);
    }
  }
  async function submit() {
    if (!image || !selected || !observed || !confirmed) return;
    setBusy(true);
    setStatus("");
    setLive(false);
    setProposal(null);
    setJob("");
    try {
      const project = await api.project(selected);
      const root = "/api/v1/projects/" + encodeURIComponent(selected);
      const form = new FormData();
      form.append("file", image);
      form.append("kind", "PHOTO");
      const artifact = await request(
        root + "/artifacts",
        artifactSchema,
        undefined,
        { method: "POST", body: form },
      );
      if (
        artifact.project_id !== selected ||
        artifact.sha256 !== (await digest(image))
      )
        throw new Error("Uploaded photo identity differs.");
      const result = await request(
        root + "/observations",
        z.union([proposalSchema, jobSchema]),
        undefined,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            artifact_id: artifact.artifact_id,
            observed_at: new Date(observed).toISOString(),
            expected_version: project.world_version,
          }),
        },
      );
      if (
        result.project_id !== selected ||
        result.world_version !== project.world_version
      )
        throw new Error(
          "The returned observation uses a different project version.",
        );
      if ("job_id" in result) {
        setJob(result.job_id);
        setStatus("Capture job " + result.job_id + " · " + result.status);
        return;
      }
      if (
        result.artifact_id !== artifact.artifact_id ||
        result.source_sha256 !== artifact.sha256
      )
        throw new Error("The proposal belongs to a different photo.");
      setProposal(result);
      setLive(true);
      setStatus("Proposal ready for review.");
    } catch (error) {
      setStatus(message(error));
    } finally {
      setBusy(false);
    }
  }
  async function review(decision: "APPROVED" | "REJECTED") {
    if (
      !live ||
      !proposal ||
      proposal.project_id !== selected ||
      !reason.trim() ||
      busy
    )
      return;
    setBusy(true);
    try {
      const body: ReviewDecisionRequest = {
        schema_version: "1.0",
        target_id: proposal.observation_id,
        target_type: "OBSERVATION",
        expected_version: proposal.world_version,
        decision,
        reason: reason.trim(),
      };
      const receipt = await request(
        "/api/v1/projects/" + encodeURIComponent(selected) + "/reviews",
        reviewReceipt,
        undefined,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
      );
      if (
        receipt.project_id !== selected ||
        receipt.target_id !== body.target_id ||
        receipt.decision !== decision ||
        receipt.world_version <= body.expected_version
      )
        throw new Error(
          "The review receipt does not match this decision and version.",
        );
      setLive(false);
      setStatus(
        "Review recorded at world version " +
          receipt.world_version +
          ". Event " +
          receipt.event_id +
          ".",
      );
    } catch (error) {
      setStatus(message(error));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="panel space-y-3">
      <h2>
        <Camera size={18} /> Calibrated tabletop capture
      </h2>
      <p>
        Keep all four reference tags and the movable obstacle tag visible. Use
        the original photo to inspect the measured outline.
      </p>
      <div className="flex flex-wrap gap-3">
        <label className="label">
          Take a photo
          <input
            type="file"
            accept="image/jpeg,image/png"
            capture="environment"
            disabled={busy}
            onChange={(e) => select(e.target.files?.[0])}
          />
        </label>
        <label className="label">
          Choose from device
          <input
            type="file"
            accept="image/jpeg,image/png"
            disabled={busy}
            onChange={(e) => select(e.target.files?.[0])}
          />
        </label>
      </div>
      {url && (
        <div className="relative inline-block max-w-full">
          {/* The object URL remains in this browser until the operator explicitly submits. */}
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={url}
            alt="Captured tabletop for review"
            className="block max-h-96 max-w-full"
            onLoad={(e) =>
              setSize([
                e.currentTarget.naturalWidth,
                e.currentTarget.naturalHeight,
              ])
            }
          />
          {!!size[0] && proposal && proposal.image_footprint_px.length > 0 && (
            <svg
              aria-label="Measured footprint overlay"
              className="absolute inset-0 h-full w-full"
              viewBox={`0 0 ${size[0]} ${size[1]}`}
            >
              <polygon
                points={proposal.image_footprint_px
                  .map((p) => p.join(","))
                  .join(" ")}
                fill="#63dfc844"
                stroke="#6ff3d7"
                strokeWidth={Math.max(size[0] / 220, 2)}
              />
            </svg>
          )}
        </div>
      )}
      <label className="label">
        Inspect a local calibration result
        <input
          type="file"
          accept=".json"
          disabled={!image || busy}
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) void loadLocal(f);
          }}
        />
      </label>
      {proposal && (
        <article>
          <h3>
            {proposal.footprint
              ? "Proposed obstacle footprint"
              : "Recapture required"}
          </h3>
          <p>
            Maximum held-out residual:{" "}
            {proposal.reprojection_error_px === null
              ? "Unavailable"
              : proposal.reprojection_error_px.toFixed(2) + " px"}
          </p>
          <p>{proposal.limitations.join(" ")}</p>
          {live &&
            selected === proposal.project_id &&
            proposal.review_status === "REVIEW_REQUIRED" && (
              <div className="space-y-2">
                <label className="label">
                  Review reason for world v{proposal.world_version}
                  <input
                    value={reason}
                    maxLength={2000}
                    onChange={(e) => setReason(e.target.value)}
                  />
                </label>
                <div className="flex flex-wrap gap-2">
                  <Button
                    disabled={busy || !reason.trim() || !proposal.footprint}
                    onClick={() => void review("APPROVED")}
                  >
                    Approve footprint
                  </Button>
                  <Button
                    disabled={busy || !reason.trim()}
                    onClick={() => void review("REJECTED")}
                  >
                    Reject proposal
                  </Button>
                </div>
              </div>
            )}
        </article>
      )}
      <div className="border-t border-border pt-3">
        <label className="label">
          Local capture time
          <input
            type="datetime-local"
            value={observed}
            onChange={(e) => setObserved(e.target.value)}
          />
        </label>
        <label className="my-3 flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={confirmed}
            onChange={(e) => setConfirmed(e.target.checked)}
          />
          I checked that the photo contains only the model.
        </label>
        <Button
          disabled={!image || !selected || !observed || !confirmed || busy}
          onClick={() => void submit()}
        >
          <Upload size={15} />
          {busy ? "Processing…" : "Submit to selected project"}
        </Button>
        {selected && <p className="muted">Live project {selected}</p>}
        {!selected && (
          <p className="muted">
            Select a live project on the overview to submit a capture.
          </p>
        )}
      </div>
      <p role="status" aria-live="polite">
        {status}
      </p>
      {job && selected && <JobProgress project={selected} id={job} />}
    </section>
  );
}
