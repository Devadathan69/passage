# PASSAGE — The Living Reasoning Twin

PASSAGE joins site geometry, procurement, construction schedules, functional relationships and observations in one versioned world model. Its first case is finding hidden equipment move-in dependencies in Project Atlas. See [idea.md](idea.md) for the complete product specification and [TASKS.md](TASKS.md) for the developer plan.

The workspace includes PostgreSQL-backed project metadata, a read-only MCP project lookup and an authored Atlas IFC. Open **Project overview → Open Atlas twin** to inspect the computed synthetic replay, route states, proposed dependency, supplier evidence and recovery comparisons. Devadathan's [setup and task status](docs/devadathan.md) describes how to rerun the engines with changed inputs. Durable analysis publishing and hosted integration belong to Mathew.

## Start locally

Use Docker with Compose v2 or newer. Run from the repository root. The services bind to loopback on the host. The default configuration uses synthetic local data and does not require an AI API key.

**Windows PowerShell**

```powershell
Copy-Item .env.example .env
docker compose up --build -d --wait
$projectId = python scripts/smoke.py --web http://127.0.0.1:3000
```

**Linux or macOS**

```bash
cp .env.example .env
docker compose up --build -d --wait
project_id="$(python3 scripts/smoke.py --web http://127.0.0.1:3000)"
```

Open [the workspace](http://localhost:3000) and select the created project. Each smoke run creates a fresh project UUID. No seed runs automatically. [Atlas sources](data/atlas/README.md) can be inspected without starting the stack.

| Surface | Local URL |
| --- | --- |
| Web | [http://localhost:3000](http://localhost:3000) |
| FastAPI docs | [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) |
| Liveness and readiness | [Liveness](http://127.0.0.1:8000/healthz), [readiness](http://127.0.0.1:8000/readyz) |
| MCP (Streamable HTTP) | `http://127.0.0.1:8001/mcp` |

The working REST operations are `POST /api/v1/projects`, `GET /api/v1/projects` and `GET /api/v1/projects/{project_id}`. The reserved operations advertise their typed error in OpenAPI and return HTTP 501. The worker starts and waits for the durable queue implementation.

## Develop without containers

Use Python 3.11 and Node.js 22 LTS (22.13 or later). Install PostgreSQL 18 locally and supply an empty database for `PASSAGE_DATABASE_URL`. The database in default Compose is private to its container network. Set `NEXT_PUBLIC_API_BASE_URL` before building a frontend for a different API address. The example settings and matching CORS origins are in [.env.example](.env.example).

**Windows PowerShell**

```powershell
Copy-Item .env.example .env
python -m venv backend/.venv
$python = (Resolve-Path backend/.venv/Scripts/python.exe).Path
& $python -m pip install --no-deps -r backend/requirements/dev.lock
& $python -m pip check
Push-Location backend
& $python -m alembic upgrade head
& $python -m uvicorn passage.api.main:app --reload --no-access-log
```

In a separate PowerShell from the repository root:

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

**Linux or macOS**

```bash
cp .env.example .env
python3.11 -m venv backend/.venv
backend/.venv/bin/python -m pip install --no-deps -r backend/requirements/dev.lock
backend/.venv/bin/python -m pip check
cd backend
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m uvicorn passage.api.main:app --reload --no-access-log
```

In a separate shell from the repository root:

```bash
cd frontend
npm ci
npm run dev
```

Run `python -m passage.worker` from `backend/` in the same virtual environment to start the idle worker.

## Check MCP with an independent client

Use a project UUID created by the API. The committed client uses the official MCP Python SDK. Run it with the virtual environment Python from the repository root after installing the backend lock.

```text
python scripts/mcp_smoke.py PROJECT_UUID --url http://127.0.0.1:8001/mcp
python scripts/mcp_smoke.py PROJECT_UUID
```

The first form connects to the running HTTP process. The second launches the module over stdio using the same local database configuration. For an MCP host, set its command to the absolute Python virtual environment executable, args to `["-m", "passage.mcp"]` and working directory to the absolute `backend/` path. A Streamable HTTP client can connect to the local MCP URL above. When testing token access, export `PASSAGE_APP_SECRET` to the smoke client or set its bearer header.

`get_project` reads the same stored metadata as REST. All other MCP tools return a structured `NOT_IMPLEMENTED` error for their typed input until their application services are connected.

## Team and checks

Read [AGENTS.md](AGENTS.md) and [CONTRIBUTING.md](CONTRIBUTING.md) before opening a PR. Mathew owns platform, persistence, MCP and hosting. Devadathan owns frontend, IFC, capture and computational reasoning. Both review [the v1.0 contracts](docs/contracts.md) and integration changes.

The [architecture](docs/architecture.md), [deployment](docs/deployment.md), [evaluation](docs/evaluation.md) and [data provenance](docs/data-provenance.md) docs describe the development boundary. There are no model calls or associated usage charges in Phase 0.
