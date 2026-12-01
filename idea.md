# PASSAGE — The Living Reasoning Twin

> **Construction intelligence that discovers hidden dependencies before they turn into physical failures.**
>
> **See the site. Understand the dependencies. Simulate tomorrow. Prevent the impossible.**

| Project metadata | Value |
| --- | --- |
| Project | PASSAGE — The Living Reasoning Twin |
| Competition | Kaya AI Grand Challenge — The Dawn of Superintelligence (Edition 2) |
| Track | Track 02 — Contextual Intelligence |
| Chosen problem | Predicting and preventing hidden physical, procurement, temporal and functional conflicts in mission-critical equipment installation |
| Division | Student division, assuming both members satisfy student eligibility |
| Team | Devadathan M R and Mathew Joseph (confirm official registration spelling and affiliations) |
| Primary domain | Data center construction and mission-critical MEP equipment logistics |
| Round 1 deadline | 6 December 2026, 11:45 PM IST |
| Document purpose | Standalone product brief, architecture specification, implementation scope, work split, and context for coding/design agents |
| Version | 1.0 — proposed implementation baseline, 1 December 2026 |

**Status:** This document describes the agreed project concept and a proposed engineering plan. It is not a claim that the product has already been implemented, benchmarked, commercially validated or connected to Kaya's private systems. All project examples and performance targets are illustrative until tested. Keep this document at the repository root as `idea.md`.

---

## 0. Instructions for anyone building PASSAGE

Read the complete document before modifying the repository. PASSAGE is a working agentic construction reasoning product, not a static digital twin, a generic chatbot, a scripted hackathon animation, or a set of disconnected AI wrappers.

The implementation must preserve the following principles:

1. **One world model, five interconnected views.** A single project identity, stable asset identifiers, typed relationships, temporal versions, and source evidence must connect physical geometry, procurement, scheduling, functional dependencies and observations.
2. **The core innovation is automatic, evidence-backed dependency discovery.** The 3D model is the interface and physical context; it is not the intelligence by itself.
3. **Use AI for perception, extraction, candidate matching, explanation and tool orchestration. Use deterministic computational engines for geometric feasibility, constraint validation, schedule propagation and recovery-plan verification.** An LLM may propose a hypothesis, never silently establish an engineering fact.
4. **Real inputs and real execution.** Import actual IFC geometry or a team-authored valid IFC model, parse documents and structured records, process a new observation, run the planning algorithms, store results, and expose them through an actual MCP server. A deliberately synthetic project dataset is valid; fake tool results are not.
5. **No hardcoded outcomes.** The demonstration must respond correctly to changed dimensions, dates, obstacles and schedules. No special-case `if asset == UPS_01 then blocked` logic.
6. **Evidence is mandatory.** Every actionable conclusion must link to source records, computed checks, input versions, limitations and a confidence score. Missing or conflicting data produces an explicit review state.
7. **Do not authorize engineering work.** PASSAGE provides planning and decision support. Movement, rigging, structural changes, commissioning, work release and procurement changes require qualified human approval.
8. **Prioritize a complete, tested vertical slice.** Do not implement the entire roadmap at the expense of the central end-to-end workflow. Preserve the core interfaces so the wider vision can be implemented later.
9. **Do not invent data, vendors, product specifications, achieved metrics, integrations or certifications.** Label synthetic fixtures and mock external systems clearly; document actual model identifiers and runtime cost.
10. **Respect team ownership.** Mathew owns backend platform infrastructure, data ingestion, persistence, agent/MCP interface integration and deployment. Devadathan owns product/frontend/3D, physical capture and the remaining backend intelligence engines. Both implement against shared versioned contracts, not separate incompatible stacks.

---

## 1. Executive summary

### 1.1 The idea

PASSAGE is an agentic, continuously evolving digital representation of a construction project. It joins the project's physical environment with procurement records, engineering documents, activity schedules, functional systems and fresh field evidence. It automatically discovers relationships that project teams may never have entered into the schedule, detects violations of those relationships, forecasts downstream consequences, and recommends verified recovery options.

The initial wedge is **spatial-temporal feasibility of mission-critical equipment move-in**. Even if a delivery arrives on time according to its purchase order, a wall, doorway, temporary storage area or another installation may have changed the physical route. PASSAGE identifies such future constraints before the equipment arrives, derives missing dependencies from geometry, and propagates the consequences through the broader project graph.

The larger vision is a reasoning layer for construction, not merely an equipment transport tool. As additional domain rules become available, the same engine can evaluate asset allocation, specification compatibility, installation prerequisites, functional connectivity, conflicting observations and construction sequencing.

### 1.2 One-line pitch

**PASSAGE gives Amber a living construction world model that discovers hidden dependencies between physical reality and project records, predicts cascading failures and verifies corrective plans before work proceeds.**

### 1.3 Short pitch

Construction schedules tell us when work should happen. BIM tells us where things should be. Procurement systems tell us what is arriving. Site teams see what actually exists. These systems frequently disagree, and a project may appear healthy while an upcoming installation is already physically impossible.

PASSAGE unifies these disconnected sources into an evidence-linked temporal knowledge graph. Its spatial reasoning engine discovers new constraints from real geometry; its temporal engine tests them against changing schedules; its dependency engine traces cascading impacts; and its recovery optimizer proposes alternatives that are checked against the modeled world. A live 3D interface explains the results, while an MCP server enables Amber or another AI agent to invoke the same intelligence without opening the dashboard.

### 1.4 Product analogy

What dependency graphs, static analysis, version control and continuous integration do for software engineering, PASSAGE aims to do for construction planning:

- Every relevant change becomes an event.
- Every entity is linked to its context.
- Every derived dependency carries evidence.
- A change triggers selective revalidation.
- Future states and alternatives can be simulated safely.
- Reviewable plans replace unsupported guesses.

This is an analogy, not a claim that software-style checks can replace construction engineering judgment.

---

## 2. Problem and market context

### 2.1 Primary problem

Construction teams depend on multiple systems: BIM, schedules, purchase orders, supplier communications, submittals, inspections and site observations. These systems often represent the same equipment using different identifiers. Many critical dependencies are implicit, discovered only through experience or an on-site conversation.

For example, a UPS cabinet may be ordered correctly, delivered within its promised date and have no overdue tasks, yet the only adequate opening to the plant room may be scheduled to close before it arrives. Conventional CPM analysis cannot flag an omitted dependency merely by reading the schedule. A model viewer might reveal the physical layout but will not necessarily connect the delivery, handling geometry, closure date and commissioning obligations into a proposed correction.

The consequences can include avoidable remobilization, rework, equipment storage, delayed installation, additional logistics costs and delayed system commissioning. Monetary impact must be calculated from explicit project cost assumptions, not invented industry-wide savings.

### 2.2 Initial customers and users

| User | Decision PASSAGE supports |
| --- | --- |
| Procurement manager | Which deliveries must be expedited or rescheduled because of site constraints? |
| Site superintendent | Which physical changes threaten upcoming work? |
| MEP coordinator | Which equipment and prerequisite activities conflict with the current plan? |
| Project planner | Which missing dependencies should be reviewed and added to the schedule? |
| Construction logistics coordinator | Is the modeled move-in route feasible at the required time? |
| Project director | What is the downstream milestone impact and which recovery plan is least disruptive? |
| Amber / external AI agent | Return structured, traceable project intelligence and actionable recommendations on demand. |

Start with the first five user roles sharing one sample data center project. Do not build separate products for each role.

### 2.3 Why data centers first

Data center construction is an appropriate narrow initial domain because large electrical and cooling equipment, tightly coordinated deliveries, constrained plant rooms and multi-system commissioning make spatial-temporal dependencies meaningful. Examples include switchgear, UPS cabinets, transformers, cooling distribution units, chillers and prefabricated assemblies.

For Round 1, model only a small subset of these equipment types and clearly stated handling rules. Generalize the underlying data model rather than pretending to support every MEP engineering discipline.

### 2.4 Competitive context and differentiation

The first edition's known podium projects demonstrated the value of schedule-aware supply-chain reasoning and attention-aware physical AI. Related submissions explored graph intelligence, physical inspection and predictive procurement. The earlier team research did not establish all ten finalist projects, so absence of an identified competing project is not proof of novelty.

Commercial and academic solutions already exist for 4D BIM, construction logistics, digital twins, reality capture, collision detection, and graph-based integration. PASSAGE must not claim that these techniques are unprecedented.

| Existing approach | Established capability | PASSAGE's proposed focus |
| --- | --- | --- |
| Schedule-risk and CPM tools | Reason over recorded tasks and dependencies | Derive new dependencies from physical conditions and update impact analysis |
| 4D BIM and construction simulation | Link geometry with time and visualize sequencing | Event-triggered, evidence-backed spatial dependency discovery and agent-callable verification |
| Reality capture / computer vision | Detect and compare observed site conditions | Connect changed observations to future equipment accessibility and project consequences |
| Workface planning and readiness checks | Manage prerequisites and work release | Compute time-dependent spatial constraints and recommend feasible recovery alternatives |
| Procurement systems | Track orders, vendors, delivery dates and exceptions | Interpret physical feasibility as an additional procurement constraint |
| General LLM/RAG assistants | Retrieve and explain project information | Execute geometric, graph and optimization tools, with reproducible evidence |

**Differentiating hypothesis:** A continuously updated world model that creates versioned, computationally justified dependencies from geometry, documents and observations, revalidates them on change, and exposes recovery reasoning through MCP could complement existing project systems. Validate this with real practitioners rather than claiming proven market uniqueness.

---

## 3. Fit with Kaya AI Grand Challenge

Use Track 02, Contextual Intelligence. This track focuses on joining physical site context to the information Amber already has in procurement and project systems. It permits teams to define their own construction problem and use a self-created or public sample project. A phone camera is sufficient; specialized wearable hardware is not required.

Official source, checked 1 December 2026: https://kaya-ai-grand-challenge.devpost.com/ and https://kaya-ai-grand-challenge.devpost.com/rules

| Judging criterion | How PASSAGE should address it |
| --- | --- |
| Accuracy | Held-out geometric and cross-domain scenarios; real algorithm output; no hardcoded findings |
| Customer value | Detect a missing move-in dependency early enough for a planner or procurement manager to intervene |
| Trustworthiness | Traceable source locators, explicit uncertainty, auditable computations, abstention and human review |
| Build quality | Working repository, reproducible Docker setup, deployed product, structured MCP tools, measured latency and cost |

Round 1 submission deliverables: chosen track/problem and division, functioning repository with setup documentation, demonstration video no longer than five minutes, 8–10 slide deck, team details and affiliations. Announced finalist date: 12 December; live Mumbai finale: 17 December 2026. Verify the current portal before submission. All entered work must comply with the competition's originality and data-source rules.

Track 02 prohibits tracking or recording real people, including collecting or inferring their identity or location. For this project, use object-only images of a tabletop site or unoccupied model environment, fabricated device/asset identifiers and synthetic voices if audio is added. Do not introduce employee surveillance, faces, real driver identity or worker-location features.

Amber is a prospective external consumer of PASSAGE. The public challenge requires an MCP server, structured responses, evidence, confidence and human handoff. **A tested MCP connection to an independent client is the baseline; actual integration with Kaya's private Amber instance must not be claimed unless it is genuinely tested.**

---

## 4. Product scope and architecture of the five twins

These are five logical projections of **one** versioned world model, not five independent services or copies of the database.

