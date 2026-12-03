# Formal verification in PASSAGE

A live analysis or recovery evaluation stores certificates for individual mathematical claims. For example, the Atlas worker computes a hypothetical equipment move, obtains the branch's access interval and proposes start and finish times. A separate compiled Lean program checks the assignment against the complete encoded activity list. A planner can open the result in the twin, inspect the assumptions, download the certificate, and replay it. Engineering interventions still require human approval.

## What the theorems establish

| Certificate | Lean theorem in namespace `Passage` | Meaning of acceptance |
| --- | --- | --- |
| `schedule` | `scheduleChecker_sound` | Every required activity has exactly one assignment. Every duration, release, fixed time, deadline, access interval and directed precedence in the instance is satisfied. |
| `infeasibility` | `infeasibilityChecker_sound` | No integer start-time assignment satisfies this well-formed instance. The witness identifies an activity with incompatible bounds, a chain that propagates a lower bound past an upper bound, or a cycle of positive total duration and lag. |
| `dependency` | `dependencyChecker_sound` | Each hop in this particular directed path exists. In every satisfying schedule its endpoint start is at least the origin start plus the path's accumulated durations and lags. |
| `reachable` | `reachableChecker_sound` | The witness paths start at the given origin, and their endpoints are exactly the reachable activities, including the origin. Membership, closure under every outgoing edge, and induction establish completeness. |
| `access` | `accessChecker_sound` | Under the supplied access-window and construction-time bounds the move must finish by the closure activity's start. The adapter removes the proposed precedence from the proof instance. A later permitted access window can invalidate this certificate. |
| `recovery` | `recoveryChecker_sound` | A supplied assignment satisfies the hypothetical branch's schedule, including modeled movement windows and source-backed permissions for intervention dates. |

The program evaluates finite, decidable checks. For schedules, Lean proves the normalized bound checks equivalent to a specification of activity times and proves that acceptance yields a model. For contradictions and graph paths the checker constructs evidence from actual graph edges. A path induction derives its timing inequality. A positive-weight cycle would imply a start strictly precedes itself. A zero-weight cycle alone permits equal starts. The certificate need only furnish a sufficient contradiction. Failure to find one leaves feasibility open. [Lean definitions and proofs](../verification/Passage)

The separate library theorem `clearanceChecker_sound` proves strict coordinate separation of two static, closed, axis-aligned integer rectangles by more than a specified margin. It is a research example. Runtime geometry, mesh import, rotations, swept paths and route discovery continue to use PASSAGE's computational engines. [Rectangle theorem](../verification/Passage/Clearance.lean)

## Scheduling and geometry assumptions

- All starts and finishes are signed integer microseconds since the Unix epoch, normalized to UTC. The bridge converts existing second-valued durations and lags through their decimal representations. It reports unsupported precision when they do not have an exact microsecond representation. Durations and lags are nonnegative. A zero-duration activity is a point.
- The `CONTINUOUS_DAY` model uses the planned start, or the baseline start when a plan is absent, as a release alongside the activity and equipment bounds. An actual delivery takes priority over an estimate. A day-only ETA uses the interval end. Fixed starts, fixed finishes, geometry event dates and latest finishes remain hard requirements.
- A movement must fit entirely inside a single modeled access window. Equality at the opening or closing boundary is allowed. For a positive-duration move this corresponds to occupying the route over `[start, finish)`. A null window list leaves access unrestricted. An empty list allows no start. Adjacent windows remain separate alternatives.
- The scheduling projection retains supported `PRECEDES` and `REQUIRES` relationships. A source precedes its target for `PRECEDES`. The target prerequisite precedes its source dependent for `REQUIRES`. Parallel activity edges retain their lags. Containment, observation and source links do not propagate schedule constraints. Reachability indicates a possible route of propagation. Actual projected delay depends on the dates and slack.
- For an access implication, the geometry engine supplies the closure time and the premise that modeled access is unavailable after closure. The instance records the resulting outer bound on possible access. For a feasibility witness, the adapter checks the proposed move in the branch geometry and supplies its continuous state interval. Unresolved movement evidence yields an inconclusive result. A physical route, completeness of an IFC, and a supplier assertion each remain physical-world assumptions.
- Recovery uses a copy of the parent snapshot. The application matches human dependency decisions against each branch’s geometric proof basis. A matching rejection excludes that edge from the branch schedule and its certificate. Standalone Python callers verifying snapshots with dependency review events must supply the reviewed projection. A missing projection yields an inconclusive outcome. Candidates already marked unresolved retain their reason and skip further geometry work. A permitted intervention is represented by a zero-duration activity fixed at the proposed UTC instant, constrained to the union of the matching permission windows and linked to the affected schedule. Permission endpoints are inclusive. The source digest also binds the proposed changes, allowed actions and permission records. The theorem establishes feasibility of that one assignment. Rankings, optimality, resources, calendars with shifts and unrestricted conditional relationships are outside the specification.

