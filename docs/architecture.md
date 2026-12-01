# Phase 0 architecture

The system is a modular monorepo. Three independently started Python processes share one application and contract package. PostgreSQL stores project metadata and the current version. The local artifact store writes bytes to SHA-256 keys on a persistent filesystem volume. The Next.js application reads the REST API with TanStack Query and validates consumed payloads in Zod.

```mermaid
flowchart TD
    Web["Next.js workspace"] --> API["FastAPI"]
    Client["MCP client"] --> MCP["MCP server"]
    API --> Service["Application services"]
    MCP --> Service
    Service --> DB["PostgreSQL"]
    Service -.-> Artifacts["Artifact volume"]
    Worker["Worker process"] -.-> Service
    Service -.-> Engines["Reasoning modules"]
```

Solid paths serve Phase 0 project metadata. Dashed paths indicate integration work. The artifact store and worker can run independently. The worker remains idle until persisted jobs exist, and artifact HTTP access is reserved.

| Boundary | Phase 0 implementation | Planned integration |
| --- | --- | --- |
| REST | Health and readiness, OpenAPI, scoped local project access, create, list, retrieve, structured errors | Membership, uploads, reviews, imports, events and run polling |
| PostgreSQL | SQLAlchemy metadata and one Alembic revision; project creation starts at world version 0 | Facts, aliases, relationships, event/snapshot transactions, jobs and immutable proofs |
| Artifact storage | Local content-addressed, atomic file publication | Artifact rows, access control, size/type checks and authorized retrieval |
| Worker | Independent, signal-aware idle process | Transactional claiming, leases, idempotency, retries and durable results |
| MCP | SDK stdio and Streamable HTTP, real `get_project` | Analysis tools, job polling and evidence retrieval |
| Intelligence | Pure Pydantic input and result boundaries independent of transports and persistence | IFC/capture, NetworkX projection, motion and temporal reasoning, proofs, impact and recovery |
| Frontend | Accessible shell with typed project browsing and backend readiness | IFC visualizer, dependency graph, timelines, capture, evidence and scenario comparisons |

Physical, procurement, temporal, functional and observed views use a shared project identity and world version. Observations retain effective and recorded times. Inference and hypothetical evaluation return proposals, and the application layer controls review and persistence.