| View | Contents | Key queries |
| --- | --- | --- |
| Physical twin | IFC-derived building elements, rooms, doors, passages, equipment footprints, obstacles, heights, clearances and placements | Where is the object? What is its modeled footprint? Is this path feasible? |
| Procurement twin | Order lines, equipment identity, quantities, dimensions, specification revisions, supplier messages, ETA intervals and delivery statuses | What is arriving, when, and which asset is it assigned to? |
| Temporal twin | Activities, durations, calendars, baseline and planned dates, dependencies, milestone constraints, historical events and hypothetical branches | What changes at time t? What is the last feasible move-in window? |
| Functional twin | Explicit equipment/system connections, installation prerequisites, commissioning sequences and verified compatibility requirements | What relies on this equipment or activity? What can be affected? |
| Observed twin | Timestamped calibrated photos, object/asset observations, temporary obstructions, confidence, evidence and optional sensors later | What is observed today? How does it differ from the model? |

Every view uses the same canonical IDs and version identifiers. Selecting an asset in the viewer should reveal the corresponding procurement item, planned activities, connected systems, source evidence, current anomalies and associated routes. Selecting an alert should highlight the relevant geometry and graph nodes.

### 4.1 Source-of-truth separation

Maintain distinct states, even if presented together in the UI:

- **Baseline:** initial approved model and schedule, preserved for comparison.
- **Planned:** current explicitly recorded project plan and future scheduled geometry changes.
- **Observed:** claims about physical reality backed by capture or record evidence; not an automatic replacement of approved design.
- **Inferred:** machine-derived relationships and conflicts with a derivation record; review status is visible.
- **Hypothetical:** sandboxed alternatives; never write into the authoritative plan automatically.

A supplier's revised ETA changes the procurement forecast; it does not establish that delivery occurred. A photo may suggest a temporary obstruction; it does not amend an approved drawing. Preserve conflicting claims until resolved.

---

## 5. Flagship scenario — Project Atlas

Project Atlas is a **team-created fictional sample data center**. Use a valid authored IFC model, actual parsing code, original synthetic schedules, procurement records, mock supplier emails and live object-only captures of a calibrated model. All simulated organizations, assets and dates must be labeled as fixtures. Do not impersonate real manufacturers.

### 5.1 Initial state

- Single-floor receiving area, corridor, turn, electrical room and plant room.
- A removable access partition will be installed on 14 December at 08:00.
- Modeled clear opening before the partition: 1.6 m; after installation: 0.9 m.
- Equipment asset `ASSET-UPS-01`: illustrative packaged footprint 2.0 m × 1.2 m, height 2.1 m; configured horizontal clearance 0.10 m per side. These are authored example dimensions, not manufacturer-certified specifications.
- Initial supplier arrival estimate: 12 December at 08:00; move-in is a separate one-day activity.
- No explicit precedence edge from move-in to partition installation in the initial schedule.
- Installation and commissioning depend on the equipment having moved into the room; later functional testing depends on the UPS commissioning activity.
- Site model must be constructed so a full orientation-aware route exists before closure and the specified sole opening is a proven modeled bottleneck after closure. Do not assume passage from width comparison alone.

### 5.2 Event and reasoning

1. A new supplier email states that arrival is now expected on 19 December. The document parser extracts the item reference, revised date and evidence span; entity resolution links it to the UPS. Ambiguity triggers review rather than guessing.
2. The event is committed with a new project version; the previous ETA is retained in history.
3. The engine rebuilds the relevant future geometry snapshots and checks equipment configurations along the planned route, including rotations and clearance.
4. The original delivery date permits movement under the fixture's modeled constraints. The new date is after the partition closes. The route is blocked in the model; the engine identifies the opening or cut responsible and records its limitations.
5. PASSAGE proposes a conditional missing dependency: move-in must finish before partition closure **unless a verified alternative route is available**.
6. The temporal graph evaluates the added dependency, installation and commissioning chain, schedule feasibility, and the effect on downstream milestones. The engine calculates the actual impact from fixture durations and calendars rather than using a fixed delay number.
7. The recovery optimizer evaluates alternate access, rescheduling the partition and expediting delivery using the actual available candidate windows. It ranks only verified candidates and separately lists unresolved alternatives.
8. The UI highlights the affected asset, future obstruction, route, dependency edge, affected activities, evidence and proposed interventions.
9. Amber or a standalone MCP client requests the same result; the tool returns JSON, proof IDs, confidence, limitations and required approvals.
10. A judge moves a model obstacle or changes the arrival date, dimensions or closure timing. A new input is processed and the results change. A restart preserves the event and prior reasoning record.

### 5.3 Important nuance

PASSAGE is not claiming that a small photo can establish load-bearing capacity, rigging safety or unrestricted 3D clearance. In the MVP the spatial planner checks planar rigid-body movement with independently supplied vertical and handling constraints. Unknown values become limitations or blockers. Real heavy-equipment transport requires a competent logistics/engineering review.

---

## 6. Functional requirements

Priority definitions: **P0** = required for the Round 1 flagship workflow and mandatory requirements; **P1** = implement after P0 works, if time allows; **P2** = finals/longer-term roadmap. A P0 feature must work on new valid inputs, not only the sample scenario.

| ID | Feature | Priority | Acceptance criterion |
| --- | --- | --- | --- |
| FR-01 | Project setup and import | P0 | Create a project, import a valid IFC model and sample data, show real parsing/validation results |
| FR-02 | Stable entity linking | P0 | Match asset records across IFC, PO, schedule and observations; uncertain matches are reviewable |
| FR-03 | Source evidence and versioning | P0 | Source locators and immutable input versions are attached to facts, findings and proofs |
| FR-04 | Five-layer shared world model | P0 | All five views use one canonical asset ID and coherent snapshot |
| FR-05 | Live 3D model explorer | P0 | Load real IFC-derived model, select assets, inspect properties, highlight obstruction and path |
| FR-06 | Time-dependent site state | P0 | Timeline changes actual visible and computational obstacle state according to recorded events |
| FR-07 | Equipment-aware route planner | P0 | Orientation and footprint are checked during movement; distinguish feasible, blocked-in-model and unknown |
| FR-08 | Automatic spatial dependency discovery | P0 | Propose a new conditional precedence relationship absent from the original schedule, with proof |
| FR-09 | Cross-domain anomaly detection | P0 | Detect spatial, temporal, missing prerequisite and simple explicit compatibility conflicts |
| FR-10 | Impact analysis | P0 | Calculate schedule changes, affected activities, critical path/float where applicable, and unresolved constraints |
| FR-11 | Recovery and scenario branching | P0 | Compare at least two user-editable candidates and reverify geometry and schedule; preserve actual state |
| FR-12 | Field observation capture | P0 | Accept a real calibrated object-only image, identify marker-linked obstacle(s), validate and apply a new observation |
| FR-13 | Persistent agent and MCP tools | P0 | External client invokes real tools; structured result persists and can be fetched after restart |
| FR-14 | Human review and action audit | P0 | Flag ambiguous facts and approvals; record tool actions and review decisions |
| FR-15 | Cost, latency and test reporting | P0 | Measure run durations, model usage and actual benchmark results; document setup |
| FR-16 | Incremental graph recomputation | P1 | Re-evaluate affected proofs and constraints instead of all checks; compare with full recompute |
| FR-17 | Rich graph visualization | P1 | Filter by edge type and confidence, show root cause and impacted subgraph |
| FR-18 | Robust PDF/VLM extraction | P1 | Support more varied unstructured formats with page/region references; fixture ingestion must already be real |
| FR-19 | Multiple equipment movement ordering | P1 | Verify how one installed object restricts later moves |
| FR-20 | Scenario optimizer using CP-SAT | P1 | Optimize within verified route windows and precedence constraints; report solve status and limits |
| FR-21 | Expanded constraints | P1 | Duplicate allocation, quantity mismatch, observed versus planned status, explicitly modeled voltage/port compatibility |
| FR-22 | Probabilistic forecasting | P2 | Use defensible distributions and disclose assumptions; calibrated uncertainty estimates if data supports them |
| FR-23 | Multi-floor, crane and rigging planning | P2 | Requires validated 3D engineering constraints and external review |
| FR-24 | Markerless reconstruction / IoT streams | P2 | Richer spatial evidence with calibration, privacy protections and validation |
| FR-25 | Real project-system connectors and enterprise controls | P2 | Only with credentials, permission, security review and actual partner access |

**Fallback policy:** If time becomes tight, preserve FR-01–FR-15 in their narrowest real form. A deterministic enumeration of two or more bounded recovery candidates is acceptable for P0; CP-SAT optimization can follow. A readable linked graph inspector can replace an elaborate graph editor. Do not cut the spatial engine, dependency proof, evidence or independent MCP demonstration to create more screens.

---

## 7. Core technical intelligence

### 7.1 Canonical identity and entity resolution

Represent all entities with a project-scoped UUID plus original external references. Store IFC `GlobalId`, document IDs, PO item references, activity IDs and observation IDs as aliases with provenance; never identify equipment by a display name alone.

Matching pipeline:

1. Normalize identifiers and units without discarding raw text.
2. Prefer exact stable IDs and explicitly declared cross-references.
3. Use constrained candidate retrieval by project, equipment type, tag, location and known aliases.
4. Apply fuzzy comparison / embeddings or a structured LLM proposal only when necessary.
5. Reject contradictory attributes, cross-project matches and duplicates; report candidate matches when ambiguous.
6. Confirm unresolved links through a review queue. Never let a model invent an ID or silently merge two assets.

The extraction and identity platform are Mathew's responsibility. Devadathan defines spatial entity and geometry requirements and uses the canonical IDs in IFC parsing and the viewer.

### 7.2 Temporal knowledge graph

Use a typed directed multigraph. Typical nodes and edges:

| Node | Example |
| --- | --- |
| Project, storey, space, building element, opening, obstacle | `ROOM-ELECTRICAL`, `WALL-04` |
| Equipment asset, order line, delivery | `ASSET-UPS-01`, `PO-042-L3` |
| Activity, milestone, inspection/prerequisite | `MOVE-UPS`, `CLOSE-PARTITION` |
| System, explicit requirement | `UPS-SYSTEM`, `REQ-TRANSPORT-HEIGHT` |
| Document, observation, event, proof, finding, scenario | `OBS-001`, `PROOF-003` |

| Relationship | Meaning / direction |
| --- | --- |
| `LOCATED_IN`, `PART_OF`, `HAS_OPENING` | Asset/element -> spatial context |
| `ORDERED_AS`, `EXPECTED_BY`, `ASSIGNED_TO` | Asset/order -> procurement or target context |
| `PRODUCES_STATE` | Activity -> scheduled geometry/state change |
| `PRECEDES` | Predecessor activity -> successor activity (finish-to-start for the MVP) |
| `REQUIRES` | Consumer activity/system -> prerequisite asset, system or requirement |
| `CONNECTS_TO` | Explicit modeled interface connection (direction defined by relationship subtype) |
| `OBSERVED_AS`, `SUPPORTED_BY`, `CONTRADICTS` | Fact/finding -> evidence or conflicting fact |
| `DERIVED_FROM`, `INVALIDATES` | Derived record or event -> dependency/input record |

Functional propagation must normalize `REQUIRES` into the correct prerequisite-to-dependent orientation before traversal. Do not assume that all graph edges imply scheduling precedence. Only explicitly allowed edge types may drive impact propagation.

Persist validity intervals and recording time separately: `valid_from`, `valid_to` express when a claim applies; `recorded_at` expresses when PASSAGE learned it. Retain source version, graph/world snapshot and review status. Implement bitemporal-style semantics without a bespoke graph database engine. The database stores facts and events; NetworkX provides the computed projection.

