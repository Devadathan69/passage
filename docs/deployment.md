# Deploy and operate PASSAGE

The stack uses PostgreSQL for project state, a named volume for immutable artifacts, and separate API, worker, MCP and web processes. Python and Node dependencies are pinned in the repository. The application images use Debian Bookworm. The default backend uses the intelligence lock and includes the native libraries for IFC and calibrated capture.

## Local operation

Run `docker compose up --build -d --wait` from the root. Compose starts PostgreSQL and applies Alembic migrations before starting the application processes. The web, API and MCP ports are loopback-only. The named PostgreSQL and artifact volumes persist through `docker compose down`.

Use `docker compose ps -a` for service status and `docker compose logs api worker mcp` for diagnostics. The [live Atlas workflow](../README.md#run-the-live-atlas-workflow) creates a fresh synthetic project each time, so it can be used without overwriting another project.

## Hosted deployment

Use a Linux host with Docker Compose v2, persistent storage and a domain pointing at the host. Expose TCP 80/443 for TLS provisioning and HTTPS. The Compose overlay gives Caddy the public listeners and keeps PostgreSQL on an internal network. Caddy uses the public domain for automatic certificates, routes browser and API requests through the same origin, and routes Streamable HTTP to `/mcp`. API uploads and MCP bodies have separate proxy size caps. The API and MCP listeners each default to a process-wide budget of 120 HTTP requests per minute. Set PASSAGE_REQUESTS_PER_MINUTE to tune it for the hosted demo. [Compose merge semantics](https://docs.docker.com/reference/compose-file/merge/) · [Caddy HTTPS setup](https://caddyserver.com/docs/quick-starts/https)

Create the protected host configuration:

```bash
install -m 600 infra/production.env.example .env.production
```

Set `PASSAGE_HOST` to the bare public hostname, `PASSAGE_RELEASE` to a unique release tag such as the Git commit ID, and `PASSAGE_DB_PASSWORD` to a long random URL-safe password. Set `PASSAGE_PRINCIPAL_TOKENS` to a JSON object mapping each principal name to a different random token of at least 24 characters. A value from `openssl rand -hex 32` works for each secret. Preserve the template's single quotes around the JSON. Keep the environment file and tokens on the host or in a secret manager. Before upgrading a populated Phase 0 database, set PASSAGE_LEGACY_PROJECT_OWNER to the configured principal that should own existing projects. An existing legacy bearer configuration defaults those projects to the legacy principal.

Run the configuration check and bring up the stack:

```bash
stack=(docker compose --env-file .env.production -f compose.yaml -f compose.prod.yaml)
"${stack[@]}" config --quiet
"${stack[@]}" run --rm --no-deps proxy caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
"${stack[@]}" up --build -d --wait
```

Open `https://YOUR_HOST/api/v1/session` in the browser and sign in with the project principal's token. Use the project's scoped principal token as a bearer header from REST and MCP clients. Local access is forced off by the hosted overlay. HTTPS also makes object-only camera capture available on mobile browsers.

From a separate device, verify the overview and authenticated API with `scripts/smoke.py --api https://YOUR_HOST --web https://YOUR_HOST`. Set `PASSAGE_ACCESS_TOKEN` in the client environment first. Then seed or use a designated synthetic project, submit the revised email, and run the Atlas and MCP verification commands against the hosted URLs. Check the mobile preview and upload using object-only synthetic capture. Track measured CPU, memory, storage, job latency and any provider usage in the release notes. The default Atlas smoke runs with the model provider disabled.

## Backup and restore

Install `age` on the operating host and keep the recovery identity off the application host when possible. Set `PASSAGE_BACKUP_RECIPIENT` to the public age recipient. Schedule a maintenance window and run:

```bash
infra/state.sh backup /path/to/backup/atlas.age
```

The backup command pauses the running API, worker and MCP services while it collects a PostgreSQL dump and an artifact archive checked against every registered digest and size. It restarts the services that were running when the command exits. It needs space for temporary plaintext dump and archive files in its private temporary directory. It creates the backup destination only after successfully encrypting the bundle. Store the encrypted bundle off-host and retain the recovery key separately.

On an isolated restore host or Compose project, set `PASSAGE_BACKUP_IDENTITY` to a readable age identity file, then run:

```bash
infra/state.sh restore passage-restore-check /path/to/backup/atlas.age
```

The command creates fresh volumes and restores PostgreSQL and verified artifact bytes. Restore refuses a target name matching the source stack or any target with existing data volumes. It starts only the target database. A failed attempt leaves the isolated project and volumes available for inspection. Start application services only after verification succeeds. Retry with a fresh Compose project name. On the isolated host, start the application with its test hostname and run the same REST and MCP verification against the backed-up project and job IDs. For a local stack, set `PASSAGE_STACK_MODE=local` and point `PASSAGE_ENV_FILE` at its environment file. CI tests the local restore path using a separate Compose project and API port.

## Release and rollback

Keep the previous revision, release image tags, host configuration and a pre-upgrade encrypted backup. Record the migration revision and the IDs from a successful live smoke before deployment. For a schema-compatible rollback, recreate the application services with the prior images while leaving the database and proxy running:

```bash
PASSAGE_RELEASE="$PREVIOUS_RELEASE" "${stack[@]}" up -d --no-build --no-deps --wait api worker mcp frontend
```

A schema-incompatible rollback uses the pre-upgrade backup in fresh volumes with the matching application release. Verify the restored proof and source bytes before switching traffic. Keep the failed deployment's volumes for diagnosis until the restore is accepted.

Hosted acceptance requires a supplied host, independent-device web and MCP smoke, and a hosted restore rehearsal. The repository CI covers the local stack and isolated backup round trip.
