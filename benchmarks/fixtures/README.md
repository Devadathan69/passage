# Benchmark fixtures

`gates.json` contains the team-authored gate dimensions for the analytical comparison. Keep blind cases and answer keys outside Git until predictions are fixed.

An independent reviewer creates an input JSON array. Each item has a unique `case_id`, a `kind` and an `input` object that validates against the corresponding version 1.0 contract. Supported kinds are `move` (MotionPlanningInput), `windows` (AccessWindowInput), `dependencies` (DependencyDiscoveryInput), `impact` (ImpactAnalysisInput) and `recovery` (RecoveryInput).

1. Derive and date the expected outcomes independently. Keep the answer key with the reviewer. Record the SHA-256 of the exact input file.
2. Run `python -m benchmarks.blind predict var/inputs.json var/predictions.json` with the preregistered software revision. Give the reviewer the saved predictions before disclosing the expected outcomes.
3. The reviewer runs `python -m benchmarks.blind score var/predictions.json var/answer-key.json`. Scoring requires the original input hash, the complete set of case IDs, and exact matches for every nominated value. A mismatch exits nonzero.

The key format is `{"input_sha256":"<64 lowercase hex characters>","expected":{"case-01":{"status":"BLOCKED_IN_MODEL"}}}`. A reviewer may also specify blocker IDs, UTC access windows, proposed edge endpoints, per-activity finish timestamps or candidate status and rank, according to the case kind. Keys and predictions are never passed to an engine. Record the provenance of the cases and label developer-authored checks separately in [evaluation](../../docs/evaluation.md).