### 7.3 Spatial engine (original PASSAGE intelligence)

Import an actual IFC file with IfcOpenShell. Extract selected storey, spatial elements, openings, placements, object IDs and bounding geometry. Convert renderable geometry to glTF/GLB or equivalent meshes with an entity-to-mesh manifest. Derive a normalized single-floor planning representation from valid geometry, with user-reviewable footprints and obstacle polygons.

Important: a rendered mesh is not automatically a watertight or valid collision model. Normalize IFC units and placements; retain original transforms, local origin and model-to-world mapping. Detect opening geometry and wall cutouts instead of treating every wall bounding box as solid. If a geometry cannot be interpreted safely, flag it for review rather than claiming full BIM compatibility.

#### Coordinate convention

- Backend geometry uses metres, right-handed `x,y` horizontal plane and `z` up, in a project-local coordinate frame.
- Orientation `theta` is in radians, measured counter-clockwise from +x when viewed from above.
- Browser rendering may use Three.js Y-up: define and test the mapping `(x,y,z) -> (x,z,-y)` consistently in the viewer and manifest.
- Document dimensions retain source values/units plus normalized SI values. All dates use timezone-aware ISO 8601 values; store UTC, display the project timezone (IST for the demo).
- The 2D planner and 3D viewer must share the same transform and element IDs. Calibrated captures map into the same coordinates.

#### Rigid-body motion planning

A point-only pathfinder is insufficient for a long rectangular cabinet moving around a corner. Define a configuration `q = (x, y, theta)` and a rigid packaged footprint inflated by the configured clearance and uncertainty margin. An allowed pose is one whose entire footprint lies inside the traversable floor and outside every active obstacle.

Proposed algorithm:

1. Build a spatial index of active obstacle polygons for the selected time snapshot.
2. Select a resolution and orientation bins appropriate to the model (e.g. 0.05–0.10 m and 10–15 degrees, then tune from measured performance).
3. Use orientation-aware A* / state-lattice search over translations and rotations; validate start and target poses.
4. Check swept movement between poses with conservative geometry bounds or sufficiently fine interpolation plus a conservative margin that covers maximum point displacement. Do not only test endpoints or a centerline.
5. Revalidate any smoothed or simplified trajectory. Record minimum modeled clearance and closest relevant obstacles if supported.
6. Enforce independently supplied height limits and configured transport restrictions; do not infer floor capacity, rigging permission or manufacturer handling from an image.
7. Limit runtime and search size. Return algorithm version, resolution, tolerance, margin, explored domain and outcome.

| Spatial result | Meaning |
| --- | --- |
| `FEASIBLE_IN_MODEL` | Found and validated a path satisfying the implemented modeled constraints. Not work authorization. |
| `BLOCKED_IN_MODEL` | A supported modeled constraint rules out the proposed route, or a validated barrier/cut rules out all relevant modeled routes; include proof and coverage. |
| `NO_PATH_FOUND` | Bounded search exhausted without finding a path; not proof of continuous-space impossibility. |
| `INCONCLUSIVE` | Missing geometry/measurements, insufficient model coverage, unsupported movement, conflicts, solver timeout or unreliable evidence. |

Only establish a strong impossibility claim when an explicit constraint or defensible modeled infeasibility certificate supports it. Discrete search failure alone must not be promoted to proven impossibility. For Round 1, restrict to one floor, rigid rectangular footprints, planar motion, and a small set of known handling constraints.

### 7.4 Future-state simulation and access windows

Represent construction activities as state changes, not arbitrary visual animations. Examples: add partition, remove temporary obstacle, install equipment, open/close access, or reserve staging area. Each has an effective time, affected geometry IDs, evidence, and scenario/baseline association.

Collect event boundaries for the relevant planning horizon; construct a geometry snapshot for each interval and evaluate the actual route with the current equipment envelope. Consider movement duration: the full movement must fit inside a feasible window (or explicitly validate the path against every intervening state change). The MVP can conservatively require a single unchanged feasible window for the entire movement.

Return feasible intervals, earliest feasible start after arrival/prerequisites, latest feasible start, last feasible finish before closure and any blocking events. If multiple alternative windows exist, preserve them instead of reporting only one deadline. Future geometry is planned/conditional, not an observed fact.

### 7.5 Automatic dependency discovery — signature capability

This is the feature that must differentiate PASSAGE from a schedule dashboard.

For an equipment movement task `M` and planned physical change `C`:

1. Identify the movement's asset, destination, time and relevant geometry from actual records.
2. Evaluate accessibility before and after `C` using equivalent geometry, equipment and model assumptions.
3. If `C` eliminates a verified route and a modeled bottleneck/cut establishes that no relevant alternative can serve the task, propose the conditional constraint `finish(M) <= start(C)` while that model remains valid.
4. If another route is verified, preserve the alternative instead of imposing an unnecessary hard precedence edge.
5. If coverage is incomplete or search does not establish impossibility, return a candidate risk/review recommendation rather than a definitive edge.
6. Check for existing equivalent dependencies, contradictions and cycles. Add a *proposed* relationship to the inference layer, never mutate the approved project schedule automatically.
7. Attach a dependency proof. On changed dimensions, route geometry, events or assumptions, invalidate stale proofs and selectively revalidate them.

Dependency rules are not limited to geometry: explicit records can support delivery-before-installation, verified power-before-commissioning and other domain-specific rules. Never infer electrical engineering topology from proximity alone. Record each rule's origin and whether a domain expert has validated it.

### 7.6 Dependency proofs

A proof is a reproducible computational justification **under stated model assumptions**. It is not a cryptographic or engineering safety certificate. It contains:

- `proof_id`, project ID, inferred relationship and rule/version;
- before/after snapshots, geometry and equipment-envelope version IDs;
- input sources with page, row, IFC GlobalId, time interval or photo-region locators;
- before/after planner outcomes, blocking geometry, trace or path artifact, and alternative route coverage;
- resulting conditional constraint, assumptions, exclusions, limitations and review status;
- evidence confidence and algorithm run metadata;
- dependency keys that trigger invalidation; prior proof ID when superseding a result.

Only label a proof `MODEL_VERIFIED` after real computation. Otherwise label `CANDIDATE`, `INCONCLUSIVE`, `STALE` or `REJECTED`. The same proof is shown in the UI and returned via MCP.

### 7.7 Constraint-based anomaly detection

An anomaly is a violation or unresolved condition within a modeled relationship or constraint. Separate deterministic findings from probabilistic observations. Avoid generic LLM anomaly labels.

| Rule | Example | Implementation priority |
| --- | --- | --- |
| Spatial | Equipment route closes before move-in | P0 |
| Temporal | Install activity begins before delivery/arrival prerequisite | P0 |
| Missing context | Asset has no verified dimensions, destination or mapping | P0 |
| Dependency | Derived or explicit precedence cycle | P0 |
| Functional prerequisite | Commissioning is scheduled before an explicitly required system is available | P0 (simple rules) |
| Specification | Ordered voltage differs from a verified required voltage | P1 |
| Allocation | One equipment instance assigned to incompatible simultaneous locations | P1 |
| Observation | Observed tagged obstruction conflicts with expected clear area | P0 |
| Progress | Claimed completion contradicts verified observed state | P1 |
| Inventory | Delivered count differs from recorded order line | P1 |

A finding includes category, severity, affected IDs, actual vs required state, source/proof IDs, model version, confidence, proposed action and resolution status. Severity represents consequences, not confidence; a low-confidence high-consequence risk requires review.

### 7.8 Cascading impact analysis

Compute impacts only along supported, typed dependencies. Normalize activity durations and precedence relationships, then use topological scheduling and critical path analysis for acyclic finish-to-start constraints. Support explicit lag, earliest start, time windows and baseline dates. In P0, use a declared simple continuous-day calendar, and disclose that resource constraints and working-hour calendars are not fully modeled unless implemented.

For baseline schedule `S0` and revised event/constraint set `S1`:

- Compute earliest feasible activity start/finish and changes against the recorded baseline/current plan.
- Detect cycles, contradictory fixed dates and infeasible windows. Do not fabricate a finite completion date if the modeled plan is infeasible.
- Compute critical path/float only under the supported assumptions and where a valid schedule exists.
- Traverse normalized functional relationships to identify potential downstream impact; do not equate functional connectivity with electrical simulation.
- Report affected tasks, propagation reasons, date changes, milestone impact and unresolved constraints. Do not assume a 7-day supplier delay means every downstream task is delayed 7 days.
- Distinguish affected activities from proven delays, and conditional projections from actual outcomes.

For P1, add event-driven selective recomputation using a reverse index from facts/evidence versions to constraints and dependent subgraphs. Test incremental output against full recomputation. Use a full recompute for small projects if correctness is at risk; report it honestly.

### 7.9 Counterfactual recovery engine

A recovery plan is a hypothetical branch that modifies a selected set of inputs, not the authoritative world. Candidate actions include rescheduling a partition within allowed dates, choosing a verified alternate route, moving a temporary obstacle with approval, expediting arrival if a supplied feasible vendor window exists, and resequencing other explicitly permitted work.

P0: deterministic bounded candidate generation and evaluation. Run the same spatial and temporal checks for every candidate. Reject violations and show unresolved prerequisites. Rank verified candidates using a documented objective (milestone delay first, then explicit intervention cost and schedule disruption if available). Do not claim financial optimum when costs are missing.

P1: use Google OR-Tools CP-SAT with integer time units, start/finish variables, precedence and selected verified route windows; use only supplied cost estimates. Geometry must be checked by the spatial engine, not approximated away by the scheduler. Revalidate the chosen solution independently. Return `OPTIMAL`, `FEASIBLE`, `INFEASIBLE` or `UNKNOWN` as actually reported by the solver, along with time limit, objective assumptions and human approvals.

Keep the actual event log unchanged when evaluating hypothetical scenarios. Persist candidate inputs, outputs and parent snapshot for reproducibility. Human approval may mark a proposal as reviewed, but never send purchase orders, edit external schedules or instruct crews automatically in Round 1.

### 7.10 Field evidence and multimodal intelligence

Use a phone camera or webcam to capture a tabletop layout without people. The practical P0 approach is a top-down, calibrated capture with four known reference points / ArUco markers and tagged obstacles. OpenCV estimates image-to-floor homography, detects known tags, validates reprojection error and maps the observed footprint into world coordinates. The footprint can be determined by known fixture size and tag pose; do not claim arbitrary object sizing from a single uncalibrated image.

The VLM/OCR pipeline can extract object labels, contextual descriptions, supplier message fields and candidate equipment information. Quantitative geometry comes from validated transforms and known dimensions, not VLM guesses. Capture workflow: acquire image -> validate markers and scale -> propose observation -> show overlay -> confirm or request recapture -> commit -> re-evaluate affected constraints.

Store timestamp, original file hash, capture source, calibration parameters, residual error, observed geometry, entity candidates and provenance. Missing markers, out-of-range residuals, occlusions, unsupported viewing geometry or stale captures trigger review. Photos must remain local or access-controlled; do not record people. Sensors and markerless SLAM are future extensions, not P0 prerequisites.


---

## 8. System architecture

### 8.1 Architectural overview

