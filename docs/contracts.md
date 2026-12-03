# PASSAGE contracts v1.0

The Pydantic models under `backend/passage/contracts/` are the source. [JSON Schema](../backend/passage/contracts/schemas/v1.0.json) contains Draft 2020-12 `$defs` keyed by model name. [TypeScript types](../frontend/lib/api/generated.ts) are derived from the validation schemas. Application responses serialize fields with defaults, and the browser validates the project and health payloads with Zod. [Golden JSON](../backend/tests/fixtures/contracts-v1.json) exercises the initial payload shapes.

| Module | Contracts |
| --- | --- |
| `common` | Schema version, UUID project scope, monotonic world version, timezone-aware times, validity intervals, evidence-quality confidence, health and safe errors |
| `world`, `snapshot` | Project metadata, canonical entities and aliases, typed facts and edges, events, version manifest, snapshot and analysis scope |
| `evidence` | Immutable source/derived artifact metadata, SHA-256 and typed locators for text, rows, pages, entity/IFC, photo regions and time |
| `geometry` | IFC import, mesh manifest, footprints/holes, project and render transforms, poses, equipment envelopes, calibrated capture proposals and motion outcomes |
| `schedule` | Construction activity durations and calendars, purchase lines, ETA versus delivered events and explicit planned geometry changes |
| `analysis` | Graph projections, feasible intervals, discovery and proofs, constraint findings, impact, hypothetical scenarios, recovery ranking and analysis bundles |
| `jobs`, `mcp` | Durable job lifecycle, MCP lookup result and typed request shapes for planned tools |

## Semantics

- Use UUIDs for transport identifiers and an explicit `project_id` for project scope. Preserve external tags as aliases. IDs in Section 10's illustrative JSON remain human labels in the fixture.
- `world_version` is an integer. A metadata-only project starts at 0. A snapshot pins its project and geometry version, and references historical records only when those records belong to the project and apply at that version. Record effective and recording times separately. Normalize aware datetimes to UTC and display them with the project's IANA timezone.
- Use metres, seconds and radians for computation. Geometry is project-local, right-handed and Z-up. The viewer maps `(x,y,z)` to `(x,z,-y)`. Footprint rings may include holes. The IFC importer will validate polygon geometry, populate original placements and preserve available GlobalIds.
- `layer` represents baseline, planned, observed, inferred or hypothetical state. Fact status distinguishes recorded inputs, observations, extracted candidates, inferred relationships and approved human-reviewed facts. Actionable outputs carry evidence, confidence, limits and review information.
- Confidence is heuristic evidence quality, with `calibrated_probability: false`. Components and basis support the later rubric. Verified modeled motion requires evidence and a trajectory or blocker coverage. `NO_PATH_FOUND` is the bounded search outcome and keeps its own status. A verified spatial proof requires before/after modeled checks, a trace, blockers and alternative coverage. Non-spatial verified proofs require a computation trace.
- `PRECEDES` points from predecessor to successor. `REQUIRES` points from consumer to prerequisite. Normalize relevant edges for impact traversal. A hypothesis remains separate from authoritative state and returns human approval requirements.
- The API and MCP return the v1.0 error envelope. REST supplies status codes and request identifiers. Validation details include field paths and codes. REST job operations return typed `JobStatus` records, and MCP tools return the documented result or an `ErrorResponse`. The Python intelligence interfaces run directly on their typed inputs.

## Platform persistence and live API

- Project metadata uses `project_id` on the wire and `id` in PostgreSQL. `GET /api/v1/projects` adds bounded offset pagination for the shell.
- Geometry carries an explicit `geometry_version_id` alongside `model_id`. Normalized metre fields and original transforms have named fields instead of an implicit unit context. File paths in internal IFC and capture inputs are assembled by the application, with public MCP requests using artifact IDs.
- Alembic preserves the initial project table and adds snapshots, events, artifact metadata, memberships, jobs, and indexed result and evidence records. Atlas amendment sources become a new version through the import job.
- The starter fixture expresses the revised date as a full local-day interval because the synthetic source supplies no arrival hour. The Atlas move-in and closure have independent activity records.
- Confirm schema changes together, keep fixtures in the same PR, rerun exports and test both consumers before merging.

