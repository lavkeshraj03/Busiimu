# Phase 2 implementation and verification

Implementation was authorized on 17 November 2026. ADRs 011–013 are accepted. Phase 2 is implemented with controlled SMTP verification. Hosted release evidence is linked below.

Implemented: opaque database-backed sessions, Argon2id passwords, verification/recovery, CSRF and Redis limits, restricted identity and tenant pools, organization bootstrap, FORCE RLS, memberships and fixed permissions, encrypted email outbox and a bounded SMTP worker, owner transfer, audit history and the corresponding web screens.

The user selected **controlled SMTP tests**. Live email is disabled by default. No external mail account is required for development verification, and customer email delivery is not represented as configured.

Verified locally: 23 backend unit tests; strict mypy and Ruff; 16 frontend unit/proxy tests; production frontend build; 24 real PostgreSQL/Redis/SMTP integration tests; the production browser journey (25 integration tests including the browser); database restart and repeated migration/downgrade/rebuild; disposable backup restore including data counts and FORCE RLS. The local PostgreSQL binary is 18.3; Compose/CI use 18.7. API and web Docker images built successfully. All four local Compose services are healthy, including the existing-volume migration and role provisioning; the Docker sign-in page serves successfully. Hosted CI is being checked in [PR #4](https://github.com/lavkeshraj03/Busiimu/pull/4) before merge.

## Local controlled verification

```sh
cd services/platform-api
uv sync --frozen
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest -m 'not integration'
cd ../..
python3 scripts/check-integration.py
```

The integration runner creates disposable native PostgreSQL/Redis processes and deletes only its own temporary data. It never resets the developer Compose database. Native PostgreSQL 18 and Redis must be installed. Tests reject destructive fixtures unless the database is `busiimu_test`.

For a real browser journey, first build `apps/web`, install Playwright's Chromium with `npx playwright install chromium` or set `BROWSER_EXECUTABLE` to installed Chrome, then run the integration runner with `RUN_BROWSER=1` and Node 24 on PATH. It starts isolated web/API/SMTP/worker processes on random loopback ports and tears them down. No external emails or public developer inbox are used. Captured proofs stay in a private temporary file and are deleted after verification.

## Email deployment and key handling

The default Compose stack does not start a mail worker. Configure SMTP/TLS privately in `.env`, set `MAIL_DELIVERY_ENABLED=true`, and start `docker compose -f compose.legacy.yaml --profile mail up -d notification-worker` only when actual email delivery is intended. The flag describes deployment configuration; it is not proof of provider delivery. The API queues email atomically even when delivery is disabled. Expired proofs cannot be consumed; the worker removes expired encrypted payloads when run.

`OUTBOX_KEYS` contains comma-separated Fernet keys, newest first. To rotate: back up the current keys in the deployment secret store, prepend the new key for API and worker, deploy both, then retain old keys until all earlier queued payloads have been delivered or expired and purged. Wrong keys retain encrypted payloads for bounded retries, without printing proofs or SMTP errors. If every key is lost, queued messages cannot be recovered: restore the keys or allow proof expiry and request fresh verification/reset/invitation links. Never publish keys or copy proofs from database/logs as a recovery procedure.

## Migration and release

Migration `0002_platform` creates the schema and policies transactionally. New roles initially have NOLOGIN; the controlled migration job then provisions distinct identity/mail login passwords. Existing developer volumes use the same `docker compose -f compose.legacy.yaml run --rm migrate` step. Migration credentials are absent from application and web containers. Data-bearing rollback uses a reviewed forward repair; `downgrade base` destroys Phase 2 schemas and is exercised only on disposable test databases.

Before customer onboarding: configure HTTPS and working live mail, verify deployment backups/restore and key escrow, review abuse limits and hashing resource cost, set retention and incident ownership, and define support-assisted recovery. Module installation, CRM, AI features, MFA/SSO and account deletion are outside this milestone.


## Hosted release evidence

[CI run 44133816669](https://github.com/lavkeshraj03/Busiimu/actions/runs/44133816669) passed backend, frontend, integration and containers on `f15f76de709ace3439a2f0dcc082602bd2650098`. This includes runtime dependency auditing, image/secret scans, PostgreSQL 18.7 integration, the browser journey, restore rehearsal and clean Compose/restart checks. Subsequent pagination/documentation changes require fresh checks before merge, as required by AGENTS.md. [PR #4](https://github.com/lavkeshraj03/Busiimu/pull/4) records the final head, check runs and merge; main CI is checked again after merge. Repository privacy and the GitHub Free workflow are unchanged.
