import assert from "node:assert/strict";
import test from "node:test";
import {
  inspectEnvelope,
  resultList,
} from "../features/verification/records.ts";

const scope = {
  project_id: "db3ce2a6-1999-4da3-9d8a-f2f1d2af6664",
  analysis_id: "4bada60e-32eb-4451-ac49-e1690002c601",
  world_version: 3,
  scenario_id: null,
  certificate_type: "schedule",
  input_digest: "a".repeat(64),
  certificate_digest: "b".repeat(64),
};
const envelope = {
  ...scope,
  spec_version: "passage.formal/1",
  claimed_result: "schedule",
  instance: { activities: [], edges: [] },
  certificate: {},
};

test("certificate inspection verifies displayed scope and hashes before enabling download", () => {
  assert.deepEqual(
    inspectEnvelope(JSON.stringify(envelope), scope).instance,
    envelope.instance,
  );
  for (const change of [
    { project_id: scope.analysis_id },
    { world_version: 2 },
    { analysis_id: scope.project_id },
    { scenario_id: scope.analysis_id },
    { certificate_digest: "0".repeat(64) },
    { input_digest: "0".repeat(64) },
  ]) {
    assert.throws(() =>
      inspectEnvelope(JSON.stringify({ ...envelope, ...change }), scope),
    );
  }
});

test("a new or malformed server status cannot render as a verified result", () => {
  const record = {
    ...scope,
    verification_id: scope.analysis_id,
    status: "FORMALLY_VERIFIED",
    assumptions: [],
    evidence_ids: [],
    theorem_ids: [],
    unsupported_constraints: [],
    execution_ms: 2.1,
    human_approval_required: true,
  };
  assert.equal(resultList.safeParse({ items: [record] }).success, true);
  assert.equal(
    resultList.safeParse({ items: [{ ...record, status: "APPROVED" }] })
      .success,
    false,
  );
});

test("constraint and witness previews preserve integers outside JavaScript's safe range", async () => {
  const { displayCertificate } = await import("../features/verification/records.ts");
  const raw = JSON.stringify({ ...envelope, instance: {latest: "TICKS"}, certificate: {finish: "TICKS"} })
    .replaceAll('"TICKS"', "253402300799999999");
  const displayed = displayCertificate(raw);
  assert.match(displayed.constraints, /253402300799999999/);
  assert.match(displayed.witness, /253402300799999999/);
});