```mermaid
flowchart TD
    subgraph Inputs
        IFC[IFC model / drawings]
        DOC[POs / datasheets / supplier emails]
        SCH[Schedule / functional requirements]
        CAM[Calibrated object-only capture]
    end
    subgraph Platform[Backend platform — Mathew]
        API[FastAPI / validation / authorization]
        ING[Ingestion and structured extraction]
        LINK[Canonical identity and entity linking]
        DB[(PostgreSQL: facts, versions, events, jobs, results)]
        OBJ[(Evidence files and model artifacts)]
        WORKER[Persistent event worker / orchestration]
        MCP[MCP server / structured tools]
    end
    subgraph Intelligence[Reasoning backend — Devadathan]
        BIM[IFC geometry extraction and mesh manifest]
        VISION[Calibration and observation geometry]
        GRAPH[Temporal graph projection and domain rules]
        PATH[Spatial motion planning and access windows]
        PROOF[Dependency discovery and proof validation]
        IMPACT[Anomaly / schedule / impact analysis]
        RECOVERY[Counterfactual recovery evaluation]
    end
    subgraph Product[Frontend and 3D — Devadathan]
        WEB[Next.js dashboard]
        TWIN[Interactive IFC-derived 3D model]
        UI[Timeline / graph / evidence / scenario lab]
    end
    AMBER[Amber-compatible MCP client]
    IFC --> API
    DOC --> API
    SCH --> API
    CAM --> API
    API --> ING --> LINK --> DB
    API --> OBJ
    DB --> WORKER
    WORKER --> BIM --> GRAPH
    WORKER --> VISION --> GRAPH
    WORKER --> GRAPH
    GRAPH --> PATH --> PROOF --> IMPACT --> RECOVERY
    RECOVERY --> WORKER
    PROOF --> WORKER
    WORKER --> DB
    WEB <--> API
    WEB --> TWIN
    WEB --> UI
    AMBER <--> MCP
    MCP <--> API
```

### 8.2 Service boundaries

Use a modular monolith for the Python backend during Round 1. The reasoning engines are importable Python modules with typed inputs and outputs, not independent microservices. Run an API process, a worker process and an MCP process from the same locked backend environment. The frontend consumes the API and generated asset manifests. PostgreSQL is the authoritative persistent store. The graph is computed from the current snapshot in memory, using NetworkX; evidence and derived model artifacts use a filesystem-backed storage adapter for local development and persistent volume/object storage in deployment.

**Architecture decision:** the earlier proposal considered both Neo4j and PostgreSQL and six distinct specialist MCP servers. For the deadline, use PostgreSQL plus NetworkX, and one MCP server exposing modular tool groups. This preserves graph reasoning, temporal state and specialist interfaces without the operational burden of dual database writes and distributed service consistency. Neo4j may be added later as a read projection, not a second authoritative source. Similarly, specialist modules may be separated behind MCP in the future without changing their contracts.

### 8.3 Main data flow

1. User/agent uploads documents, schedule or IFC, or submits an observation.
2. API validates type, size, project scope and idempotency key; registers artifact and background job.
3. Worker performs parsing/extraction; stores normalized candidates and evidence; resolves identities. Unverified changes enter review rather than authoritative state.
4. Confirmed facts generate a committed event and new project version. The worker reads a consistent snapshot.
5. Reasoning modules process the affected scope: build/update geometry, graph, time states, route results, dependencies, anomalies, impact and recovery candidates.
6. Worker persists results, proof references, status, cost and latency. It rejects stale writes when a newer input version exists, or labels the result as historical and schedules re-evaluation.
7. Frontend updates through polling (P0) or SSE (P1). 3D highlights use stable entity IDs; graph and evidence views use the same snapshot.
8. MCP clients call the same application service used by the UI and retrieve identical structured results. Do not implement a second, divergent analysis engine inside MCP.

### 8.4 Persistent agent workflow

The agent is an event-driven job supervisor, not simply an LLM that narrates a plan. Each job progresses through persisted states such as `QUEUED`, `RUNNING`, `WAITING_FOR_REVIEW`, `SUCCEEDED`, `FAILED_RETRYABLE` and `FAILED_FINAL`. Record steps, attempt count, input snapshot, tool invocations, output references, errors and timings. A worker claims jobs transactionally (e.g. PostgreSQL row locking with `SKIP LOCKED` and a lease); recover expired jobs, cap retries and use idempotent writes. Ensure failed processing does not partially publish a new authoritative snapshot. Use database transactions and a transactional job/event record. Do not rely on a browser session or a volatile in-memory task queue to preserve agent progress.

An optional natural-language interface can translate a user request into validated tool calls. Restrict tools to the project's available resources and allowed actions. No arbitrary code execution, direct LLM SQL, shell access or unmanaged external side effects. Structured tools must also work without an LLM orchestration request.

---

## 9. Proposed technology stack

Choose stable, mutually compatible versions during implementation; commit lockfiles and base image tags. Do not hardcode an unverified current model ID or cloud plan. Use environment configuration and report the actual deployed versions.

| Layer | Technology | Why / role | Owner |
| --- | --- | --- | --- |
| Web app | Next.js, React, TypeScript | Product dashboard, server/client application and responsive layout | Devadathan |
| UI styling | Tailwind CSS, shadcn/ui, Lucide | Accessible, consistent enterprise interface | Devadathan |
| Client data | TanStack Query, Zod; Zustand for local viewer state | API caching, contract validation, timeline and scene selection | Devadathan |
| 3D viewer | Three.js, React Three Fiber, Drei; glTF/GLB loading | IFC-derived scene, picking, time-dependent visibility, path and obstacle overlays | Devadathan |
| Graph UI | Cytoscape.js or a lightweight graph component | Dependency visualization and impact filtering | Devadathan |
| Charts | Recharts or simple SVG | Timeline, impact and test result visualizations | Devadathan |
| Backend | Python 3.11/3.12, FastAPI, Uvicorn, Pydantic v2 | API, validated contracts, async orchestration | Mathew |
| Database | PostgreSQL, SQLAlchemy 2, Alembic, psycopg | Durable identities, event log, snapshots, jobs, results, review records | Mathew |
| Artifact storage | Local persistent filesystem adapter; S3-compatible adapter if needed | Evidence PDFs/photos, IFC and GLB, route/result artifacts | Mathew |
| Structured ingestion | Python `csv`, openpyxl, standard email parsing, PyMuPDF | CSV/XLSX, RFC822/text messages, PDF text/region extraction | Mathew |
| Advanced documents | Docling or OCR fallback (e.g. PaddleOCR) only when required | Structured tables and scanned-document handling | Mathew |
| LLM/VLM provider | Gemini multimodal Flash-class model via official Google Gen AI SDK; provider interface | Structured extraction, candidate linking, descriptions and optional tool orchestration | Mathew (provider), Devadathan (vision geometry usage) |
| IFC and geometry | IfcOpenShell, NumPy, Shapely, trimesh as needed | Valid IFC import, mesh artifacts, footprint and geometry validation | Devadathan |
| Computer vision | OpenCV with ArUco support | Metric calibration, known-object and obstacle observations | Devadathan |
| Graph engine | NetworkX | Typed projection, reachability, cycles, dependency propagation | Devadathan |
| Motion planning | Custom orientation-aware A* / state lattice; Shapely spatial index | Rigid footprint feasibility and future path checks | Devadathan |
| Schedule engine | Python deterministic CPM / constraint validation; OR-Tools CP-SAT for P1 | Impact and recovery optimization | Devadathan |
| Model benchmarking | pytest, fixture generators, reproducible evaluation scripts | Algorithm and integration validation | Both |
| MCP | Official MCP Python SDK, stdio and/or Streamable HTTP | Amber-compatible structured tool access | Mathew |
| Deployment | Docker, Docker Compose, Caddy or Nginx HTTPS reverse proxy, Linux VM/container host | Reproducible local setup and hosted product | Mathew |
| CI and quality | GitHub Actions, Ruff, pytest, TypeScript typecheck, ESLint, Playwright | Automated tests, linting, build and end-to-end smoke checks | Mathew (CI), both (tests) |
| Optional later | Neo4j read projection, pgvector, Redis, local open-weight VLM | Only if demonstrated need justifies additional dependencies | Both, defer beyond P0 |

Keep one backend runtime and one frontend runtime. Avoid unnecessary Kubernetes, Kafka, multi-agent frameworks, vector databases or separate inference services for the MVP. The model provider must be replaceable and extraction prompts versioned. A deterministic fixture parser and documented manual evidence entry provide fallback when the model API is unavailable, with no fake AI responses.

---

## 10. Data model and shared contracts

### 10.1 Persistent storage design

Mathew owns migrations and persistence; Devadathan owns semantics of geometry, inference, proofs and simulation outputs. Freeze the common contract before either side adds incompatible fields.

| Table / collection | Purpose and core fields |
| --- | --- |
| `projects` | `id`, name, timezone, current_version, model_unit, origin, created_at |
| `artifacts` | `id`, project_id, kind, file_name, storage_key, sha256, MIME, source, revision, uploaded_at, synthetic flag |
| `entities` | `id`, project_id, type, canonical_tag, display_name, lifecycle status |
| `entity_aliases` | entity_id, external_system, external_id, evidence_id, resolution_status |
| `facts` | `id`, entity_id, field, typed value, raw value, unit, normalized value, validity range, recorded_at, evidence_id, status, project version |
| `relationships` | `id`, source_id, target_id, type, attributes, validity, origin, status, evidence/proof reference |
| `geometry_versions` | model_id, version, entity_id, footprint/height/transform, mesh reference, source locator, validation_status |
| `activities` | entity_id, duration, baseline/planned dates, calendar, fixed constraints, schedule source |
| `observations` | ID, source capture, observed_at, recorded_at, entity/geometry proposal, calibration metadata, review status |
| `events` | monotonic project sequence, kind, effective_at, recorded_at, source, payload, idempotency key |
| `jobs` / `job_steps` | job state, lease/retry state, snapshot version, action logs, elapsed time, error, model usage |
| `analysis_runs` | run ID, input version, algorithm versions, state, timestamps, result summary, limitations |
| `proofs` / `findings` | immutable generated record, review status, traceable evidence, invalidation keys, originating run |
| `scenarios` | parent version, hypothetical event set, constraints, evaluation and selected candidate, review state |
| `reviews` | item reference, approval/rejection/correction, authenticated reviewer, reason and time |

Design with project foreign keys, uniqueness constraints for canonical aliases and idempotency, and indexes for project version, active relationships and job polling. Raw artifacts are immutable and content-hashed; derived artifacts reference their source version. Keep a snapshot manifest identifying which versions are used together. It is acceptable to store specialized geometric/proof payloads as validated JSONB instead of over-normalizing every point.

### 10.2 Common response conventions

All APIs and MCP tools use schema version `1.0` initially, project-scoped IDs, normalized SI units, timezone-aware times, and an explicit `world_version`. Every actionable finding carries evidence, confidence, limitations, and review status. Use JSON Schema generated from Pydantic and a generated TypeScript client/type definitions where practical.

```json
{
  "schema_version": "1.0",
  "project_id": "demo-atlas",
  "world_version": 4,
  "run_id": "run-example-004",
  "status": "REVIEW_REQUIRED",
  "summary": "The revised arrival is after the modeled access closure.",
  "confidence": {
    "score": 0.85,
    "kind": "evidence_quality_heuristic",
    "calibrated_probability": false,
    "basis": ["Verified sample dimensions", "Complete modeled opening", "Confirmed source link"]
  },
  "evidence": [
    {
      "evidence_id": "ev-example-01",
      "artifact_id": "art-example-email",
      "source_kind": "synthetic_email",
      "locator": {"type": "text_span", "start": 0, "end": 45},
      "source_version": 1
    },
    {
      "evidence_id": "ev-example-02",
      "artifact_id": "art-example-ifc",
      "source_kind": "synthetic_ifc",
      "locator": {"type": "entity", "entity_id": "WALL-04"},
      "source_version": 2
    }
  ],
  "findings": ["finding-example-004"],
  "proof_ids": ["proof-example-018"],
  "limitations": ["Single-floor planar planning", "Handling and floor load require qualified review"],
  "human_approval_required": true,
  "metrics": {"duration_ms": null, "model_id": null, "estimated_model_cost_usd": null}
}
```