## Protocol and trust boundary

`passage.formal/1` envelopes contain the project ID, world version, analysis ID, optional scenario and subject IDs, certificate type, instance, type-specific claim, witness, assumptions, evidence IDs, unsupported constraints, and digests. The normalized instance has `activities` and `edges`. Each activity supplies its duration and lists of releases, fixed starts, fixed finishes, deadlines and optional windows. Certificates carry assignments, a path, an origin with paths, or a pair of movement and closure IDs. [Python protocol](../backend/passage/intelligence/verification/protocol.py) · [Wire types](../backend/passage/intelligence/verification/wire.py)

The input digest is SHA-256 over the UTF-8 JSON basis, including scope, source digest, constraints, claim and evidence. The basis excludes the witness and both digest fields. Canonical encoding uses sorted object keys, compact separators, unescaped Unicode and no non-finite numbers. Array order is significant. The certificate digest hashes the canonical object containing `input_digest` and `certificate`. Replay takes both expected digests from the separately retrieved result. These digests provide integrity and binding. The authenticated project service supplies provenance and authorization.

Only the fixed installed or repository-built executable receives the mathematical instance, witness and kind on stdin. It accepts a restricted JSON grammar and checks fields, node IDs, edge directions and integer domains. The bridge validates the scope and hashes, applies a 1 MiB wire budget, and uses Linux `prlimit` for CPU, 512 MiB address space, bounded output and disabled core dumps. The wall-time limit is five seconds. The response must match the expected schema, toolchain version, verifier version and theorem. There is no endpoint for compiling user code.

| Result status | Interpretation |
| --- | --- |
| `FORMALLY_VERIFIED` | The compiled checker accepted this witness for the encoded instance. The result includes the proposition and theorem ID. |
| `CERTIFICATE_REJECTED` | Scope, integrity, schema or witness verification failed. Other witnesses for a claim may still succeed. |
| `UNSUPPORTED` | A specification version or a required semantic feature falls outside the checker. |
| `INCONCLUSIVE` | The available computation could not supply a suitable witness, or a verification budget was exhausted. |
| `VERIFIER_UNAVAILABLE` | The executable, resource limiter or expected verifier response was unavailable. Ordinary computational findings remain available. |
| `STALE` | The record belongs to an earlier world version, or the supplied trusted input digest has changed. Historical reads retain the original recorded status and evidence. |

