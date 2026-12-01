# Devadathan's workspace

Open **Project overview → Open Atlas twin**. The synthetic replay uses a checked-in export of the IFC importer, motion planner, dependency, schedule and recovery engines. It runs with the model provider disabled. Choosing a project on the overview opens the separately scoped live API path.

## Run the product

From `frontend/`, run `npm ci` on a clean clone, then `npm run dev`. Open `http://localhost:3000/twin?example=atlas`. Choose **v0 · Original ETA**, select the UPS in Plan or 3D, then switch to **v1 · Revised ETA**. Select **14 Dec, 08:00** in Site state. Follow the findings to their proposed dependency, evidence and recovery comparison. All displayed times use Asia/Kolkata.

The Python examples below run from the repository root after activating a Python 3.11 virtual environment. Install `python -m pip install -r backend/requirements/dev.lock`. Set `$env:PYTHONPATH = "backend"` in PowerShell, or `export PYTHONPATH=backend` on Linux/macOS.

```text
python -m benchmarks.workspace
python -m benchmarks.workspace --arrival 2026-12-12T08:00:00+05:30 --output var/earlier.json
python -m benchmarks.workspace --glb var/atlas.glb
python -m benchmarks.run --output var/gate-results.json
python -m pytest backend/tests/intelligence backend/tests/integration/test_contracts.py backend/tests/integration/test_atlas.py
```

The default export gives the frontend the original and revised worlds. The CLI accepts `--width-m`, `--arrival` and `--closure` for hypothetical comparisons. Changed runs default to `var/atlas-scenario.json`. Choose **Open a recomputed Atlas run** in the twin or recovery view and load the exported JSON. The browser keeps the imported file in this session. Original procurement bytes remain available, and each set of overrides carries its own source. No command commits an event to PostgreSQL.

## Work by task

| ID | Available in this checkout | Acceptance still open |
| --- | --- | --- |
| D1 | Responsive project workspace, canonical asset selection, evidence links and recovery inspection. Keyboard-selectable records and mobile camera/file selection. | Planner usability feedback. |
| D2 | Versioned twin, plan and orbiting 3D, timeline, dependency and proof inspector, findings, procurement, recovery comparison and source excerpts. Live snapshot, artifact, analysis and scenario clients handle errors and mismatches. | Integration with Mathew's authenticated artifact, review, job and result services. |
| D3 | Authored IFC4 with a real wall void, local placements, 11 tessellated product meshes, stable GlobalIds and fixture identity bindings. GLB export and unit/frame checks. | Platform upload, persistence and authorized live retrieval (M3/M7). |
| D4 | Swept rigid-body routing, SE(2) lattice detours, modeled height and floor checks, full-floor cut certificates and separate bounded-search outcomes. | Additional floor types and independently authored hard cases. |
| D5 | Effective-time solids, approved observation footprints, full-duration access windows and a shared state for the fixture timeline. | Persisted event replay with M6. |
| D6 | Directed NetworkX projection, normalized schedule edges, alternative-route, reopening and cycle checks, proposed evidence-backed precedence and proof invalidation. | M7 stores and retrieves proof history. |
| D7 | Constraint findings, supplier availability, continuous-day scheduling, fixed dates, milestone/float fields and explicitly directed prerequisite propagation. | Broader calendars and field validation. |
| D8 | Source-bounded arrival and partition changes, independent branch evaluation, verified-only ranking and approval requirements. | Live scenario service. CP-SAT, arbitrary geometric edits and resource optimization are outside this slice. |
| D9 | Printable 1:50 board, four-marker calibration, mobile photo selection, original-image digest, held-out residual check, review overlay and reanalysis test using generated images. | Two original photographs and physical accuracy measurement. |
| D10 | Developer-authored analytic benchmark, point-only A* and recorded-only CPM comparisons, separate blind prediction and scoring, a 49-second captioned software walkthrough and nine-slide editable pitch. | Independent answer keys and blind cases, physical footage, model-only baseline, hosted MCP footage and final rehearsal. |

## Review materials

The [49-second walkthrough](demo/PASSAGE-Atlas-walkthrough.mp4) shows the actual synthetic workspace and the modeled cut. The [nine-slide pitch](demo/PASSAGE-Atlas-review.pptx) includes the geometry, source-linked proposal, recovery options and the measured gate results. Both describe the software demonstration. Add original tabletop and authenticated client footage after those checks pass.

## Interface handoff for Mathew

The ten public Python functions retain their Phase 0 signatures. Install the intelligence lock on worker images before invoking them. Use a snapshot from one project and world version. Supply exact IFC GlobalId-to-canonical UUID bindings and explicit complete-storey coverage to `parse_ifc`. Register returned evidence and store `glb_bytes(result.meshes)`; set `manifest.model_artifact_id` only after registering the actual GLB. The fixture uses an explicitly mapped floor and a movement definition, including source evidence and a separately supplied height limit.

`run_analysis` returns finding records, dependency proofs, the impact schedule and source references. `evaluate_recovery` accepts explicit, source-backed permission windows. `calibrate_observation` returns a reviewable proposal. The observation changes the geometry projection only after approval. The application owns durable versions, approvals, runs, job leases and artifact access. The fixture exporter exercises the same functions offline.

See [contract additions](contracts.md), [evaluation](evaluation.md), and the [capture instructions](../data/atlas/captures/README.md).