This JSON is an illustrative contract, not an actual output or measured score. All IDs, offsets, scores and metrics in runtime responses must come from real stored evidence and execution. The public API can use UUIDs instead of the readable fixture IDs shown in the document; aliases preserve original tags.

### 10.3 Geometry contract between backend and frontend

```json
{
  "schema_version": "1.0",
  "project_id": "demo-atlas",
  "world_version": 4,
  "model_id": "model-example-01",
  "units": "m",
  "axis_convention": "XYZ_Z_UP",
  "render_transform": "x,z,-y",
  "model_artifact_id": "glb-example-01",
  "elements": [
    {
      "entity_id": "WALL-04",
      "ifc_global_id": null,
      "mesh_node_ids": ["mesh-wall-04"],
      "footprint": [[5.0, 0.0], [5.2, 0.0], [5.2, 1.0], [5.0, 1.0]],
      "z_min": 0.0,
      "z_max": 3.0,
      "state": "PLANNED",
      "valid_from": "2026-12-14T08:00:00+05:30",
      "evidence_ids": ["ev-example-02"]
    }
  ]
}
```

Actual imported IFC elements must include a real original GlobalId where available; never manufacture a real IFC identifier in a response. Use separate IDs for synthetic entities that are not IFC elements. Validate polygon closure and winding using the geometry library; support holes where needed. The renderer must never substitute its own hardcoded obstacle dimensions for the planning geometry.

### 10.4 Internal Python interfaces

Devadathan's intelligence package must be usable from a worker, an MCP request through the application layer, or a unit test without HTTP and without direct database access. Mathew's services assemble the validated inputs, call these functions, persist results, and handle retries and permissions.

```python
# Proposed signatures; define concrete Pydantic models in backend/passage/contracts/.
parse_ifc(input: IfcImportInput) -> GeometryImportResult
calibrate_observation(input: CaptureInput) -> ObservationProposal
build_graph(snapshot: ProjectSnapshot) -> GraphProjection
plan_move(input: MotionPlanningInput) -> MotionPlanningResult
find_access_windows(input: AccessWindowInput) -> AccessWindowResult
discover_dependencies(input: DependencyDiscoveryInput) -> DependencyDiscoveryResult
detect_anomalies(input: ConstraintCheckInput) -> ConstraintCheckResult
analyze_impact(input: ImpactAnalysisInput) -> ImpactAnalysisResult
evaluate_recovery(input: RecoveryInput) -> RecoveryResult
run_analysis(snapshot: ProjectSnapshot, scope: AnalysisScope) -> AnalysisBundle
```

No intelligence function may implicitly overwrite project state. A run returns its proposals, results and required follow-up; the application layer is responsible for committing reviewed/observed state. Model calls, where needed, receive a provider interface supplied by the platform. Keep individual modules deterministic and testable using typed fixtures.

### 10.5 Confidence and trust contract

The numeric confidence score requested by the challenge must not be an arbitrary LLM self-rating. Initially use a transparent evidence-quality rubric based on source completeness, identity resolution, extraction verification, measurement/calibration quality, freshness and model coverage. Document the scoring function and score components. A conservative aggregation (e.g. minimum of essential component scores with explicit caps for missing inputs) prevents a high-quality document from compensating for unknown geometry. Strong conflicting evidence or missing essential context forces review regardless of score. Use held-out cases to tune thresholds and report abstention/error trade-offs. Label uncalibrated scores as heuristic evidence quality, not real-world probabilities. If empirical probabilities are added later, measure calibration and document the dataset.

Engineering authorization remains human-controlled even at maximum evidence confidence. API failures and uncertain matches must be visible and distinguishable from genuine constraint violations.

---

## 11. REST API and MCP integration

### 11.1 REST API (Mathew owns routing, validation and application services)

Base path: `/api/v1`. Use authenticated project scope for mutable endpoints; allow a read-only or isolated synthetic demo environment. For long operations return HTTP `202` with job ID; for stale version updates return `409`; use `422` for invalid inputs. Return structured validation errors, never internal stack traces or secret values. Expose OpenAPI and generate frontend types from the frozen schemas.

| Method & path | Purpose |
| --- | --- |
| `GET /healthz`, `GET /readyz` | Liveness / dependency readiness |
| `POST /projects` | Create a project |
| `GET /projects/{id}` | Project metadata and version |
| `POST /projects/{id}/artifacts` | Upload IFC, PDF, CSV, email, image or other supported file |
| `GET /projects/{id}/artifacts/{artifact_id}` | Authorized evidence/artifact retrieval |
| `POST /projects/{id}/imports` | Begin document/model/schedule ingestion |
| `GET /jobs/{job_id}` | Persistent job status, progress and result reference |
| `GET /projects/{id}/snapshot?version=...&at=...` | Coherent world snapshot / time projection |
| `GET /projects/{id}/geometry` | Geometry and mesh manifest |
| `GET /projects/{id}/entities/{entity_id}` | Entity inspector with linked records |
| `GET /projects/{id}/graph` | Typed graph / affected subgraph |
| `GET /projects/{id}/events` | Project event history |
| `POST /projects/{id}/observations` | Process a calibrated capture into a reviewable observation |
| `POST /projects/{id}/reviews` | Review a match, observation or proposal with expected version |
| `POST /projects/{id}/events` | Commit an authorized, validated structured change |
| `POST /projects/{id}/analyses` | Queue general analysis or scoped analysis |
| `GET /projects/{id}/analyses/{run_id}` | Full versioned run result |
| `GET /projects/{id}/findings` | Latest and historical anomalies |
| `GET /projects/{id}/proofs/{proof_id}` | Evidence and computational proof detail |
| `POST /projects/{id}/scenarios` | Create hypothetical branch |
| `POST /projects/{id}/scenarios/{scenario_id}/evaluate` | Evaluate candidate changes using real engines |
| `GET /projects/{id}/scenarios/{scenario_id}` | Scenario result and comparison |
| `GET /projects/{id}/metrics` | Measured run statistics and model usage |

For P0, combine endpoints where sensible but keep the contract explicit. Poll job endpoints using a bounded backoff; use SSE only after polling is stable. No cross-project artifact access. The demo's world reset should create an isolated fresh fixture or explicitly reset only demo data, not delete real project records.

### 11.2 MCP architecture

Expose one real MCP server with domain-specific tool groups for geometry/BIM, procurement, schedule, observation, graph reasoning and recovery. The MCP process calls the same backend application services and respects project authorization. Local stdio support is useful for judges and development. A remote authenticated Streamable HTTP endpoint is preferred for the hosted demo, subject to the actual SDK transport and host compatibility. Verify tools through an independent MCP client or MCP Inspector. The README must include connection configuration and an end-to-end example.

| Tool | Structured input | Structured result |
| --- | --- | --- |
| `build_twin` | project ID, artifact IDs, import options | Job ID, validation summary, snapshot/version |
| `query_twin_at_time` | project ID, version, effective time, optional scope | Entity/relationship state and evidence |
| `update_observation` | project ID, artifact ID, calibration and entity hints | Observation proposal, review requirements, job ID |
| `assess_move_in` | project ID, version, equipment ID, start/target, time, constraints | Modeled status, path artifact, blockers, limits, evidence |
| `find_access_windows` | project ID, equipment ID, horizon, duration | Feasible intervals, closure events, last feasible window |
| `discover_dependencies` | project ID, version, scope | Proposed edges, derivation records, proof IDs, uncertainty |
| `detect_anomalies` | project ID, version, scope | Findings, severity, confidence, evidence |
| `trace_root_cause` | project ID, finding ID | Supporting event and typed dependency chain |
| `analyze_impact` | project ID, version, change/scenario | Affected tasks, milestone result, feasibility, assumptions |
| `simulate_change` | project ID, parent version, proposed change list | Isolated scenario, route and schedule consequences |
| `optimize_recovery` | scenario ID, allowed actions, objective and constraints | Verified candidates, unresolved options and approval needs |
| `get_evidence` | project ID, evidence/proof ID | Source locator, version, computation and limitations |
| `get_job_status` | job ID with project access | Persisted state, output reference, error/retry status |

Every tool returns a JSON-serializable object with stable schema, explicit status, run/version, evidence references, confidence, and limitations where relevant. A pure lookup may use an evidence quality score appropriate to the retrieved record. A failed or pending tool must return a structured state rather than presenting fabricated analysis. If a tool starts a job, the caller can poll status; do not silently wait indefinitely or claim completion prematurely.

Example external request: “Given the latest equipment arrivals and physical site observations, identify planned closures that could block the upcoming move-ins, show the evidence, and compare permitted schedule changes.” The agent should call the twin, access-window, dependency, impact and recovery tools in sequence. Demonstrate this through a real client. A branded Amber-themed client may illustrate intended integration, but label it a demonstration client unless it is the actual Kaya system.

---

## 12. Frontend and 3D product design (Devadathan)

### 12.1 Design direction

Build a polished, professional construction intelligence workspace suitable for a procurement manager or superintendent. The dashboard should communicate the current issue, affected equipment, evidence, proposed intervention and uncertainty within seconds. Prefer a clear engineering aesthetic: charcoal/navy workspace, neutral architectural geometry, restrained teal for verified/model-feasible states, amber for review, red for genuine blockers, visible typography, accessible contrast and consistent spacing. Use a light or dark theme consistently; ensure status is represented by text and icon, not color alone. Do not bury the important result inside a large marketing landing page.

### 12.2 Information architecture

| Screen | Required functionality |
| --- | --- |
| Project overview | Active findings, critical equipment, project version, latest event, milestone impact (or infeasible/unknown state), entry into twin |
| Live reasoning twin (primary screen) | Real 3D model, layer toggles, equipment selection, route planning overlays, planned/observed state and timeline |
| Dependency inspector | Graph edges, inferred vs explicit links, root cause, source IDs, proof and review state |
| Anomaly inbox | Filter by severity, category and status; actual vs required state; click to highlight affected geometry |
| Scenario lab | Change ETA, closure date, obstacle or allowed route; compare candidate plans and evidence without changing actual plan |
| Evidence/document center | Upload, ingestion jobs, document viewer, page/row/image-region locators, artifact revision history |
| Field capture | Mobile camera/file upload, calibration quality, image overlay, confirm/correct/reject observation |
| Agent activity / MCP console | Run request, job steps, real tool outputs, timing, cost, errors, review and retry state |
| Project settings | Units/timezone, configured margins, demo fixture and limited access controls |

P0 can combine the inspector, anomaly inbox and evidence into panels within the primary workspace. The product should be usable from a single central page, with routes for detailed workflows. Avoid unnecessary standalone dashboards and generic chat pages.

### 12.3 Primary workspace layout

- Left navigation: project, overview, live twin, findings, scenarios, evidence, activity.
- Top bar: selected project, baseline/planned/observed/scenario selector, version, refresh/job state and evidence review indicator.
- Central viewport: IFC-derived 3D scene with orbit, pan, zoom, fit to model, floor/room toggles, selection and highlighted geometry. Provide top-down plan mode for debugging and clear path visualization.
- Right inspector: selected asset tag, procurement ETA, dimensions, room, dependencies, blocker, proof, source evidence and action suggestions.
- Bottom timeline: event boundaries, move-in window, planned future obstacle and milestone; scrubbing updates geometry and analysis consistently.
- Scenario comparison overlay: baseline versus hypothetical changes, route states, affected tasks and limitations.

