# Phase 3 implementation status

Date: 19 November 2026. The user authorized 3A, then installation slice 3B and activation/access slice 3C. The complete module engine is not implemented yet.

## Implemented: 3A contract, registry and planning

- Bounded UTF-8/JSON parsing rejects duplicate keys, non-finite numbers, excessive depth and oversized input; errors do not echo payloads.
- Packaged Draft 2020-12 schema validates offline, with semantic namespace/reference/configuration/version/step-lineage checks. The documentation and packaged schema are guarded against drift by a test.
- Immutable, explicitly compiled registrations bind manifests, package artifacts, real handler code, routes and schema availability facts. No import/download/SQL from a manifest is executed. The isolated 3A registry is empty; the migrated 3B release provider publishes the compiled Workspace Notes package only after checking schema facts.
- Deterministic bounded backtracking resolves required and selected optional edges, detects cycles, preserves exact installed locks, validates snapshots and blocks unsafe dependency updates. Organization-bound plan hashes cover release identity and current state; they confer no authority.
- Plans expose dependency-before-dependent setup order, exact digests, configuration/defaults, lock changes, unapplied steps, grant changes and retained-data semantics. Planning executes no setup or business handler.

That slice added no installation tables or lifecycle/UI behavior. The following 3B section records the subsequent runtime work. Phase 2 authentication/authorization remains in force. Live SMTP stays disabled as previously requested.

## Local verification

- 93 module-engine contract/registry/resolver tests, including duplicate-key/size/depth failures, unsupported manifests, semantic failures, a backtracking diamond, optional cycles, graph/search limits, pinned dependencies, stale snapshots, updates and plan hashes.
- 116 configured backend unit tests passed (93 new plus the existing 23); integration tests were deselected for this local unit run. One existing Starlette/httpx deprecation warning remains.
- Strict mypy passed for 33 application source files; Ruff lint/format checks and all seven local Git-guard tooling tests passed.
- Locked runtime dependency audit passed with no known vulnerabilities.
- The built wheel includes the contract resource and yields the same built-in release fingerprint outside the checkout. Compiled-handler hashes were checked across process hash seeds and changed file/line metadata.
- The rebuilt local API image loads the schema and empty registry; API/web/PostgreSQL/Redis are healthy. No migration was applied for 3A.

Runtime dependencies are explicit and locked: jsonschema 4.26.0, referencing 0.37.0 and semver 3.1.2; JSON Schema type stubs are development-only. New checks used a clean temporary environment because macOS had offloaded some existing virtual-environment files. This did not alter application settings or database data.

## Hosted release gate

