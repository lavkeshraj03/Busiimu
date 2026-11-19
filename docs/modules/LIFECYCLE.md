# Tenant module lifecycle, storage and recovery

Date: 19 November 2026. Status: full Phase 3 specification implementing accepted ADR-003. Installation tables, durable operations and tenant setup/recovery are implemented in 3B; see [implemented API](../contracts/PHASE_3B_API.md). Activation/suspension and business HTTP access are implemented in [3C](../contracts/PHASE_3C_API.md); reviewed updates and retained-data uninstall/reinstall are implemented in [3D](../contracts/PHASE_3D_API.md).

## Deployment and installation are different transactions

A controlled release installs reviewed module code and shared schema using Alembic/migration credentials. Its catalogue publishes only packages whose required schema and handlers are available. Tenant requests never run DDL or install a Python package. An application rollback is allowed only while the deployed schema and installed module/configuration versions remain supported; otherwise use a reviewed forward repair. Do not automatically downgrade data-bearing schema.

The engine owns installation/operation/dependency metadata. Workspace Notes owns its notes and compiled setup/upgrade handlers. Those handlers receive validated context and the caller's transaction, use only their module repositories, perform bounded DML and make no external calls. Audit owns its append interface. Identity and Tenancy retain their Phase 2 ownership.

## Proposed records and privileges

| Record | Keys and persisted facts |
|---|---|
| module_engine.installations | UUID id; tenant_id; module_name; current version/digest; state; configuration_version/configuration; revision; current operation; prior stable snapshot; timestamps; unique (tenant_id,module_name) and (tenant_id,id) |
| module_engine.dependency_locks | tenant_id; installation_id; dependency installation id; exact version/digest; required/selected-optional kind; tenant-inclusive FKs at both ends |
| module_engine.applied_steps | tenant_id; installation_id; registered step id; source/target versions; checksum; applied_at; unique lineage key preventing duplicate setup |
| module_engine.operations | UUID id; tenant_id; actor/session ids; action; target; idempotency key/hash; plan/release hash; status; before/desired revision snapshots; bounded failure code; deadline; timestamps; unique (tenant_id,actor_id,action,key) |
| module_engine.operation_items | tenant_id; operation_id; installation_id; ordered desired changes and prior snapshots for the required dependency closure; composite FKs |
| workspace_notes.notes | UUID id; tenant_id; title/body; created_by; created_at; tenant-inclusive uniqueness and approved foreign references |

All tenant tables enable and FORCE RLS, using transaction-local validated actor/tenant values. Migration ownership stays separate. The existing tenant-runtime role gets explicit necessary SELECT/INSERT/UPDATE grants, and DELETE only for replaceable lock metadata when required. It gets no DDL, TRUNCATE, identity access, helper-owner membership or audit UPDATE/DELETE. Uninstall is a retained-data state transition, not SQL deletion of notes. Migration/admin credentials never enter an API request.

Operation records and receipts are retained for the organization's lifetime initially, with bounded nonsecret metadata. Configuration is restricted to reviewed nonsecret settings; do not store passwords or proof material in snapshots. Audit retention and privileged organization deletion remain separate policies. Uniqueness and composite FKs protect tenant identity as well as application checks; UUID unpredictability is not authorization.

## States

AVAILABLE and dependency validation are catalogue/preflight concepts, not persisted installation states. No row means never installed. UNINSTALLED is a retained tombstone for an earlier installation. There is no separate persistent CONFIGURING state: configuration is a versioned operation while INSTALLED or SUSPENDED.

| Command | Allowed stable source | Durable in-progress state | Successful result |
|---|---|---|---|
| install | No row or UNINSTALLED | INSTALLING | INSTALLED; dependencies installed, none implicitly activated |
| configure | INSTALLED or SUSPENDED | CONFIGURING | Same stable state; validated configuration/revision updated |
| activate | INSTALLED or SUSPENDED | ACTIVATING | ACTIVE, after setup/configuration and all required dependencies are healthy/active |
| suspend | ACTIVE | SUSPENDING | SUSPENDED; blocked by any active required dependent |
| update | INSTALLED or SUSPENDED | UPDATING | Same stable state, new locked version/configuration; active modules must first be suspended |
| uninstall | INSTALLED or SUSPENDED | UNINSTALLING | UNINSTALLED; all business data and applied-step lineage retained |
| recover | FAILED or overdue in-progress operation | RECOVERING | Restore compatible prior stable snapshot, or cancel a first installation back to UNINSTALLED |

Applying an action to any other state returns 409. Duplicate successful requests with the same actor/action/key/payload return the recorded result; a new key is a new command, not an implicit retry. ACTIVE is the only state serving business capabilities. In-progress, FAILED, INSTALLED, SUSPENDED and UNINSTALLED all deny module business APIs. Catalogue/status/recovery APIs remain available to their authorized platform roles.

Uninstall is blocked by every installed required dependent, even if that dependent is inactive. Suspension is blocked by active required dependents. Selected optional dependencies do not block removal, because consumers must tolerate absence and revalidate an optional feature before use. All graph checks are repeated under lock.

## Bounded synchronous operation protocol

