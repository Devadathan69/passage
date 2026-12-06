# PASSAGE — The Living Reasoning Twin

PASSAGE joins site geometry, procurement, construction schedules, functional relationships and observations in one versioned world model. Its first case is finding hidden equipment move-in dependencies in Project Atlas. See [idea.md](idea.md) for the complete product specification and [TASKS.md](TASKS.md) for the developer plan.

PASSAGE imports the authored Atlas IFC, persists source files and project versions, and serves the worker’s analysis over REST and MCP. Open **Project overview → Open Atlas twin** for the bundled synthetic replay and recovery comparisons. Use the live Atlas commands below to submit the revised supplier email and retrieve its recorded dependency proof. [Reasoning setup](docs/devadathan.md)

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

## Onboard a new project

Use **Project overview** to create a live project, upload an IFC and supported documents, and choose the storey. Preflight shows model identities and coverage limitations. The job list opens successful imports in the twin and provides source review for ambiguous inputs. See the intake guide for CSV and XLSX layouts, datasheet labels and movement setup. [Project intake guide](docs/project-intake.md)

## Import a project dataset

Open **Datasets**, choose a project, and select **Import dataset**. Choose a folder to preserve its relative paths, or select individual files. Once the transfer completes, the worker catalogs the sources and builds their model and dependency views. The **Sources**, **Digital twin**, and **Dependencies** tabs share the same selection and evidence links.

For a large local directory, the CLI saves a receipt so a repeated command can resume an interrupted transfer. The API and worker must be running.

```bash
python scripts/import_dataset.py /path/to/project-folder \
  --name "S1 Project" --timezone Europe/Amsterdam --receipt var/s1-import.json
```

Use `--project PROJECT_UUID` for an existing project and `--api URL` for a different authorized API. Uploads have no default per-file byte cap. `PASSAGE_ARTIFACT_MAX_BYTES` sets a deployment-specific cap when needed. Unknown formats are preserved as original files. Available previews and geometry coverage depend on the source format. [Dataset formats and S1 provenance](docs/data-provenance.md#s1-project-dataset)

## Run the live Atlas workflow

Run these commands from the root with the API and worker up. Seeding creates a fresh synthetic project, registers the original sources and runs the real IFC importer. Submitting the revised email creates a new project version and an analysis job.

**Linux or macOS**

```bash
project_id=$(python3 scripts/atlas_smoke.py seed)
job_id=$(python3 scripts/atlas_smoke.py submit "$project_id")
python3 scripts/atlas_smoke.py verify "$project_id" "$job_id"
```

**Windows PowerShell**

```powershell
$projectId = python scripts/atlas_smoke.py seed
$jobId = python scripts/atlas_smoke.py submit $projectId
python scripts/atlas_smoke.py verify $projectId $jobId
```

Select the seeded **Project Atlas** in the live workspace. The command output identifies the stored world version and proof. To check from a remote client, use `--api https://YOUR_HOST` before each subcommand and provide the principal's bearer token through `PASSAGE_ACCESS_TOKEN`.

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

Run `python -m passage.worker` from `backend/` in the same virtual environment to process pending jobs.

## Check MCP with an independent client

Use a project UUID created by the API. The committed client uses the official MCP Python SDK. Run it with the virtual environment Python from the repository root after installing the backend lock.

```text
python scripts/mcp_smoke.py PROJECT_UUID --job-id JOB_UUID --url http://127.0.0.1:8001/mcp
python scripts/mcp_smoke.py PROJECT_UUID
```

The first form connects to the running HTTP process. The second launches the module over stdio using the same local database configuration. For an MCP host, set its command to the absolute Python virtual environment executable, args to `["-m", "passage.mcp"]` and working directory to the absolute `backend/` path. A Streamable HTTP client can connect to the local MCP URL above. Set `PASSAGE_ACCESS_TOKEN` to the client principal’s token for authenticated HTTP calls. The `--job-id` check compares the durable job and stored proof from REST and MCP. For a hosted target, set `--url https://YOUR_HOST/mcp --api https://YOUR_HOST`.

### Run a model-driven investigation

This Amber-compatible demo client discovers read tools through MCP and lets the configured Gemini model choose which to call. Set `PASSAGE_MODEL_PROVIDER=gemini`, `PASSAGE_GEMINI_MODEL` and `PASSAGE_GEMINI_API_KEY` in the client environment. Set `PASSAGE_ACCESS_TOKEN` for a scoped authenticated HTTP session. Use synthetic projects or data approved for the configured provider.

```bash
python scripts/agent_investigate.py "$project_id" 2 \
  'What blocks the revised move, and which evidence supports the result?' \
  --job-id "$job_id" --url http://127.0.0.1:8001/mcp
```

The world version is the requested published version. A pending import can create that version. Supply `--run-id` for a specific saved analysis run that was not obtained from the selected job, or `--recovery-id` for a recorded recovery result. The report includes tool calls, verified citations, the configured model and reported usage. Unavailable or contradictory records produce a scoped abstention. The client sends bounded tool summaries to the configured model and resolves evidence references through the authenticated MCP session.

## Team and checks

Read [AGENTS.md](AGENTS.md) and [CONTRIBUTING.md](CONTRIBUTING.md) before opening a PR. Mathew owns platform, persistence, MCP and hosting. Devadathan owns frontend, IFC, capture and computational reasoning. Both review [the v1.0 contracts](docs/contracts.md) and integration changes.

The [architecture](docs/architecture.md), [deployment](docs/deployment.md), [evaluation](docs/evaluation.md) and [data provenance](docs/data-provenance.md) docs describe the development boundary. The Atlas smoke workflow defaults to the disabled model provider and reports the recorded model ID when present.

## Inspect a formal verification

Live Atlas analyses and hypothetical recovery evaluations store Lean-checked mathematical claims with their exact constraints, source evidence and assumptions. Open a live project's **Recovery** or **Findings** view to inspect a certificate. The local demonstration accepts a recovery schedule, changes one finish by a microsecond, and checks the damaged witness again. [Build, replay, benchmark and trust model](docs/formal-verification.md)
