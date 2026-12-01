# Deploy and operate PASSAGE

Mathew owns deployment. The local baseline uses Python 3.11 (3.12 supported by the declared backend range), Node.js 22 LTS (minimum 22.13), PostgreSQL 18, Docker Compose and the official MCP Python SDK 1.x maintenance line. The Dockerfiles use Debian Bookworm images for the app processes and the PostgreSQL Alpine image. Exact dependency pins are in `backend/requirements/*.lock` and `frontend/package-lock.json`.

The production build uses Next.js Webpack. This keeps the build independent of Turbopack's local TCP connection to the PostCSS worker, which the Windows execution environment restricted during validation.

## Local operation

`docker compose up --build -d --wait` starts the database and runs Alembic before API, worker and MCP startup. The API, web and MCP ports are published on loopback. `docker compose down` retains the named PostgreSQL and artifact volumes. Read container state with `docker compose ps -a` and service logs with `docker compose logs api worker mcp`.

The backend defaults to disabled project access. Local Compose opts in via `PASSAGE_ALLOW_LOCAL_PROJECT_ACCESS`. If `PASSAGE_APP_SECRET` is set, REST and MCP HTTP require its bearer header for project operations. The browser shell does not carry the backend secret. The stdio process is trusted within the launching environment. Hosted identity and project membership are M1 deliverables. Keep all write-enabled Phase 0 services on loopback.

Use `backend/requirements/intelligence.lock` for native geometry, including IfcOpenShell, Shapely, trimesh, NumPy and headless ArUco OpenCV. In Compose, set `PASSAGE_BACKEND_LOCK=intelligence.lock` and rebuild. OR-Tools is available through `optimizer.lock`. Keep the base and optional lock files aligned with `pyproject.toml`.

## Hosted milestones

1. Choose a Linux host and wire persistent database and artifact storage. Size it after measuring real IFC workloads.
2. Configure host-managed secrets, authenticated project access, upload limits and HTTPS using Caddy or Nginx. Serve the frontend over HTTPS for approved object-only camera capture.
3. Set the browser API URL at build time and restrict API origins and allowed MCP hosts. Keep PostgreSQL on the private network.
4. Apply and verify migrations, restart recovery, authenticated MCP tool calls and independent-device smoke tests.
5. Schedule encrypted database and artifact backups and verify restoration into separate volumes. Track actual infrastructure and model usage costs.

A hosted release and operational hardening are scheduled for M10. No hosted endpoints or model credentials are required for Phase 0.