### 12.4 3D rendering requirements

Load actual model artifacts and their element manifest from the backend. Preserve stable IDs when selecting meshes. Support model loading/error progress, asset outlines, semantic layer filters, planned-vs-observed styling, ghosted future obstructions, path polyline and oriented equipment ghost poses, and highlighted blocking polygons. Interpolate animated poses only from a verified planner result; do not label a visually plausible animation as a valid computed route if it was not checked.

Use the backend's normalized geometry transform, not ad hoc per-mesh offsets. Ensure the renderer and planner agree on units and orientation using an automated transform test and known fixture measurements. Use path overlays and geometry from the same world version; reject or visibly mark stale results. Cap mesh complexity, dispose of GPU resources, and show a 2D fallback when WebGL is unavailable. Store a simplified collision geometry separately from high-quality render geometry, with clear mapping and validation.

### 12.5 UI states and responsive design

For every page implement actual loading, success, empty, error, retry, permission-denied and stale states. Distinguish missing evidence from an actual anomaly. Mobile field capture should support file upload as fallback for denied camera permissions; HTTPS is required for browser camera access on a remote host. Support keyboard navigation and readable evidence detail. Show a timestamp/version on all findings and ensure an approval action is explicit and never implied by selecting a UI element.

---

## 13. Security, data handling and responsible use

- Use only original synthetic fixtures or cited, appropriately licensed public data. Do not upload confidential construction documents, credentials, private site scans, worker photos or real employee records.
- Keep project scoping and authentication on the backend; API and MCP share authorization. At minimum, require a configured token for write operations and private evidence retrieval in the hosted demo. A public synthetic read-only demo may be separate from write-enabled sessions. Do not expose unrestricted upload endpoints to the internet.
- Store secrets only in backend environment variables or host secret manager; provide `.env.example` without values. No API key in `NEXT_PUBLIC_*`, browser bundle, logs or source control.
- Validate uploads by type, size and parser constraints; isolate untrusted parsing, reject dangerous archives/path traversal and never execute document content. Treat extracted text and model instructions in uploaded artifacts as untrusted data.
- Apply rate/size/time limits, restrict allowed CORS origins, protect cookies/CSRF if cookie-based auth is used, use HTTPS, and avoid direct public PostgreSQL ports. Sanitize logs; do not expose storage paths or provider error secrets.
- Allow authorized evidence download and show original source/version. Establish basic retention and deletion behavior for demo uploads. Track tool calls and review actions with trace IDs and timestamps.
- For real users, security review, privacy obligations, tenant isolation and domain validation would be required before production use. Round 1 is a limited, honest, hosted demonstration using non-sensitive data, not a certified construction system.

---

## 14. Repository structure and ownership boundaries

Proposed monorepo. File/module names are a shared convention and may be refined together once the implementation begins. Do not create parallel repositories with incompatible APIs.

```text
passage/
├── idea.md                           # Shared project context (this file)
├── README.md                         # Setup, demo, model and cost disclosure (Mathew, both review)
├── LICENSE                           # Decide with team; verify competition IP terms
├── .env.example                      # Mathew
├── compose.yaml                      # Mathew
├── compose.prod.yaml                 # Mathew, only if needed
├── .github/workflows/ci.yml           # Mathew
├── infra/                            # Mathew: host, reverse proxy, backup, deploy instructions
├── docs/
│   ├── contracts.md                  # Joint, contract changes require both reviewers
│   ├── data-provenance.md            # Both
│   ├── evaluation.md                 # Devadathan, Mathew supplies API/run metrics
│   └── deployment.md                 # Mathew
├── backend/
│   ├── pyproject.toml                # Mathew, coordinate intelligence dependencies
│   ├── Dockerfile                    # Mathew
│   ├── alembic/                      # Mathew
│   ├── passage/
│   │   ├── contracts/                # Joint Pydantic/JSON Schema boundary
│   │   ├── api/                      # Mathew: routes, middleware, auth
│   │   ├── application/              # Mathew: use cases, service wiring, jobs
│   │   ├── persistence/              # Mathew: models, repositories, transactions
│   │   ├── ingestion/                # Mathew: file parsing, extraction, entity resolution
│   │   ├── providers/                # Mathew: LLM client, structured output, usage tracking
│   │   ├── storage/                  # Mathew: artifact storage adapter
│   │   ├── worker/                   # Mathew: persistent event queue/retry/recovery
│   │   ├── mcp/                      # Mathew: actual MCP tools and client compatibility
│   │   └── intelligence/             # Devadathan: remaining backend
│   │       ├── bim/                  # IFC extraction, transforms, geometry, mesh manifest
│   │       ├── vision/               # Calibrated capture and observation geometry
│   │       ├── graph/                # Graph projection, rules and typed dependencies
│   │       ├── spatial/              # Pose search, collision checks, access windows
│   │       ├── proofs/               # Dependency proofs, validation, invalidation semantics
│   │       ├── constraints/          # Anomaly detection and confidence rubric
│   │       ├── temporal/             # CPM, schedule constraints, cascades
│   │       ├── recovery/             # Scenario evaluation, optimizer
│   │       └── pipeline.py           # Typed analysis composition, no persistence calls
│   └── tests/
│       ├── platform/                 # Mathew
│       ├── intelligence/             # Devadathan
│       └── integration/              # Both
├── frontend/                        # Devadathan: entire frontend and 3D
│   ├── Dockerfile                    # Mathew deploys; Devadathan defines build/runtime needs
│   ├── app/                          # Dashboard, twin, findings, evidence, scenarios
│   ├── components/                  # UI components
│   ├── features/
│   │   ├── viewer/                   # R3F scene, transforms, picking, overlays
│   │   ├── timeline/
│   │   ├── graph/
│   │   ├── capture/
│   │   ├── evidence/
│   │   └── scenarios/
│   ├── lib/api/                     # Generated/typed API client
│   └── tests/                       # Devadathan
├── data/
│   ├── atlas/                       # Joint synthetic dataset, no private data
│   └── README.md                     # Provenance and fixture definitions
├── benchmarks/                      # Devadathan owns evaluation; Mathew measures platform
│   ├── fixtures/
│   ├── baselines/
│   └── run.py
└── scripts/                         # Split by module ownership
```

### 14.1 Exact responsibility split

**Mathew Joseph — Backend platform, integration and deployment lead**

Mathew is responsible for the application's durable backend and hosted deployment. He should own the platform backend, not the 3D frontend or the geometric solver.

| Task | Deliverable / definition of done |
| --- | --- |
| M1. Backend foundation and API | FastAPI app, project-scoped auth, Pydantic validation, OpenAPI, error handling, health/readiness routes; API runs locally |
| M2. Database and migrations | PostgreSQL schema, Alembic migrations, typed repository interfaces, project/version transactions, stable aliases and evidence metadata |
| M3. File upload and storage | Real upload and retrieval of IFC, docs, schedules and photos, hashing, safe paths, persistent artifact store, access control |
| M4. Document and structured ingestion | CSV/XLSX/email/PDF ingestion for actual fixture inputs; structured provider calls; field source locators and validation |
| M5. Entity linking and review platform | Exact ID matching and constrained candidates; ambiguous matches saved for human review; canonical IDs accessible to geometry and frontend |
| M6. Event and job orchestration | Persisted event log, snapshot assembly, background worker, retry/lease logic, input-version handling, analysis-run storage and restart recovery |
| M7. Reasoning integration | Invoke Devadathan's typed IFC, vision, graph and planning modules from application services; persist their actual outputs; do not duplicate algorithms |
| M8. MCP server | Implement tool schemas/wrappers, independent-client test, authenticated transport, job polling and evidence retrieval |
| M9. Metrics and platform quality | Tool logs, run latency, provider usage/cost, backend tests, API and MCP integration checks, CI |
| M10. Deployment | Dockerfiles, Compose, database/storage volumes, environment secrets, HTTPS, hosted frontend/backend/MCP, smoke test, backups and deployment README |

**Devadathan M R — Product, frontend, 3D and core reasoning backend lead**

Devadathan owns the user-facing product, 3D digital twin, physical demonstration and the remaining backend intelligence. Mathew provides infrastructure and typed integration points; Devadathan implements the actual specialized computational reasoning.

| Task | Deliverable / definition of done |
| --- | --- |
| D1. Product and design | Final UX flows, information architecture, visual identity, coherent dashboard and mobile experience |
| D2. Entire frontend | Next.js pages, inspector, upload/review forms, typed API integration, timeline, findings, evidence and scenario interfaces |
| D3. Real 3D twin and IFC processing | IfcOpenShell geometry import, normalized geometry, glTF/mesh artifacts and entity manifest; Three.js viewer and object selection |
| D4. Spatial engine | Rigid-body planner, rotated/swept collision checks, route outcomes and evidence, tested coordinate mapping |
| D5. Temporal geometry | State transitions, future obstacles, last feasible access windows and consistent timeline visualization |
| D6. Graph and automatic dependency inference | Typed graph projection, rule engine, new conditional dependencies, proof generation and invalidation semantics |
| D7. Anomaly and impact engines | Constraint checks, supported functional dependency propagation, schedule feasibility, CPM and milestone analysis |
| D8. Recovery engine | Counterfactual branch evaluation, verified route/schedule alternatives, bounded ranking; CP-SAT if time allows |
| D9. Field capture | Calibrated object-only image capture, obstacle pose extraction, review overlay and physical model demonstration |
| D10. Evaluation and presentation | Benchmark fixtures/ground truth, algorithm tests and baselines, physical prototype, screenshots/demo video/pitch deck and narrative |

**Shared responsibilities**

| Task | Lead | Collaboration |
| --- | --- | --- |
| Freeze schemas, coordinates, fixture IDs and evidence format | Both | Sign off before coding across the boundary |
| Synthetic Project Atlas dataset | Devadathan | Devadathan authors IFC/geometry and scenarios; Mathew authors compatible procurement files, email and ingestion records |
| Cross-domain schedule/functional rule validation | Devadathan | Both review with a suitable civil/MEP practitioner if available |
| End-to-end integration and regression | Mathew | Devadathan verifies UI/geometry/engine correctness; Mathew verifies API/storage/MCP/deployment |
| Competition README and submission checklist | Mathew | Devadathan prepares pitch/demo; both verify claims, affiliation, provenance and deadlines |
| Final demo rehearsal and blind input test | Devadathan | Mathew operates hosted/MCP components and tests recovery/failures |

### 14.2 Boundary examples: prevent duplicate work

| Need | Devadathan produces | Mathew produces |
| --- | --- | --- |
| IFC upload | `parse_ifc()` with geometry and mesh artifacts | Upload route, artifact repository, job scheduling, persistence and download |
| Live image | `calibrate_observation()` plus frontend capture/review UI | Secure image storage, job invocation, observation persistence and approval API |
| New supplier ETA | Analysis logic consuming normalized ETA event | Email/document parsing, entity match, transactional event and snapshot version |
| New dependency | `discover_dependencies()` returning typed proof/edge | Persist and expose proof/edge, enforce review status, trigger reanalysis |
| Route calculation | `plan_move()` and visual path rendering | API/MCP tool wrapper, job status, trace, result storage |
| Recovery plan | `evaluate_recovery()` and scenario UI | Scenario branch persistence, application service and tool interface |
| Confidence | Domain evidence/algorithm confidence rubric and limitations | Extraction confidence inputs, source provenance, schema and logging |
| Deployment | Frontend build configuration and intelligence dependency needs | Entire local/hosted orchestration, database, secrets, TLS and operational recovery |

