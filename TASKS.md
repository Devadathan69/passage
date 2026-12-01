# PASSAGE work plan

The task IDs and owners follow [idea.md](idea.md). P0 is the working Round 1 slice. P1 tasks follow that slice. "Phase 0" indicates which foundations already exist. Dependencies below refer to integration order. Each developer can start with the v1.0 contracts and fixtures.

## Mathew Joseph — Platform and deployment

| ID | Priority | Dependencies | Deliverable and acceptance criteria |
| --- | --- | --- | --- |
| M1 | P0 | Shared v1.0 contracts | Complete FastAPI routing, project membership, authorization and validated errors. Phase 0 creates, lists and retrieves projects, provides health checks and advertises reserved operations. Accept when cross-project access is rejected through both REST and MCP, validation errors are safe, and OpenAPI matches behavior. |
| M2 | P0 | M1, shared identities and evidence shapes | Expand Alembic and repositories from the projects table to aliases, facts, evidence, version records and review state. Accept when clean upgrade and transactional version commits work, duplicate aliases are checked within their project, and conflicting updates preserve prior state. |
| M3 | P0 | M1, M2 | Add durable artifact registration, content hashing, upload size/type limits and scoped retrieval atop the filesystem adapter. Accept with a real IFC and source file upload, checksum verification after restart and rejected cross-project or invalid access. |
| M4 | P0 | M3, Atlas sources | Implement CSV, XLSX, email and supported PDF ingestion with structured extraction and versioned source locators. Accept when the revised Atlas ETA is parsed from its actual source, malformed inputs yield review or errors, and the fixture path can run with the Gemini provider disabled. |
| M5 | P0 | M2, M4, D3 | Link normalized records to canonical asset IDs and persist ambiguity for review. Accept when `ASSET-UPS-01` resolves across IFC, purchase line, schedule and known observations, with no silent merges or cross-project links. |
| M6 | P0 | M2, M4, M5 | Implement event/snapshot commits and PostgreSQL job leasing, progress, retries and run persistence. Accept when duplicate events are idempotent, version conflicts return 409, interrupted work can resume, and stale results stay marked historical. |
| M7 | P0 | M3, M6, D3–D8 | Assemble typed inputs, invoke Devadathan's engines and persist real results with evidence and run versions. Accept when a changed Atlas ETA triggers the vertical slice and REST returns its recorded run, proof IDs and limitations. |
| M8 | P0 | M1, M6, M7 | Wire real reasoning, job and evidence MCP tools using the same services as REST. Phase 0 already supports `get_project`. Accept when an independent client runs the workflow, polls durable state and retrieves equivalent structured evidence over authenticated transport. |
| M9 | P0 | M1, M6–M8, D10 | Collect job and tool audit actions, latency and actual provider usage. Extend CI with contract, platform and restart regressions. Accept when a clean PR run reports reproducible tests, integration logs and model IDs or explicit disabled status. |
| M10 | P0 | M1, M3, M6, M8, M9 | Finish reproducible deployment with persistent PostgreSQL/artifacts, HTTPS, restricted access, backup and rollback. Accept after an independent-device web/MCP smoke and a tested restore into isolated volumes. |

## Devadathan M R — Frontend, 3D and intelligence

The current implementation, runnable commands and remaining acceptance gates are tracked in [Devadathan's workspace](docs/devadathan.md). The rows below retain the original acceptance criteria.

| ID | Priority | Dependencies | Deliverable and acceptance criteria |
| --- | --- | --- | --- |
| D1 | P0 | Shared evidence and trust model | Design user flows, visual identity, desktop twin workspace and mobile capture. Accept when a planner can navigate from an affected asset to its evidence, uncertainty and proposed action. |
| D2 | P0 | D1, M1, M7 | Implement viewer integration, timeline, graph, findings, evidence, review and scenario surfaces. Phase 0 covers project browsing and backend state. Accept when UI uses persistent versions and covers loading, empty, error, stale and access states. |
| D3 | P0 | Shared frame and fixture IDs, M3 | Author the valid Atlas IFC, import with IfcOpenShell, preserve units/placements/GlobalIds, emit mapped mesh artifacts and render selectable geometry. Accept when one known IFC asset links to the same canonical record and its render/planning dimensions agree. |
| D4 | P0 | D3, equipment contracts | Implement bounded orientation-aware rigid-body search and swept collision validation. Accept on valid, blocked and rotation-sensitive cases, with explicit modeled coverage and separate bounded search failure. |
| D5 | P0 | D3, D4, M6 | Implement time-specific geometry and movement windows. Accept when planned changes affect visual and computational geometry consistently, and the entire move fits inside a feasible window. |
| D6 | P0 | D4, D5, shared graph semantics | Project active relationships with NetworkX. Discover and invalidate evidence-backed dependencies. Accept when a hidden dependency is proposed with before/after proof, a valid alternative avoids an unnecessary edge, and changes mark the relevant proof stale. |
| D7 | P0 | D5, D6, activity and relationship contracts | Implement anomaly checks, schedule feasibility and cascading impact. Accept when a revised ETA yields computed task/milestone effects, cycles and infeasible windows are explicit, and functional links follow supported directions. |
| D8 | P0, CP-SAT P1 | D4–D7, M6 | Compare isolated recovery candidates with explicit objectives and constraints. Accept when at least two candidates are evaluated with the same checks, only verified candidates are ranked, and the authoritative version stays intact. |
| D9 | P0 | D3, M3, M6 | Build the calibrated tabletop and object-only capture flow. Accept when a changed tagged obstacle produces a reviewable geometry proposal, and missing tags or excessive residuals request review. |
| D10 | P0 | D2–D9, M8, M9 | Build blind fixtures, measure actual benchmark outcomes, prepare the physical demo, video and 8–10 slide pitch. Accept when the demo reacts to an independent changed input and the submission reports observed performance and limits accurately. |

## Shared integration gates

1. Review v1.0 project IDs, fixture tags, evidence locators and the metre coordinate transform.
2. Link and retrieve the authored IFC, PO and asset records through one canonical ID.
3. Verify the changed ETA through an actual geometry result, proof and schedule impact before polishing secondary screens.
4. Verify a changed observation, hypothetical recovery, independent MCP call and restart recovery before final rehearsal.
