# Evaluation

## Results from the authored fixtures

Recorded 1 December 2026 on Windows with Python 3.11.9 and Shapely 2.1.2. The [gate results](../benchmarks/baselines/analytic-gates.json) include the input hash, sizes, expected outcomes, actual outcomes and per-case runtime.

| Test | Observed outcome | Scope |
| --- | --- | --- |
| Rectangular-envelope planner | 48/48 matched, zero false-feasible results | Six envelopes, eight centered gate widths on a level floor. The expected label compares the minimum envelope with a separating wall aperture. A straight path establishes the feasible case. |
| Point-only A* | 21 blocked cases reported reachable | Identical start, goal and obstacles on a 0.25 m grid. Its state is a point. |
| Missing height or evidence | Both cases returned inconclusive | Two single-input omissions. |
| Planner latency | Median 1.067 ms, p95 1.238 ms | Recorded run on the straight-gate family. IFC import and end-to-end workflow are timed separately from this number. |
| Recorded-only CPM | Revised world projected a 24 December 00:00 IST finish | Same delivery and activities, only the recorded dependencies. |
| Geometry-conditioned CPM | Fixed closure made the revised schedule infeasible. The projected finish is empty. | Computed move-before-partition proposal. Both CPM runs gave 18 December 08:00 IST for the original plan. See the [comparison](../benchmarks/baselines/atlas-schedule.json). |

The regression tests also exercise a lattice detour, mid-rotation collisions, timeout and exhaustion, a later reopening, an alternate route, stale proofs, review-gated observation geometry and isolated recovery. The calibration tests use generated images. Real tabletop accuracy, independently authored cases, the LLM-only baseline, hosted latency and restart durability still need measurements.

Run `python -m benchmarks.run --output var/gate-results.json` and `python -m benchmarks.schedule --output var/schedule-results.json` from the repository root. The [workspace guide](devadathan.md) covers dependencies. The [blind runner](../benchmarks/fixtures/README.md) accepts unlabeled inputs and scores sealed predictions in a separate step.

## System evaluation

The platform checks cover interface shapes, JSON Schema and TypeScript exports, Atlas source hashes, API errors, PostgreSQL persistence and the renderer coordinate transform. The Compose smoke workflow exercises REST and MCP project lookup against shared storage.

PASSAGE-Bench will evaluate outcomes on held-out movement, access window, dependency, cascade, recovery and missing-evidence cases. Keep ground truth separate from project inputs. For model feasibility, record orientation, swept footprint bounds, clearance, starting pose, supported route coverage and search limits. Compare impact against independently calculated dates under the same calendar and precedence assumptions.

Report false-feasible count, dependency precision and recall, abstention, calibration error, schedule error, recovery validity, evidence coverage, invalidation, runtime, model usage and restart behavior where applicable. Record cases, algorithm and model versions, fixture revisions, time limits and measured failures.

## Separately authored synthetic motion cases

A separate Codex agent designed and labeled five analytic cases without seeing the planner source or executing it. PASSAGE froze the input SHA-256, ran prediction and then scored against the separate key. The local run matched 5 of 5 labels. The cases cover distinct modeled geometry conditions and review for unverified coverage. They supplement the centered gate family and require independent practitioner and physical validation before any field claim.

Inputs, answer key, predictions and derivations are supplied in the [held-out motion fixture](../benchmarks/fixtures/heldout-motion/notes.md). This run used the reasoning code at `c25ec15`.

```bash
export PYTHONPATH=backend
python -m benchmarks.blind predict benchmarks/fixtures/heldout-motion/cases.json /tmp/passage-heldout.json
python -m benchmarks.blind score /tmp/passage-heldout.json benchmarks/fixtures/heldout-motion/key.json
```

The [physical-capture measurement harness](../benchmarks/physical_capture/README.md) records calibration and model-space error against ruler measurements for supplied photographs. Original photographs and measured accuracy remain pending.
