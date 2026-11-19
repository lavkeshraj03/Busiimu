# Phase 3C — activation, suspension and Workspace Notes access

This slice extends [3B installation and recovery](PHASE_3B_API.md). Authentication, explicit organization selectors, CSRF, no-store responses, closed bodies and existing size limits remain in force. The same Platform API owns these endpoints; no additional service, worker, event bus or live email integration is introduced.

## Lifecycle commands

`POST /api/v1/organizations/{id}/module-plans` and `/module-operations` now accept `activate` and `suspend` alongside install/configure. Both are Owner-only. Activation commands forbid configuration and target_version; use configure while INSTALLED/SUSPENDED first. Execution still requires the current plan hash, release fingerprint, expected installation revision and Idempotency-Key. Success is 200 with the stable state/revision, after commit.

Activate accepts INSTALLED/SUSPENDED and reserves ACTIVATING. The apply transaction verifies the exact package/manifest, configuration version/schema, checksummed setup lineage, server-owned entitlement and complete active required-dependency closure, then runs compiled bounded eligibility checks before committing ACTIVE. It never activates dependencies implicitly. Suspension accepts ACTIVE, reserves SUSPENDING and finishes SUSPENDED. Any active required dependent blocks it; selected optional dependents do not. Suspension remains available when development entitlement is disabled, because it removes access.

The existing organization control-row lock, one-pending-operation reservation, two-transaction intent/apply protocol, 5-second budgets and sanitized failure records are reused. Transition success and its audit share one commit. A failed transition denies business access until explicit recovery. Recovery restores a prior ACTIVE snapshot only after current eligibility/dependency/entitlement checks; otherwise it restores SUSPENDED. Recovery results include `restorations` with module_name/state and an optional safe `activation_ineligible` reason. Unsupported package restoration still requires a compatible deployment. No GET executes lifecycle work.

Migration `0005_module_lifecycle` adds the two action/state values and a migration-owned schema marker. Existing configurations, notes, installation identities, package digests, operation receipts and setup lineage are unchanged. Runtime readiness requires the new marker. Production rollback is a reviewed forward repair; the migration downgrade refuses incompatible retained activation/suspension history rather than deleting it. The CI baseline-to-empty rehearsal explicitly clears only disposable test fixtures after backup verification, through a helper that checks RUN_INTEGRATION, POSTGRES_DB, the migration URL and the actual connected database name. It never runs against the local development volume.

## Registered permissions and metadata

The verified global catalogue additionally returns `permission_definitions`, grouped by module/version, with permission name, description and default_roles from the immutable validated release inventory. These definitions do not grant platform permissions or accept user modifications.

Workspace Notes read is granted to Owner/Admin/Member; create is granted to Owner/Admin. Lifecycle management remains Owner-only. The backend checks the installed version's definitions and current membership, state, entitlement, configuration, step checksums and required dependencies for every capability request. No positive activation/role cache survives revocation.

Tenant module list/detail responses now return effective_capabilities and navigation only when current authorization and the complete active dependency graph permit them. Navigation is filtered by declared permissions and the explicit tenant selector. Published Workspace Notes 0.1.0 retains navigation disabled; no nonexistent screen is advertised. Synthetic registry tests exercise enabled navigation metadata. Actual module screens remain Phase 3E.

## Workspace Notes endpoints

| Endpoint | Contract |
|---|---|
| GET `/api/v1/organizations/{id}/workspace-notes` | Verified active member with registered read permission; limit 1–100 (default 25), offset ≥0; items/total/limit/offset envelope; newest created_at/id first |
| POST `/api/v1/organizations/{id}/workspace-notes` | Registered create permission + CSRF + Idempotency-Key; closed title/body body; returns 201 with `{id}` |

Title is 1–120 characters; plain-text body is at most 2000 characters and the current configured maximum. No HTML rendering, uploads or arbitrary configuration fields are introduced. Lists contain id/title/body/created_at and paginate beyond 100 retained notes.

Creation invokes the registered immutable 0.1.0 handler. Its note insert, `workspace_notes.note.created` audit and actor-scoped idempotency receipt commit atomically. The receipt stores only the returned identifier, without duplicating note content into audit/history. Same key/payload returns the original identifier; changed payload returns 409. Current authorization is checked before replay, so a previously successful key cannot bypass suspension, membership removal or role loss.

The reviewed Workspace Notes HTTP pagination adapter owns its tenant-filtered read query; it extends the HTTP representation without changing the published 0.1.0 package, manifest or legacy bounded-list helper. Regression hashes freeze those artifacts. Both HTTP adapters pass through the common registered-capability guard. Engine metadata repositories never query or modify note content.

Reads take a shared organization control-row lock and recheck membership/session before querying; writes take the existing update lock. Suspension and membership changes serialize with them. RLS and tenant-inclusive references remain independent database defenses. Missing/inactive/unsupported/unentitled modules or required dependencies return uniform 404; a currently accessible module's insufficient role returns 403. A revoked session returns 401. Responses do not expose exception strings, SQL, other tenants or note bodies in logs/audit.

## Verification and remaining scope

Tests use real restricted PostgreSQL roles, Redis, controlled SMTP and the production browser proxy. They cover two organizations, Member/Admin grants, removed membership and revoked sessions, stale previews, replay after suspension, retained notes after reactivation, configuration limits, dependency blocking, optional tolerance, concurrent suspend/write, audit rollback, safe recovery, nonempty backup restore and 3B→3C data preservation. Full evidence and hosted gates are recorded in [Phase 3 status](../development/PHASE_3_STATUS.md).

Update/uninstall and version adapters remain Phase 3D; module screens and the full user journey remain 3E. Local/test demonstration entitlement stays explicit, nonlocal development entitlement is rejected, and live SMTP remains disabled.
