# Contributing

Clone the shared repository once you have access and start from the integrated baseline.

```bash
git clone https://github.com/Devadathan69/passage.git
cd passage
git switch main
git pull --ff-only
git switch mathew/platform
```

Use `mathew/platform` for platform, CI and deployment, `devadathan/frontend` for the web app and 3D viewer, and `devadathan/reasoning` for computational engines. Scope smaller branches from the relevant baseline if two changes need separate PRs. Put the task ID in the commit or PR description.

Before submitting a PR, fetch `origin/main` and merge the integrated baseline into your branch. Review conflicts with the other owner whenever they affect contracts, Atlas inputs or integration tests. Resolve the intended schema and behavior first, regenerate exports, and run both suites. Merge into `main` through a PR after CI and review. Keep stable history on the shared branches and communicate planned contract changes early.

## Backend and contracts

From the root, use the virtual environment set up in `docs/local-development.md`. On Linux or macOS use `export PYTHONPATH=backend`. On PowerShell use `$env:PYTHONPATH = (Resolve-Path backend).Path`.

```text
python -m ruff check --config backend/pyproject.toml backend scripts benchmarks
python scripts/export_contracts.py --check
python -m pytest backend/tests
python benchmarks/run.py
```

Set `PASSAGE_TEST_DATABASE_URL` to a **disposable PostgreSQL database** to run the migration and persistence test. CI supplies an isolated database and runs that test on every PR. When changing Python contracts, run `python scripts/export_contracts.py` and update the relevant golden fixtures and frontend validators in the same change.

## Frontend and whole-stack checks

```bash
cd frontend
npm ci
npm run lint
npm run typecheck
npm test
npm run build
```

From the root, run `docker compose config --quiet` and the REST and MCP smoke steps in `docs/local-development.md`. Use `npm.cmd` in Windows PowerShell if script execution policy blocks the npm shim.