The implementation PR must pass backend, frontend, integration and containers on its exact final head and unchanged base before merge. Main must pass again after merge. Existing integration CI retains real PostgreSQL/Redis, controlled SMTP, the Phase 2 browser journey, backup restore and Compose/restart/image/secret checks. [Implementation PR #6](https://github.com/lavkeshraj03/Busiimu/pull/6) records the final head, CI run links, merge and post-merge main verification. Local unit results alone do not establish this hosted gate.

## Implemented: 3B tenant installation and recovery

- Migrations 0003/0004 add five engine and two Workspace Notes tenant tables, FORCE RLS, composite tenant-inclusive references, narrow grants and migration-owned schema availability markers. Existing Phase 2 rows survive forward upgrade.
- Verified catalogue, member-readable tenant status, Owner-only configuration/plans/commands/operation history/recovery, CSRF, optimistic revisions and release-bound previews. The browser proxy permits the catalogue through its existing fixed destination.
- Durable intent and reservation, synchronous bounded apply, atomic setup/step lineage/dependency locks/state/success audit, separate authorized failure recording and linked explicit recovery. Historical receipts never rerun setup; revoked actors leave pending intents for the current Owner.
- Real Workspace Notes 0.1.0 tenant setup creates one retained workspace. Navigation is disabled and installation ends INSTALLED. Business HTTP APIs and activation commands are not exposed in this slice.
- Explicit local/test demonstration entitlement; disabled by default and rejected in staging/production. No live email delivery enabled.

### 3B verification

Local checks currently passed: 118 backend units, strict mypy on 36 source files, and 50 real integration tests on clean/repeated upgrade, restart and disposable downgrade/rebuild (the optional browser case is skipped in these local database runs). Coverage includes Owner/Admin/Member denials, stale plans, CSRF, configuration validation, cross-tenant runtime SQL and composite FKs, lost responses, concurrent duplicate keys, setup/audit rollback, revocation/ownership changes, failed configuration restoration and atomic synthetic dependency closure. Backup restore verifies nonempty module and note SQL witnesses and all 12 tenant FORCE RLS tables; the witnesses are disposable fixtures, not a claim that business HTTP routes are enabled.

Frontend lint/format/type checks, 17 tests and the production build passed using locked dependencies in a temporary source copy. The API wheel includes both JSON resources and matches its source release fingerprint outside the checkout. Local additive migrations preserved Phase 2 identity/organization/audit row counts; the rebuilt API and existing services are healthy. Complete diff review and all seven Git-guard tests passed. [Implementation PR #7](https://github.com/lavkeshraj03/Busiimu/pull/7) records the exact final head/base, hosted backend/frontend/integration/containers checks, merge and post-merge main verification. Consult its current evidence for the hosted release gate; local results alone do not establish it.

## Implemented: 3C activation and business access

- Migration 0005 extends durable actions/states without rewriting installation/configuration/note data. Activation/suspension use the same Owner checks, organization locks, release-bound previews, durable receipts and atomic success audit as installation.
- Exact package/configuration/step lineage, entitlement, active required-dependency closure and compiled eligibility checks guard activation and every note request. Active required dependents block suspension; optional absence does not block the base capability. No positive authority cache is introduced.
- Registered immutable business permission definitions supplement the existing platform catalogue. Owner/Admin can create, all active members can read, and lifecycle management stays Owner-only. Effective capabilities/navigation are filtered from current backend state.
- Paginated plain-text note reads and idempotent creation are exposed through explicit Workspace Notes HTTP adapters. Note insert, identifier receipt and audit commit together; changed-role or suspended callers cannot replay a previous create to bypass access checks.
- Shared organization locks protect reads; existing update locks serialize writes with suspension and membership changes. Recovery restores ACTIVE only while current eligibility holds; otherwise it returns SUSPENDED and a safe restoration reason.
- The published 0.1.0 package/manifest remain byte-for-byte unchanged and are guarded by regression hashes. Its navigation stays disabled until real module screens ship. HTTP pagination is release-owned module code and handles more than 100 retained notes.

### 3C verification

120 backend units and strict mypy on 39 source files passed, with Ruff lint/format checks. The full disposable suite passed 75 database/API integration cases plus the real Chrome/browser-proxy journey, followed by restart and downgrade/rebuild reruns. This includes 3B data/identity/package preservation across migration 0005, required/optional dependency behavior, stale activation previews, revoked sessions, Member/Admin grants and removed membership, concurrent suspension/write, note/audit rollback, retained reactivation and safe recovery. Nonempty backup restore verifies module/note witnesses and all 12 tenant FORCE RLS tables.

Frontend lint/format/types and 17 tests passed using a clean temporary source copy. The expanded browser journey exercises actual production web proxy/cookies and controlled loopback SMTP. The API image rebuilt successfully and migration 0005 preserved local identity/organization/audit/installation/note row counts; readiness passed. The deployment wheel includes both JSON resources and the new HTTP adapters, and its release fingerprint matches outside the source checkout. All seven Git-guard tests, two destructive-fixture selection guards and the full diff self-review passed. The baseline CI rehearsal explicitly clears disposable fixtures only after the backup test; migration 0005 continues to reject incompatible retained history. [Implementation PR #8](https://github.com/lavkeshraj03/Busiimu/pull/8) records the exact final head/base, all four hosted jobs, merge and post-merge main verification. Consult its current evidence for the hosted release gate; local results alone do not establish it. Live SMTP remains disabled.

## Next slice: 3D

Implement supported version adapters, safe configuration/data upgrades, dependency-compatible update/uninstall and retained-data reinstall. Module screens and the full user journey remain 3E. The complete Phase 3 gate is not claimed before those slices pass.
