# Phase 3B implemented API

Phase 3B adds tenant installation and explicit recovery. Authentication, CSRF, JSON/body limits, no-store responses and Phase 2 organization scopes apply. ADR-003 governs deployed trusted packages and tenant DML; no tenant package download or DDL is supported.

## Routes under `/api/v1`

| Route | Access and behavior |
|---|---|
| GET `/module-catalogue` | Verified identity; release fingerprint and deployable package summaries, without tenant state |
| GET `/organizations/{id}/modules` | Current member; installed/tombstone summaries, stable module-name ordering; limit 1–100, offset ≥0 |
| GET `/organizations/{id}/modules/{name}` | Current member; version/state/revision/support status; effective capabilities/navigation stay empty in 3B |
| GET `/organizations/{id}/modules/{name}/configuration` | Owner; configuration/version/revision and quoted revision ETag |
| POST `/organizations/{id}/module-plans` | Owner + CSRF; side-effect-free install/configure preview |
| POST `/organizations/{id}/module-operations` | Owner + CSRF + Idempotency-Key; durable intent followed by bounded synchronous apply |
| GET `/organizations/{id}/module-operations` | Owner; newest-first operation summaries with limit/offset |
| GET `/organizations/{id}/module-operations/{operation}` | Owner; tenant-scoped operation status, deadline, revision and safe result |
| POST `/organizations/{id}/module-operations/{operation}/recoveries` | Owner + CSRF + own Idempotency-Key; explicit restore/cancel after failure or pending deadline |

Only `platform.module.read` (all three existing roles) and `platform.module.manage` (Owner) are added to platform grants. Manifest declarations do not grant platform authority. Business module grants, activation/suspension commands and note HTTP endpoints remain 3C. Update/uninstall and their recent-authentication rules remain 3D; module UI remains 3E.

## Commands and responses

Preview body is closed: `action` (`install` or `configure`), `module_name`, optional exact `target_version`, optional complete `configuration`. Configure requires configuration and forbids target_version. Configuration is at most 4 KiB and must satisfy the compiled manifest's closed primitive schema. Unknown fields, supplied actors/tenants/entitlements/manifests and other actions are rejected.

Execution repeats the preview body with `plan_hash`, `release_fingerprint`, and nonnegative integer `expected_revision`. `Idempotency-Key` is 1–128 ASCII letters/digits or `._:-`. The server recomputes the plan after taking the organization control-row lock. Hashes bind the tenant, command, release, full stable graph and retained tombstone revisions; hashes confer no authorization.

Install success returns 201, configure success 200, with `operation_id`, `action`, `module_name`, `state`, `version`, and `revision`. Same actor/action/key/payload returns the recorded outcome after a fresh Owner check, including after later configuration changes. Changed payload returns 409. Pending/closed receipts return 409; failed apply returns a sanitized 500 with `operation_id`. A repeated pending/failed key never runs setup. Status/recovery never expose SQL, exception strings or configuration to other roles.

Recovery body is closed: `decision` (`restore` or `cancel`) and positive `expected_revision` of the original operation. Cancel is limited to a first installation; existing snapshots require restore. Recovery creates a linked successful receipt, closes the original reservation and restores prior compatible inactive state. First installs become UNINSTALLED tombstones. Recovery never deletes notes/history or retries setup. New execution needs a fresh plan/key. Completed success cannot be recovered. Prior ACTIVE snapshots conservatively restore SUSPENDED in this slice.

## Transactions and persistence

Migrations 0003/0004 add five engine tables, two Workspace Notes tables, and a migration-owned schema-availability marker table. All seven tenant tables FORCE RLS. Composite tenant-inclusive FKs bind operation items, installations, dependencies and workspaces. Runtime cannot run DDL, truncate tenant tables, modify schema markers, delete applied-step/history records or alter audit events. The migration job alone owns schema deployment.

Intent, transient state and `module.operation.started` commit together. Apply takes the same organization lock, rechecks current session/Owner/entitlement/release/deadline/reservation, then commits setup DML, checksummed step lineage, dependency locks, stable state, success receipt and `module.operation.succeeded` together. Failure rolls back apply before a separate authorized transaction records FAILED and `module.operation.failed`. If authorization/database access is unavailable, the durable intent stays pending. GET never executes or marks failure.

Pending deadline is 30 seconds from PostgreSQL time. Each control transaction uses a 5-second asyncio budget and PostgreSQL transaction/statement timeout, plus a 2-second lock timeout. PostgreSQL documents that transaction_timeout terminates an overlong transaction's session; failed connections are discarded by the pool. See [PostgreSQL 18 timeout settings](https://www.postgresql.org/docs/18/runtime-config-client.html). Recovery serializes on the organization lock and emits `module.operation.recovered` atomically.

The official Workspace Notes 0.1.0 package ships actual tenant workspace setup, schema and checksummed adapters, with navigation disabled. The earlier documentation manifests remain illustrative fixtures. Installation creates one tenant workspace and finishes INSTALLED. Business capabilities remain inaccessible through HTTP. No business events, background lifecycle worker or external side effects are introduced.

Entitlement defaults to `disabled`. Explicit `MODULE_ENTITLEMENT_POLICY=development` allows only Workspace Notes in local/test. Enabling this policy in staging/production fails startup validation. Requests cannot set entitlement. SMTP remains controlled test-only; this slice does not enable live email.