Use the existing PostgreSQL organization control-row lock, always before installation/operation rows. Reuse Tenancy's write scope, which revalidates membership after taking that lock. This serializes module mutations with membership changes without inventing a Redis/distributed lock. One pending lifecycle operation per organization reserves its dependency graph; do not hold a database transaction open across a browser confirmation or external call.

1. **Preview:** read-only preflight resolves a candidate plan from trusted catalogue and current tenant state. It has no business side effects and grants no authority.
2. **Intent transaction:** authenticate/CSRF-check, take the organization lock, recheck current Owner permission and entitlement, recompute the plan, enforce expected revision/idempotency, and persist operation/items plus in-progress states and a started audit entry. Commit together. Use a unique pending-operation-per-organization constraint; a competing command returns 409 with an authorized operation reference.
3. **Apply transaction:** take the same lock, verify the intent is still pending and before its deadline, revalidate the request session/current membership, release fingerprint and graph reservation, and invoke registered tenant DML handlers. Activation also calls its compiled eligibility check for bounded schema/configuration/data health validation before committing ACTIVE. Commit data changes, applied-step markers, locks, stable installation/configuration state, operation success and success audit together. Use a 5-second overall operation budget plus database statement timeouts and initially bounded setup data. No SMTP, network package fetch or other external side effects happen here.
4. **Failure transaction:** roll back the entire apply transaction. If the actor is still authorized, reacquire the lock and atomically record FAILED, the prior stable snapshot, a sanitized failure code and failure audit. Never store exception strings/SQL/configuration in failure text. If database access or authorization is unavailable, leave the durable intent pending; do not fabricate a completed failure record.

Use a database-time deadline of 30 seconds for a pending intent initially. GET never marks an operation failed or retries it. After the deadline, an Owner can explicitly recover; recovery takes the organization lock and proves the original apply transaction cannot still commit. A completed operation is never cancelled by a delayed recovery request. Actor removal, session revocation or a catalogue change between intent and apply prevents new work. An already authorized in-flight commit is not undone retroactively.

Normal commands return 200/201 only after success; do not return an installation-success envelope just because an intent exists. Clients can query the operation after an uncertain response. Pending/failed records retain their unique key: the same key does not execute setup again. Use a new, linked operation after explicit recovery and a fresh preview.

## Crash, failure and recovery cases

| Failure point | Durable result | Owner recovery |
|---|---|---|
| Before intent commit | No operation or business changes | Retry same key |
| After intent commit, before apply | Pending operation; inactive transient states | Query; after deadline explicitly cancel/restore |
| Setup/upgrade/audit failure inside apply | No partial data/step markers/locks committed | Inspect sanitized failure, restore prior state or retry with a fresh plan/key |
| Database outage prevents failure recording | Pending operation remains discoverable after recovery | Recover only after deadline and lock revalidation |
| Actor loses permission after intent | No apply; intent may remain pending | Current Owner cancels/restores; former actor cannot recover |
| Commit succeeds but response is lost | Success, data and audit already durable | Same key returns result; never rerun handlers |
| Release removes a needed old adapter | Module access fails closed | Restore compatible deployment or approved forward repair; no pretend rollback |

Recovery is its own idempotent, audited Owner command. It closes the original operation and links a new recovery operation; it does not impersonate the original actor or change their receipt. Restore a prior ACTIVE snapshot only if its old version/configuration and required dependencies are still supported and eligible. Otherwise restore to SUSPENDED with a safe incompatibility reason. A failed first install restores an UNINSTALLED tombstone. Committed historical business data is retained in every case. Retry is a new command after recovery, not a background loop with stale authority.

## Updates and retained-data reinstall

An update requires suspension, recent authentication, an explicit target/plan, compatible dependent locks and a packaged old-to-new adapter. Setup/upgrade DML and new configuration/step markers commit atomically. Failure preserves the old data/configuration snapshot and denies business access until recovery. No arbitrary version downgrade is exposed.

Uninstall also requires recent authentication and explicit confirmation that data is retained. Remove activation/navigation entitlement and replaceable outgoing dependency locks; retain installation identity, operation history, configuration snapshot and setup lineage. Never cascade into Identity, Tenancy, audit or another module. Reinstall verifies compatibility and dependencies, reuses that lineage, and applies only missing approved steps. It finishes INSTALLED; the Owner must validate configuration and activate again. Reinstalling an older version after a later data upgrade is refused unless the deployed adapters explicitly support that data version.

## Capability checks and entitlement

Permission registration is global and validated at release startup. Tenant role grants and current activation determine usable capabilities on every request. Extend the existing fixed catalogue without changing Phase 2 role semantics or introducing custom roles. Owner-only platform lifecycle permissions cannot be granted by a business module manifest.

Before a module write: authenticate, enter validated Tenancy write scope, then check current permission, ACTIVE state, supported installed version/digest/configuration, local entitlement and active compatible required dependencies on that transaction. Reads use fresh validated scope/state checks too. RLS remains tenant isolation defense, not a sandbox for arbitrary SQL; activation guards are a separate application control. No positive activation/role cache may survive suspension or revocation.

For local/test, use an explicit server-owned development entitlement policy for the allowlisted demonstration module. Never accept entitlement/billing flags from requests. Staging/production must explicitly configure a supported policy or deny module installation/activation; this phase does not invent subscriptions or paid plan enforcement. Registration alone is not entitlement.
