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
- The API and MCP return the v1.0 error envelope. REST supplies status codes and request identifiers; validation details include field paths and codes. Planned REST operations return 501, and planned MCP tools return `NOT_IMPLEMENTED`. The intelligence interfaces raise `EngineNotImplemented`. All stay discoverable in their respective interface registries.

## Phase 0 decisions for joint review

- Project metadata uses `project_id` on the wire and `id` in PostgreSQL. `GET /api/v1/projects` adds bounded offset pagination for the shell.
- Geometry carries an explicit `geometry_version_id` alongside `model_id`. Normalized metre fields and original transforms have named fields instead of an implicit unit context. File paths in internal IFC and capture inputs are assembled by the application, with public MCP requests using artifact IDs.
- The initial Alembic revision covers project metadata. Other persistent records are represented by contracts awaiting their platform migrations. Atlas amendment sources remain incoming inputs until ingestion writes a new world version.
- The starter fixture expresses the revised date as a full local-day interval because the synthetic source supplies no arrival hour. The Atlas move-in and closure have independent activity records.
- Confirm schema changes together, keep fixtures in the same PR, rerun exports and test both consumers before merging.

## MCP results for planned tools

The live Phase 0 output schema for each planned tool is `ErrorResponse`. Mathew will connect these result types through the application services.

| Tool | Planned result |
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