The trusted computing base includes the Lean kernel and its standard foundations, the Lean compiler/runtime executing the extracted checker, the wire parsers, the source-to-instance Python translation, digest and process adapter, and authenticated storage. The candidate scheduler, graph search and recovery ranking supply witnesses. Their success flags alone cannot establish a theorem. Physical measurements, extracted dates and completeness of modeled constraints remain assumptions. The seven audited theorems depend only on `propext` and `Quot.sound`. [Lean reference](https://lean-lang.org/doc/reference/4.19.0/) · [Pinned release](https://github.com/leanprover/lean4/releases/tag/v4.19.0)

## Persistence and access

The application stores the original normalized envelope and immutable verification outcome under the same project and world version as the originating job, using the existing PostgreSQL versioned records table. Analysis and recovery results have an additive `verification_ids` list. Legacy records deserialize with an empty list. Verifier outages can be replayed and recorded as a separate outcome. Advancing the project version conservatively marks earlier results historical, including changes unrelated to a particular theorem.

Use the authenticated project prefix `/api/v1/projects/{project_id}` for the following REST routes.

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/verifications?world_version=N&offset=0&limit=100` | List outcomes and follow `next_offset`. |
| GET | `/verifications/{verification_id}` | Read the scoped result and recorded status. |
| GET | `/verifications/{verification_id}/certificate` | Download the original JSON envelope. |
| POST | `/verifications/{verification_id}/replay?world_version=N` | Recheck the recorded witness. Historical records keep their historical status. |

MCP provides `get_verification_result`, `get_formal_certificate`, `verify_schedule`, `verify_infeasibility`, `verify_dependency` and `verify_recovery_plan`. Each takes a `request` with `project_id`, `world_version` and `verification_id`. The verification tools replay an authorized stored witness. Investigations also receive the recorded theorem, status, assumptions and evidence scope with the selected analysis or recovery result.

In a **live project**, Twin, Timeline, Dependencies, Findings and Recovery have a formal verification panel. Select a world version or load a persisted run. Expand the claim to inspect constraints and the exact witness, follow source evidence, or download the envelope. The bundled offline replay predates stored certificates and does not contact the verifier.

## Build and reproduce

From a Linux checkout, install the backend development lock as described in the root README. The build script verifies the downloaded official archive against a pinned SHA-256 checksum. An existing Lean 4.19.0 toolchain on PATH also works.

```bash
infra/install-lean.sh verification/lean-toolchain "$PWD/var/lean"
export PATH="$PWD/var/lean/bin:$PATH" PYTHONPATH="$PWD/backend"
source backend/.venv/bin/activate
python scripts/check_lean.py
python -m benchmarks.formal_verification --output var/formal-benchmark.json --demo var/formal-demo
python -m pytest backend/tests/intelligence/test_formal_adapter.py
```

The demonstration generates accepted and deliberately damaged recovery JSON files for the original and revised Atlas scenarios. The altered assignment changes one finish by one microsecond and has fresh matching digests. Lean rejects the mathematics after integrity validation passes. To inspect the decisions for the revised world, run:

```bash
for result in var/formal-demo/Atlas.v1.*.result.json; do
  jq '{status,scenario_id,theorem_ids,detail}' "$result"
done
```

For an independent replay of a downloaded file, obtain scope and both digests from its **saved verification result**. The command exits successfully only when the checker accepts the witness. For a non-scenario claim, omit the scenario argument.

```bash
python scripts/replay_certificate.py certificate.json \
  --project "$PROJECT_ID" --version "$WORLD_VERSION" --analysis "$ANALYSIS_ID" \
  --scenario "$SCENARIO_ID" --input-digest "$INPUT_DIGEST" --certificate-digest "$CERTIFICATE_DIGEST"
```

Compose builds the version-pinned checker in a separate stage for Linux AMD64 or ARM64. The shared API, worker and MCP image contains the executable and Linux resource limiter. Production processes run as the existing unprivileged service user. Start with `docker compose up --build -d --wait`, run the live Atlas seed, submit and verify commands, then check the stored result over the independent MCP client. On other desktop operating systems use Compose for the resource-limited adapter. [Live Atlas instructions](../README.md#run-the-live-atlas-workflow)

```bash
python scripts/mcp_smoke.py "$project_id" --job-id "$job_id" \
  --url http://127.0.0.1:8001/mcp --require-formal
```

## Evaluation

The checked-in Linux AMD64 run matched all 64 expected decisions across six protocol certificate kinds. Lean accepted 33 and rejected 31. The cases include six expected positive claims in each of two actual Atlas fixture versions, two re-sealed corrupt recovery witnesses, a separately authored pump-house installation and 36 seeded two-activity cases checked against exhaustive finite enumeration. The pump-house and randomized cases are synthetic test inputs. Separate tests exercise swapped project IDs, stale versions, changed inputs, unsupported semantics, partial output, timeouts, PostgreSQL persistence and authorization.

The machine-readable report includes per-case envelope size and adapter latency. The Atlas timing starts after IFC import and separates Python reasoning from normalization and verification. It excludes database I/O, network and frontend rendering. Timing depends on the machine and workload. CI rebuilds the verifier, audits proofs, reruns the benchmark and exercises the authenticated HTTP workflow. [Observed benchmark results](../benchmarks/baselines/formal-verification.json)
