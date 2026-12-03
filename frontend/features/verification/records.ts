import { z } from "zod";

export const statusLabels = {
  FORMALLY_VERIFIED: "Mathematically verified",
  CERTIFICATE_REJECTED: "Certificate rejected",
  UNSUPPORTED: "Unsupported constraints",
  INCONCLUSIVE: "Inconclusive",
  VERIFIER_UNAVAILABLE: "Verifier unavailable",
  STALE: "Historical result",
} as const;

const status = z.enum(Object.keys(statusLabels) as [keyof typeof statusLabels]);
const digest = z.string().regex(/^[0-9a-f]{64}$/);
const scope = {
  project_id: z.uuid(),
  world_version: z.int().nonnegative(),
  analysis_id: z.uuid(),
  scenario_id: z.uuid().nullable(),
  certificate_type: z.string(),
  input_digest: digest,
  certificate_digest: digest,
};
const record = z.object({
  ...scope,
  verification_id: z.uuid(),
  status,
  recorded_status: status.optional(),
  verified_proposition: z.string().nullish(),
  detail: z.string().nullish(),
  subject_id: z.uuid().nullish(),
  assumptions: z.array(z.string()),
  unsupported_constraints: z.array(z.string()),
  evidence_ids: z.array(z.uuid()),
  theorem_ids: z.array(z.string()),
  execution_ms: z.number().nonnegative(),
  human_approval_required: z.literal(true),
});
export const resultList = z.object({
  items: z.array(record),
  next_offset: z.int().nonnegative().nullish(),
});
export type FormalRecord = z.infer<typeof record>;
export type ResultPage = z.infer<typeof resultList>;

const envelope = z.object({
  ...scope,
  spec_version: z.string(),
  claimed_result: z.unknown(),
  instance: z.record(z.string(), z.unknown()),
  certificate: z.unknown(),
});

export function inspectEnvelope(raw: string, expected: FormalRecord) {
  const cert = envelope.parse(JSON.parse(raw));
  for (const key of Object.keys(scope) as (keyof typeof scope)[]) {
    if (cert[key] !== expected[key])
      throw new Error(
        "The certificate scope or digest differs from this result.",
      );
  }
  return cert;
}

export function displayCertificate(raw: string) {
  // Quote large integer tokens for the preview so a JavaScript Number cannot round a timestamp.
  const tokens = /"(?:\\.|[^"\\])*"|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/g;
  const exact = raw.replace(tokens, (token) =>
    /^-?\d+$/.test(token) && !Number.isSafeInteger(Number(token))
      ? JSON.stringify(token)
      : token,
  );
  const value = envelope.parse(JSON.parse(exact));
  return {
    constraints: JSON.stringify(value.instance, null, 2),
    witness: JSON.stringify(value.certificate, null, 2),
  };
}
