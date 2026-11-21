# Local development

Phase 1 provides the web/API foundation only. There is no login, organization management or installable business module yet.

## Prerequisites

Docker Engine/Desktop running and Docker Compose v2+; Python 3.12 and uv 0.13.4 for host backend checks; Node 24 LTS and npm for host frontend checks. Docker builds use Python 3.12 and Node 24 regardless of host versions. Keep several GB free for dependencies, image layers and PostgreSQL data. macOS Desktop/iCloud optimization can offload source and Git metadata when storage is exhausted; restore them before retrying checks. Keep the checkout downloaded, or use a local directory outside cloud optimization for reliable development.

Run all root commands from the Busiimu directory. No remote repository or hosting account is required for local use.

## Start through Docker Compose

Generate a private local environment (refuses to overwrite an existing file):

```sh
python3 scripts/configure-local.py
```

Alternatively copy .env.example to .env and replace the two password placeholders with distinct URL-safe values. Never commit .env. The example contains synthetic placeholders only; use it directly for disposable CI, not shared environments.

```sh
docker compose config --quiet
docker compose build
docker compose -f compose.legacy.yaml up -d --wait postgres redis
docker compose -f compose.legacy.yaml run --rm migrate
docker compose -f compose.legacy.yaml up -d --wait platform-api web
```

The `migrate` service is a one-off tools-profile job, not a fifth long-running service. Elevated migration credentials are supplied only to PostgreSQL bootstrap and this job; the API receives the restricted runtime URL. Migrations do not run implicitly on API startup.

Open http://localhost:3000. The connection card calls the real readiness endpoint. OpenAPI is http://localhost:8000/api/v1/openapi.json and interactive docs are http://localhost:8000/api/v1/docs.

```sh
curl --fail http://localhost:8000/health/live
curl --fail http://localhost:8000/health/ready
docker compose ps
```

PostgreSQL packages its initialization script into the image with mode 0644, avoiding execution of a host bind-mounted script on Docker Desktop. The data network remains internal; a separate host-access bridge enables the loopback-only developer ports without placing the web app on the database network.

The local ports bind to loopback. PostgreSQL is also available to host tools at localhost:55432 and Redis at localhost:56379. Compose URLs use `postgres:5432` and `redis:6379`; these DNS names do not resolve from host tools. Redis is ephemeral, PostgreSQL uses the named postgres_data volume.

## Configuration

.env.example documents each variable. API settings validate environment names, log levels, connection schemes, explicit CORS origins and dependency timeouts. DATABASE_URL and REDIS_URL are required and represented as secret values. DEPENDENCY_TIMEOUT_SECONDS optionally changes each check's default 2-second bound (maximum 10).

The local database name and runtime role are fixed by the initial setup contract: `busiimu` and `busiimu_runtime`; changing POSTGRES_DB requires updating both URLs. Bootstrap owner defaults to `busiimu_migrator`. No tenant data or RLS policies are created in Phase 1; those are Phase 2 release requirements.

NEXT_PUBLIC_API_BASE_URL is public and baked into the web bundle at build time. If API_PORT changes, update that URL and rebuild web. If WEB_PORT changes, update CORS_ORIGINS. Never put a password or private URL in a NEXT_PUBLIC variable. Settings do not automatically load .env in host processes; export the required values explicitly.

## Host development and checks

With Python 3.12 installed:

```sh
cd services/platform-api
uv sync --frozen
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen mypy
uv run --frozen pytest -m 'not integration'
```

From apps/web with Node 24 active:

```sh
npm ci
npm run lint
npm run format:check
npm run typecheck
npm test
npm run build
npm run dev
```

To run the API on the host against Compose data services, stop the container API first if it occupies port 8000. Export DATABASE_URL with host port 55432 and the runtime password from your private .env; export REDIS_URL=redis://localhost:56379/0. Then run from services/platform-api:

```sh
uv run --frozen uvicorn busiimu_platform.main:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log
```

Keep migrations in the one-off Compose job. No code hot reload is enabled in Docker's production-style images; rebuild after changes or use host dev servers.

## Integration tests

The test suite skips integration cases unless RUN_INTEGRATION=1. The CI integration job creates a disposable database, provisions the runtime role, upgrades it and exercises real clients/permissions. To use your disposable Compose database locally, export host runtime DATABASE_URL and REDIS_URL, then:

```sh
cd services/platform-api
RUN_INTEGRATION=1 uv run --frozen pytest -m integration
```

When PostgreSQL 18 and Redis binaries are installed locally, this alternative creates and cleans up its own isolated temporary cluster and random loopback ports. It never uses existing databases:

```sh
python3 scripts/check-integration.py
```

It verifies clean/repeated upgrade, restricted privileges, dependency outages, PostgreSQL restart persistence and downgrade/re-upgrade on disposable data. Downgrade rehearsal is not authorization to downgrade a live customer database.

## Dependency audits

From services/platform-api:

```sh
uv export --frozen --no-dev --no-emit-project --format requirements-txt > /tmp/busiimu-runtime-requirements.txt
uv run --frozen pip-audit -r /tmp/busiimu-runtime-requirements.txt --require-hashes --disable-pip
```

