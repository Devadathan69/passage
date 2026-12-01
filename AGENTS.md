# Working in PASSAGE

Read [idea.md](idea.md) in full before changing this repository. It is the primary specification. Check [TASKS.md](TASKS.md) for dependencies and acceptance criteria. Keep the project runnable through the normal entry points in [README.md](README.md).

## Ownership

| Owner | Primary directories and responsibilities |
| --- | --- |
| Mathew Joseph | `backend/passage/api/`, `application/`, `persistence/`, `ingestion/`, `providers/`, `storage/`, `worker/`, `mcp/`, `backend/alembic/`, `backend/tests/platform/`, `infra/`, CI, Docker and deployment. Own authorization, durable events and jobs, artifact access, extraction, entity resolution, service integration, HTTPS, backups and operations. |
| Devadathan M R | `frontend/`, `backend/passage/intelligence/`, `backend/tests/intelligence/`, `benchmarks/`. Own product, frontend, IFC and 3D, calibrated capture, graph, spatial and temporal reasoning, dependency proofs, anomalies, impact, recovery, prototype and pitch. Mathew owns the frontend Docker deployment file. |
| Both | `idea.md`, `backend/passage/contracts/`, `docs/contracts.md`, `data/atlas/`, `backend/tests/integration/`, dependency versions and end-to-end validation. Both review contract changes before merging. |

## Boundary rules

- Preserve existing teammate changes. Scope changes to the assigned task and interfaces.
- Pass immutable, validated project snapshots into computational modules. The application services assemble snapshots, enforce access, write outputs and handle retries.
- Share canonical project-scoped IDs, explicit world versions, UTC times, SI units and source locators between all five views. Preserve baseline, planned, observed, inferred and hypothetical states.
- Use PostgreSQL for authoritative state, NetworkX for computed graph projections and one MCP server calling the application layer.
- Attach evidence, limitations and review state to actionable claims. Treat proposed or hypothetical changes as reviewable. Engineering decisions require qualified human approval.
- Surface unfinished capabilities and incomplete evidence explicitly. Keep benchmark and synthetic fixtures separate from runtime conclusions.
- Use only authorized inputs. Keep secrets and person-identifying records out of the repository, tooling logs and demo.