Mathew should not wait for the final algorithms to build the application services. Both can use shared test fixtures and explicit temporary contract stubs during development, but remove stubs from production/demo execution. Devadathan should not create a separate database or backend API for the frontend; test intelligence functions directly and connect through the agreed service interfaces.

### 14.3 Integration discipline

- First joint session: commit schema version, IDs, geometry transform, statuses, model/example fixture manifest and API skeleton. Agree what data is authoritative and what is proposed.
- Use feature branches (e.g. `mathew/platform`, `devadathan/reasoning`, `devadathan/frontend`) or smaller scoped branches. Protect main; review cross-contract changes jointly. No secrets in git.
- Share a small golden input/output fixture for each interface. CI should validate Pydantic schemas, JSON examples and frontend types. Updating a contract requires updating fixture tests in the same PR.
- Merge the first vertical slice early: upload/import -> store snapshot -> invoke a real engine -> render result -> retrieve via MCP. Keep a daily working main branch.
- Use a short daily checkpoint to identify blockers and reassign non-core work. Do not wait until the final day to integrate deployment and UI.


---

## 15. Deployment and operations (Mathew)

### 15.1 Deployment target

Deliver both a hosted, usable demonstration and a reproducible local version. Recommended Round 1 hosting: a Linux VM or container host capable of running Docker Compose with persistent storage, enough CPU/RAM for IFC conversion and small geometric searches, and HTTPS. Start with a modest host sized after testing on real fixtures; use hosted model APIs rather than requiring a GPU server. Do not assume that a particular cloud provider's free tier, credit or VM shape is available. Mathew may choose AWS, another VM provider or a suitable container platform based on verified availability, budget and operational limits.

Suggested service layout:

| Service | Responsibility |
| --- | --- |
| `proxy` | TLS, reverse proxy, request limits, same-origin frontend/API routing |
| `frontend` | Next.js production build |
| `api` | FastAPI HTTP service and application layer |
| `worker` | Persistent background jobs, extraction and reasoning |
| `mcp` | MCP endpoint using shared application services |
| `db` | PostgreSQL on private container network with persistent volume |
| `artifacts` (volume) | Persistent IFC, GLB, source evidence and computed artifacts |

A simple single-host deployment with named volumes is adequate for the MVP. A managed DB or object storage adapter is optional if supported. A stateless serverless frontend can be hosted separately, but do not deploy the Python worker, database or IFC artifacts onto an ephemeral environment that cannot preserve state or handle the required computation. Keep CORS/auth and artifact retrieval working across any separate hosts.

### 15.2 Required deployment artifacts

- Dockerfiles with reproducible build and runtime dependencies for backend (including native IFC/OpenCV requirements) and frontend.
- Compose file with DB health check, migrations, services, shared persistent artifact volume, non-public DB port and appropriate restart policies.
- `.env.example` specifying DB URL/credentials, app secret/token, model provider/API key/model ID, artifact root, allowed origin, public URL and log configuration. Secrets are never committed.
- One-command local setup after documented prerequisites, e.g. `docker compose up --build`, with a clear migration and sample-seed flow. Provide the actual commands that work in the final repository.
- HTTPS host configuration; verify remote camera capture, upload and MCP connectivity from a device other than the development laptop.
- API health/readiness and smoke tests; use actual test runs, not just successful container startup.
- Persistent state recovery test: commit event, interrupt worker/container, restart, verify the event, queued job and results survive without duplicate commits.
- DB/artifact backup instructions, cleanup and rollback procedure. For the synthetic demo, create a safe reset/seed command that does not overwrite other projects.
- Deployment notes covering model API costs/limits, estimated infrastructure costs based on actual chosen host, hardware, memory, and supported workload limits.

The hosted URL and the MCP endpoint must be tested before recording the demo. Do not disclose private tokens in public video, deck or screenshots. The local fallback must work without depending on the hosted environment, except for disclosed model API usage; manual or deterministic fixture ingestion must remain possible if that provider is unavailable.

---

## 16. Evaluation and benchmark — PASSAGE-Bench

### 16.1 Goal

Demonstrate that a tool-grounded reasoning architecture discovers valid constraints and avoids unsupported conclusions more reliably than simpler baselines. Measure the actual end-to-end system, not a curated animation or fabricated test results.

| Scenario group | Proposed held-out case count | Expected validation |
| --- | ---: | --- |
| Basic valid movement | 5 | Valid pose path and full footprint checks |
| Narrow openings / physical barriers | 5 | Correct modeled blocker and proof scope |
| Rotation and corner collisions | 5 | Orientation-aware planner outperforms point-only path |
| Future access closures / openings | 5 | Correct feasible intervals and last feasible start |
| Hidden dependencies | 6 | Discover necessary edges and avoid unnecessary edges when alternatives exist |
| Delivery / functional cascades | 5 | Correct affected activities, milestone feasibility and delays under defined calendar |
| Recovery candidates | 5 | Reject infeasible plans; validate proposed alternatives |
| Missing or ambiguous evidence | 5 | Abstain/review rather than invent facts |
| Changed geometry / stale proof / restart | 5 | Recompute or invalidate correctly; durable, idempotent behavior |
| Entity linkage / input extraction | 4 | Correct source linking, date/unit handling and ambiguity flags |
| **Initial proposed total** | **50** | Expand to 80 only after the initial suite is stable |

These are planned cases, not completed cases. Hold out examples that neither the prompt nor the engine developer tuned against. Have the other team member prepare several blind variants; get a construction/MEP practitioner to review the domain assumptions if feasible. Distinguish developer-authored fixtures from independently reviewed cases in the report. Avoid measuring only easy, synthetic examples; include deliberately invalid, ambiguous and boundary-condition cases. Independently verify expected routes/cut cases analytically or with a higher-resolution reference method; define the reference method and its own limitations.

### 16.2 Baselines

1. **LLM + document RAG / direct multimodal prompting:** same source data and explicit task, without deterministic geometric or temporal tools. Compare extraction/decision quality, unsupported claims, cost and latency. State exact prompt/model and allow equivalent context.
2. **Schedule-only CPM:** same schedule with original recorded dependencies, no geometry-derived edges. Compare missing dependency discovery and milestone predictions.
3. **Point-only geometric A*:** same floor obstacles and start/target, ignoring rigid-body orientation/footprint, evaluated against the same expected outcomes.

For each baseline, report only metrics applicable to its capability; avoid misleading comparisons against a system not designed for a particular output. Use matching input conditions and document differences. Separate algorithm-only benchmark time from IFC parsing/model extraction and full workflow time.

### 16.3 Metrics

| Metric | Definition / proposed target |
| --- | --- |
| Modeled feasibility accuracy | Correct result on fully specified reference cases; target >= 95% for supported cases |
| False-feasible count | Declared feasible on known modeled hard blockers; target 0 on test set, not a real-world guarantee |
| Dependency precision and recall | Correct proposed relationships vs reviewed ground truth; report candidate/inconclusive separately |
| Abstention quality | Rate of appropriate review on ambiguous/incomplete input and unnecessary review on fully specified input |
| Calibration / spatial error | Reprojection residual and measured coordinate/size error on known reference markers |
| Schedule accuracy | Task start/finish and milestone error compared with independently calculated reference under same assumptions |
| Recovery validity | Fraction of returned verified candidates satisfying independent rechecks; target 100% on tests |
| Evidence coverage | Actionable findings with accessible, correct source locators and computed traces; target 100% |
| Stale proof handling | Correct invalidation / revalidation on changed inputs; compare incremental and full recompute if implemented |
| Latency | Report median/p95, separate planner, ingestion, whole analysis and MCP overhead; aim for <5 s small pre-indexed route checks |
| Model cost | Actual model IDs, request counts, usage units and estimated cost using provider rates at measurement time |
| Reliability | Successful clean installation, job recovery, idempotency and end-to-end test pass rates |

Report observed values even when targets are not met. Include environment, sample size, date, time limits, model and algorithm versions, failure examples and exclusions. A 100% score on a small authored dataset is not production validation. Do not use confidence scores as accuracy metrics without calibration.

### 16.4 Integration and acceptance tests

P0 test checklist:

- A clean clone plus documented setup runs API, frontend, DB, worker and MCP.
- A valid IFC model is imported and appears in the viewer; invalid input produces a useful error.
- Selecting the same IFC element, PO and schedule record resolves to the same canonical entity ID.
- A changed arrival date is parsed, reviewed if needed, stored as an event, and triggers actual analysis.
- A physically valid pre-closure route is returned and can be inspected in 3D/top-down mode.
- A post-closure blocker is detected with a valid geometry explanation or a clearly marked inconclusive result.
- A newly inferred dependency was not hardcoded into the original schedule; it includes source and computation evidence.
- An alternative verified route prevents an unnecessary hard dependency.
- A changed observation changes the computed geometry, invalidates affected proofs and recomputes relevant results.
- Missing dimensions, unknown entity identity, corrupt documents and timeouts produce review/errors, not fabricated answers.
- A hypothetical scenario does not mutate the current approved world; comparison uses the correct version.
- A duplicate event or job retry does not create duplicate changes; stale results are not displayed as current.
- An independent MCP client calls at least one end-to-end analysis workflow and retrieves real JSON results and evidence.
- After restart, project data, job status, prior version and proof survive.
- Frontend/mobile errors, capture fallback and actual source links work; no secrets or private information in the repo or demo.

---

## 17. Work plan — 1 to 6 December 2026 (IST)

The remaining time is limited. This schedule assumes work starts on the evening of 1 December, with a two-person team. The original submission deadline is 6 December, 11:45 PM IST. Target final upload by **9:00 PM IST on 6 December**, leaving a buffer for portal issues. These are planned milestones, not promises of completion.

| Date | Mathew — backend / deployment | Devadathan — frontend / 3D / reasoning | Joint integration gate |
| --- | --- | --- | --- |
| Dec 1 evening | Initialize repo, FastAPI, DB schema skeleton, contract package, Compose dev setup | Finalize fixture geometry, coordinate convention, UI layout, IFC/geometry and planner skeleton | Agree canonical IDs, model transforms, source schema, initial fixture and API contract; both can run repo |
| Dec 2 | File/artifact service, migrations, basic CSV/email/PDF ingestion, entity matching and sample event persistence | Author/import valid IFC; real viewer; implement orientation-aware planner and basic time-dependent obstacles | Import actual model and records, retrieve shared snapshot, run one real route result |
| Dec 3 | Persistent job worker, versioning, analysis integration, source/evidence APIs and MCP tool skeleton | Dependency discovery, proof records, temporal graph, schedule and impact engine; integrate results into viewer | Main branch detects a hidden dependency on changed ETA; inspect persisted proof in UI/API |
| Dec 4 | Complete MCP tools, auth/review, scenario service, deploy first hosted build, test storage/restart | Recovery candidates, scenario UI, calibrated capture and changed observation workflow; finish core screens | Entire Atlas scenario works through UI and independent MCP client; remote smoke test |
| Dec 5 | Hardening, metrics/cost collection, CI, deployment fixes and local setup documentation | Blind benchmark, bug fixes, physical prototype, polished demo/pitch visuals | Feature freeze after P0 acceptance; independent inputs, restart and evidence tests pass or limitations recorded |
| Dec 6 | Verify hosted URL, README, clean setup, secure config and final repo/tag; assist recording/submission | Final demonstration video, 8–10 slide deck, actual metrics and screenshots, final product checks | Both approve submission claims and complete portal upload by internal cutoff |

