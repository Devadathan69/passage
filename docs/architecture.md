# PASSAGE architecture

Three Python processes share one application and contract package. FastAPI and MCP resolve the caller's project role before reading data or requesting work. The worker claims durable jobs from PostgreSQL and calls the same typed Python reasoning engines used by the Atlas replay. The Next.js workspace reads REST and validates its responses with Zod.

```mermaid
flowchart TD
    Web["Next.js workspace"] --> API["FastAPI"]
    Client["MCP client"] --> MCP["MCP server"]
    API --> Service["Project application services"]
    MCP --> Service
    Service --> DB["PostgreSQL"]
    Service --> Artifacts["Artifact volume"]
    Worker["Job worker"] --> DB
    Worker --> Artifacts
    Worker --> Engines["Reasoning modules"]
    Service --> Engines
```

- **PostgreSQL** stores project membership, immutable snapshots and events, artifact metadata, jobs, and derived records. Canonical aliases and evidence are checked at publication. The predicted and approved states are separate records.
- **Files** are stored atomically under SHA-256 keys and retrieved through project-scoped artifact IDs. Uploads are checked against supported kinds and formats. IFC import writes a GLB and binds it to the same versioned geometry the planner uses.
- **Worker** claims each job with an expiring lease. Results are prepared outside write transactions. Lease validation, snapshot publication, and output recording share a transaction. A newer version keeps prior runs available as historical.
- **Ingestion and review** retain the source and locator for extracted evidence. An unresolved identity pauses the job for review. Field calibration produces a proposal, and an accepted photo review publishes an observation. Hypothetical recovery reads a parent version and stores its result without advancing that version.
- **REST and MCP** use the same application services. The official SDK client smoke compares the saved job, proof and discovery across transports.

The explicitly selected synthetic Atlas replay still reads its checked-in export. The live workspace reads a stored snapshot and can open a pinned analysis run using the URL produced by the Atlas smoke script.