## Intelligence implementation additions for joint review

All additions retain schema version 1.0. Legacy inputs still validate. Missing planning coverage, a source reference or a vertical limit yields an inconclusive check. Run the schema exporter and both consumers' golden tests before merging.

- IFC input accepts an explicitly declared complete storey and GlobalId bindings. The result includes SI triangle meshes and per-element planning roles. An element can have several footprint components after a real IFC void operation. Its render node belongs to the first component. The GLB uses Y-up vertices and canonical UUID node extras. The manifest placement matrix retains the IFC placement in the native source unit; `model_to_world` scales the source coordinates and subtracts the local origin.
- Snapshot movements identify the activity, equipment, floor, poses, sourced height limit and search configuration. Motion input includes resolved evidence references. Motion output identifies the equipment and effective time. Proof snapshots can carry the actual checked trajectory inline instead of a persisted trace artifact. Application services allocate artifact IDs only after storing bytes.
- A complete model declaration asserts coverage for the selected floor in this project. It requires an affirmative provider declaration and a successful supported import. The planner uses full-floor cut certificates or an explicit violated endpoint or height constraint for modeled blocking. A timeout returns `INCONCLUSIVE`. Exhausting the finite lattice returns `NO_PATH_FOUND`.
- The capture contract accepts a known, centred obstacle tag and 4+ reference markers. The returned proposal includes its original photo digest, maximum held-out residual and overlay pixel coordinates. A whole-artifact locator supports a recapture request when an image has no reliable region. Approval belongs to the application.
- `AnalysisBundle` can contain finding records, proposed relationships, proofs and complete impact output alongside their IDs. Schedule results return explicit start/finish instants for zero-duration milestones. Functional reachability and scheduled delay have separate fields. Recovery accepts source-backed permitted action windows. Supported changes use `UPDATE_ETA {expected_at}` and `RESCHEDULE_ACTIVITY {start}` with aware ISO dates. The current ranked objective is `["project_finish","schedule_disruption"]`.
- The live UI requests the published snapshot for a pinned version. It reads the GLB named in that version and verifies its original artifact digest. Live PNG/JPEG observation submissions produce reviewable proposals. Hypothetical scenario evaluation returns a durable job. The synthetic replay is selected explicitly and never replaces a failed live response.

The live review endpoint accepts `ReviewDecisionRequest` with a target ID, type, decision, reason and expected world version. After writing the event, the service returns `ReviewDecisionResult` with the confirmed decision, new version and event ID. Local replay inspection does not publish a review.

## MCP tool results

Each tool returns a typed result or an `ErrorResponse`. The SDK may put a union result under `structuredContent.result`. The `scripts/mcp_smoke.py` client handles both forms.

| Tool | Result |
| --- | --- |
| `build_twin`, `get_job_status` | `JobStatus` with an operation and persisted result reference |
| `query_twin_at_time` | `ProjectSnapshot` |
| `update_observation` | `JobStatus`, with an `ObservationProposal` available when ready |
| `assess_move_in` | `MotionPlanningResult` |
| `find_access_windows` | `AccessWindowResult` |
| `discover_dependencies` | `DependencyDiscoveryResult` |
| `detect_anomalies` | `ConstraintCheckResult` |
| `trace_root_cause` | `RootCauseTrace` |
| `analyze_impact` | `ImpactAnalysisResult` |
| `simulate_change` | `ScenarioEvaluation` |
| `optimize_recovery` | `RecoveryResult` |
| `get_evidence` | `EvidenceLookup` |

### Formal verification references

Analysis and recovery responses can carry a `verification_ids` list. Earlier v1.0 records default to an empty list. Each ID resolves through the project-scoped verification API to a result and the original `passage.formal/1` envelope. Computational finding status, theorem status and human review are independent fields. [Protocol, status definitions and replay](formal-verification.md)