From apps/web: `npm audit --omit=dev --audit-level=high`. CI also scans application images for fixable HIGH/CRITICAL vulnerabilities and scans source for secrets. A committed workflow is not evidence of a passing GitHub run; see PHASE_1_STATUS.md.

## Stop and recover

```sh
docker compose -f compose.legacy.yaml down
```

This preserves PostgreSQL data. Restart using the startup sequence; upgrading an already current database is safe. Password/bootstrap role setup runs only for a new PostgreSQL volume, so editing .env does not rotate an existing role's password. Rotate deliberately with an authorized database operation and update URLs together.

For a deliberate fresh start of **disposable local data only**, `docker compose -f compose.legacy.yaml down --volumes` deletes the project's database volume. It permanently removes all local database records. Never use it as a production recovery command.

If readiness is 503, inspect `docker compose ps` and dependency logs locally, ensure the migration job completed, and check configuration without sharing credentials. `docker compose config` without --quiet may print secrets. When macOS reports ENOSPC or unreadable offloaded files, free user-selected space and restore files rather than deleting unrelated caches/data. Remote staging, TLS, backups and production recovery remain later operational work.

## Free Git workflow

After cloning, install the optional local guard with `sh scripts/install-git-hooks.sh`. Use feature branches and reviewed PRs; manually require all four CI jobs to pass on the current head before merging. GitHub Free runs the CI for this private repository, but does not provide native private-branch enforcement. The local guard is limited to this checkout and can be bypassed; see WORKFLOW.md for the exact merge gate.

Test the guard without contacting GitHub: `python3 -m unittest discover -s tests/tooling -v`. These tests create and remove only their own temporary repositories.


## Phase 2 environment upgrade

Fresh checkouts use `python3 scripts/configure-local.py`, which generates distinct migration, tenant-runtime, identity and mail credentials plus private outbox/rate keys. It refuses to overwrite `.env`. Existing checkouts need the additional settings in `.env.example`; preserve their existing database passwords and volume, generate distinct new URL-safe role passwords and a Fernet encryption key, and keep `.env` private (mode 0600). Never copy demonstration keys into a shared deployment.

`docker compose -f compose.legacy.yaml run --rm migrate` now also provisions the restricted identity/mail logins on existing volumes. Rebuild and restart the API/web afterward. The API has no migration credential; the web only has its fixed internal API origin. Open `/organizations` for the application and `/foundation` for diagnostics. Email delivery is disabled by default; controlled tests and the deliberate mail-worker startup are documented in [Phase 2 status](PHASE_2_STATUS.md).

## Phase 3B local module installation

After building the updated API image, run `docker compose -f compose.legacy.yaml run --rm migrate` before restarting the API. Migrations add schema without changing Phase 2 data. Existing `.env` files need an explicit `MODULE_ENTITLEMENT_POLICY=development` to enable the allowlisted local demo; the default is disabled. Keep this policy out of staging/production. The migration job uses its existing restricted-role provisioning step. Never downgrade a data-bearing development database to test recovery; use the disposable integration helper.

The new API endpoints are described in [PHASE_3B_API.md](../contracts/PHASE_3B_API.md). A successful install is inactive. Module screens and activation commands arrive in later slices; no real SMTP relay is needed for controlled tests. `BUSIIMU_TEST_VENV=/absolute/path/to/venv python3 scripts/check-integration.py` can select a clean verification environment if macOS offloads the checkout virtual environment.

## Phase 3C activation and access

Rebuild the API and apply `docker compose -f compose.legacy.yaml run --rm migrate` before restarting it; readiness requires migration 0005. Existing module data is preserved. Owner lifecycle commands now include explicit activate/suspend. Workspace Notes APIs require ACTIVE state, valid current permissions/entitlement and healthy required dependencies. See [3C API](../contracts/PHASE_3C_API.md). Module screens are still planned for 3E.

The disposable browser harness accepts `BUSIIMU_TEST_VENV` and `BUSIIMU_TEST_WEB` absolute paths for clean temporary environments when macOS offloads dependencies. Build that web source copy first, use Node 24 on PATH, and set RUN_BROWSER=1 (plus BROWSER_EXECUTABLE for an existing local Chrome). Browser SMTP is confined to a random loopback port and the test database; no live mail settings are needed.

## Phase 3D updates and retention

Rebuild the API image, run `docker compose -f compose.legacy.yaml run --rm migrate` and restart the API before using new lifecycle commands. Migrations 0006/0007 preserve existing data; existing 0.1.0 installations are not upgraded automatically. New installs select 0.2.0 unless an exact older version is requested. Update/uninstall require a current Owner, recent authentication, fresh preview and idempotency key. Uninstall additionally requires explicit retained-data confirmation. Reinstall defaults to the retained version/configuration and stays inactive. See [3D contract](../contracts/PHASE_3D_API.md). Never downgrade the development database to test recovery; use the disposable integration/backup helpers. Live SMTP remains disabled.