### Scope-cut triggers

- **End of Dec 2:** If full IFC conversion is problematic, restrict to one supported, team-authored valid IFC model and explicitly documented element classes. Do not replace it with a fake manually drawn viewer while claiming generic IFC ingestion.
- **End of Dec 3:** If the spatial/temporal dependency pipeline is not working, stop developing secondary screens, complex graph visuals, advanced OCR and optional models. Fix the core.
- **End of Dec 4:** If CP-SAT or selective recomputation is incomplete, use verified bounded candidate enumeration and full recomputation for the small sample project. Report the actual method.
- **Dec 5:** Freeze optional features, focus on end-to-end correctness, blind tests, independent MCP operation and hosting.
- **Dec 6:** Do not introduce risky architecture changes. Submit a stable, honestly scoped implementation with documented limitations.

---

## 18. Demo and presentation strategy

### 18.1 Five-minute video structure

| Time | Content |
| --- | --- |
| 0:00–0:30 | Hook: a delivery can be on schedule yet physically impossible to install; explain missed dependency |
| 0:30–1:10 | Import and explore actual sample IFC, procurement, schedule and functional records; demonstrate shared asset identity |
| 1:10–2:00 | Show valid modeled route and future site geometry; introduce a revised arrival email or new event |
| 2:00–3:00 | Discover the new dependency, show motion-planning result, proof, evidence and actual cascading schedule impact |
| 3:00–3:50 | Compare recovery branches; show a verified candidate and limitations; perform a changed physical observation |
| 3:50–4:30 | Show independent MCP client calling real tools with structured evidence-backed responses and persisted state |
| 4:30–5:00 | Present actual benchmark results, customer value, integration potential and closing line |

The memorable moment: a judge changes the arrival date or moves a tagged obstruction in the physical model. The system sees a new observation, updates its world, discovers or revalidates a dependency, and changes the route or recovery result. This should be a real computation, not a prerecorded result triggered by a known input. If using edited video for clarity, do not conceal slow or failed processing when reporting performance.

### 18.2 Physical demonstration kit

Use a small calibrated tabletop construction model made of foam board/cardboard, removable walls, at least one turn, equipment blocks with known dimensions, four reference markers and tagged obstacles. Choose a consistent documented scale and camera angle. Build a genuine matching IFC fixture. Demonstrate only object/environment capture and avoid people in the image. A low-cost physical model is preferable to buying unnecessary wearable devices or building custom electronics. ESP32 status indicators are optional decoration, not a core requirement.

### 18.3 Proposed 9-slide deck

1. Title and one-line thesis: **On time doesn't mean it can get there.**
2. Construction problem and user: missing physical dependencies across disconnected systems.
3. Project Atlas scenario: individually valid plans become incompatible.
4. PASSAGE product: five views, one living reasoning twin.
5. Signature innovation: automatic spatial dependency discovery and proof.
6. Architecture: multimodal evidence, temporal graph, geometric/constraint engines and MCP.
7. Demonstrated workflow and recovery options with real screenshots.
8. Actual evaluation results, failure cases, cost/latency and trust boundaries.
9. Kaya integration potential, customer/business direction, team and next milestones.

Avoid unsupported savings statistics, promised win probabilities or claims of worldwide novelty. Clearly distinguish completed features from future work.

---

## 19. Commercial and post-hackathon roadmap

### 19.1 Business direction

PASSAGE could evolve into an enterprise B2B decision-support engine for mission-critical construction logistics and installation coordination, integrated with existing construction/procurement platforms rather than replacing them. Potential customers include general contractors, data center owners, MEP coordinators and industrial construction firms. Potential pricing models include per-project SaaS, usage-based agent API licensing or private deployment. These are hypotheses, not verified willingness to pay or revenue projections.

The initial validation question is narrow: would a planner or procurement manager use PASSAGE's evidence-backed move-in constraint early enough to change a delivery or construction sequence? Interview practitioners, observe existing workflows, collect appropriately authorized non-sensitive case examples, and validate both the impact and the cost of obtaining accurate geometry.

### 19.2 Expansion if selected for the finals

- Strengthen real IFC imports, model revision handling and a broader set of supported footprints.
- Improve spatial search and explicit infeasibility certificates; add richer calibrated observations.
- Improve dependency precision, proof invalidation and incremental graph processing.
- Expand functional compatibility and commissioning rules only with domain review.
- Improve CP-SAT optimization, calendars, multiple equipment moves and optional uncertainty simulation.
- Expand blind benchmarks, independent review and actual practitioner feedback.
- Test Amber interoperability against any interfaces or evaluation environment provided by Kaya; do not assume private access.
- Improve private deployment and local model options where appropriate.

Longer term, a richer world model could support commissioning readiness, procurement substitutions, installation validation, pre-concealment inspections, multi-floor logistics and planning across multiple projects. These remain out of Round 1 scope.

---

## 20. Known risks, assumptions and trade-offs

| Risk | Mitigation |
| --- | --- |
| Project is too broad for two people in five days | Anchor the build to one end-to-end move-in conflict; P0/P1/P2 priorities and scope-cut triggers |
| Existing 4D BIM systems overlap | Demonstrate automatic dependency discovery, versioned proofs and agent-callable correction; do not overstate novelty |
| BIM import is complex | Limit P0 to valid supported IFC elements and documented units/transforms; expose review for unsupported cases |
| Spatial measurements are inaccurate | Calibrated known markers, conservative margins, measurement error logging, abstention |
| Planner gives a misleading no-path result | Distinguish search failure from a supported modeled blocker; explicit search limits and route coverage |
| Functional rules require expert knowledge | Use explicitly supplied relationships; practitioner review when available; never infer physical connectivity from proximity |
| Scheduling assumptions too simple | Report calendar/resource limitations, infeasible plans and verified alternative scenarios |
| Hallucinated supplier/product/evidence | Deterministic source IDs, constrained extraction and review; clearly label synthetic fixtures |
| Multi-module integration delays | Contract freeze, same repository, early vertical slice, shared test data and continuous integration |
| Hosting / API limits | Early deployment, bounded jobs, reproducible local fallback, measured costs, provider errors and retry policy |
| Security/privacy issues | Non-sensitive synthetic data, authorized project scope, no recordings of people, secure secrets and uploads |
| Demo overclaims | State exactly which parts are implemented, tested, simulated, limited or future work |

The major design decisions made in this document are the single authoritative PostgreSQL store with NetworkX projection, modular Python backend, one MCP server, planar P0 motion planning, calibrated marker-based field capture and narrow Atlas scenario. These are implementation recommendations selected to fit the team and deadline, not requirements imposed by Kaya. Review and change them jointly if the actual implementation proves a different approach is necessary; preserve the product's signature capability and trust requirements.

---

## 21. Definition of done for Round 1

- [ ] One coherent product: actual imported model, project records and observations linked through canonical identities.
- [ ] Real orientation-aware spatial reasoning and future access-window analysis.
- [ ] At least one meaningful previously missing dependency discovered from geometry and project context, with real evidence and a reproducible proof.
- [ ] Actual impact propagation and at least two evaluated recovery candidates, with explicit unresolved conditions.
- [ ] Actual calibrated capture or changed object-only observation workflow, with validation and re-analysis.
- [ ] Professional frontend with 3D/plan view, timeline, evidence, findings, graph/inspector and scenario comparison.
- [ ] Real backend persistence, versioned records, review states, event processing and restart recovery.
- [ ] Working MCP server independently tested; structured, source-backed responses with confidence and human escalation.
- [ ] Clean local setup and hosted deployment verified; no leaked keys or unauthorized access.
- [ ] Actual evaluation results and limitations documented, including named model(s), runtime, costs and supported inputs.
- [ ] Public/project repository in compliance with contest and licensing requirements, README, provenance, architecture and setup notes.
- [ ] Five-minute-or-shorter demo and 8–10 slide pitch deck showing actual completed features.
- [ ] Correct names, affiliations, division and chosen Track 02 problem; both teammates review all claims and submit before deadline.

A complete, tested vertical slice is a better submission than a long list of unfinished features. Do not describe any unchecked requirement as complete. If scope must be reduced, document the missing work and keep the central demonstration correct.

---

## 22. References and source guidance

### Official challenge

- [Kaya AI Grand Challenge — main challenge page and requirements](https://kaya-ai-grand-challenge.devpost.com/), accessed 1 December 2026.
- [Official rules](https://kaya-ai-grand-challenge.devpost.com/rules), accessed 1 December 2026.
- [Official schedule](https://kaya-ai-grand-challenge.devpost.com/details/dates).
- The team's earlier research on Edition 1 winners and finalists is useful competitive context but incomplete. Verify any specific historical claims before including them in a public deck.

### Research and prior art to review

These links were identified in the preceding concept-development discussions. They are research leads, not a claim that their methods were reproduced in PASSAGE. Review the original papers and cite accurately in the final presentation.

- [Cell-Based Transport Path Obstruction Detection for 4D BIM Construction Planning](https://doi.org/10.1061/%28ASCE%29CO.1943-7862.0001583).
- [Knowledge graph-based data integration system for digital twins of built assets](https://doi.org/10.1016/j.autcon.2023.105109).
- [From data to knowledge: Construction process analysis through continuous image capturing, object detection, and knowledge graph creation](https://doi.org/10.1016/j.autcon.2024.105451).
- [Bentley iTwin developer platform](https://developer.bentley.com/), relevant existing digital twin technology.

### Technical documentation entry points

- [IfcOpenShell](https://docs.ifcopenshell.org/)
- [Model Context Protocol documentation](https://modelcontextprotocol.io/)
- [Official MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)
- [FastAPI](https://fastapi.tiangolo.com/)
- [PostgreSQL](https://www.postgresql.org/docs/)
- [NetworkX](https://networkx.org/documentation/stable/)
- [Shapely](https://shapely.readthedocs.io/)
- [OpenCV](https://docs.opencv.org/)
- [Google OR-Tools](https://developers.google.com/optimization)
- [Three.js](https://threejs.org/docs/)
- [React Three Fiber](https://r3f.docs.pmnd.rs/)
- [Next.js](https://nextjs.org/docs)
- [Docker Compose](https://docs.docker.com/compose/)

Technical references are starting points; select and test compatible actual package versions. For every dataset, manufacturer datasheet, source photo, model, or external sample used in the final repository, record its provenance, URL where applicable, license/permission, revision and any modifications in `docs/data-provenance.md`. Clearly mark original team-authored fictional records.

---

## 23. Final product identity

**PASSAGE is not a BIM viewer with a chatbot. It is not a generic supply-chain risk dashboard. It is not an engineering approval system.**

It is a contextual construction reasoning agent that converts disconnected physical and digital project data into a shared, temporal world model, discovers previously hidden constraints, computes their consequences and evaluates corrective plans with transparent evidence.

**Core demonstration:** a change in procurement or site reality creates a conflict the existing schedule cannot see. PASSAGE discovers the missing physical dependency, proves it within its modeled assumptions, traces the consequences and proposes a verified recovery branch. Amber can invoke this reasoning through MCP.

**Team ownership:** Mathew owns backend platform, ingestion, persistence, integration, MCP and deployment. Devadathan owns frontend, product, 3D/IFC, calibrated capture and the remaining backend reasoning engines, with evaluation and demo leadership. Both share contracts and end-to-end verification.

> Construction schedules know when things happen. Digital twins know where things are. PASSAGE reasons about what becomes impossible when those two worlds collide.
