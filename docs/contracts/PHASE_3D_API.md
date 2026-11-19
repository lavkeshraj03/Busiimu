# Phase 3D — reviewed updates and retained-data uninstall

This extends [3C access and activation](PHASE_3C_API.md) using the same grouped API, scoped transactions, compiled inventory, idempotency and audit. No module download, tenant DDL, hard-delete endpoint, background migration worker or live SMTP delivery is introduced.

## Commands

Owner-only plan/execution routes now accept `update` and `uninstall`. Both require recent authentication through the existing `/auth/reauthentication` flow, rechecked after the organization lock and again before apply. A login also establishes recent authentication. Existing active modules must first be suspended. Plans remain read-only and grant no authority.

Update requires an explicit exact `target_version`, current plan/release hashes, expected revision and Idempotency-Key. Only a strictly newer version with a registered source→target configuration adapter is supported. The adapter is compiled, bounded, synchronous and included in package identity; it receives a copied nonsecret configuration, not a tenant connection. Without an explicit configuration body, it carries forward the old settings and adds reviewed defaults. An explicit body is a complete target-version configuration. Arbitrary downgrades/no-op updates and missing adapters are rejected.

Uninstall requires strict JSON boolean `confirm_retained_data: true`; omitted/false/string/integer values are rejected. It cannot change configuration or version. It is permitted only from INSTALLED/SUSPENDED. Every installed required dependent blocks it, including inactive dependents. Outgoing and incoming optional locks are removed atomically; affected optional consumers retain their prior stable activation state and receive new revisions. Adding an optional link back during reinstall similarly preserves an already-active consumer. Exact incoming pins, including selected optional pins, block dependency-version updates in this initial policy.

Successful update/uninstall returns 200 with the existing operation/action/module/state/version/revision fields; uninstall additionally returns `data_retained: true`. Historical key replay still requires current Owner authorization and recent authentication for these two actions. Changed payload returns 409. Unset/false retention confirmation is omitted from existing-action payload hashes, preserving pre-3D successful receipts; a replay does not re-resolve the release. Stale release fingerprints are rejected before new planning. Replays return the stored outcome, which is historical metadata rather than current activation authority.

## Transaction and recovery behavior

Migration 0006 extends operation actions and transient states UPDATING/UNINSTALLING. The existing organization control-row lock and one-pending-operation reservation serialize graph changes with role/lifecycle changes. Intent/state/start audit commit together. Apply rechecks current session/recent authentication/Owner, release, reservation and graph under the same lock. Update also requires server-owned entitlement; uninstall can remove access after entitlement loss.

Update applies only missing, checksummed tenant steps from the target's cumulative lineage. Step markers, module-owned DML, configuration/version/digests, dependency locks, stable state and success audit share one commit. It preserves the prior inactive stable state. Uninstall changes metadata and locks only: notes, workspace/installation identity, configuration, applied-step lineage, receipts and audit history remain. Business access is denied during transient/FAILED/UNINSTALLED states, and GET never retries an operation.

Apply failure rolls back all data/configuration/step/lock changes before the separate authorized failure record. Recovery restores the compatible prior stable snapshot and preserves retained data. Pending/failed keys never rerun handlers; retries need explicit recovery, a fresh preview and new key. Database/session/authorization outages leave a discoverable pending intent when failure recording cannot be authorized. Existing 5-second transaction/statement/async budgets, 2-second lock timeout and 30-second intent deadline remain.

## Retained reinstall

Use `action: install` on the retained UNINSTALLED row. If target_version is omitted, the server selects the retained version, preserving its configuration by default. A never-installed module selects the latest shipped version. Reinstalling another version over retained data is refused: reinstall the retained supported version first, then use the reviewed update path. This prevents an older adapter from opening later data.

Reinstall verifies exact retained package/manifest identity and step checksums, preserves the installation/workspace IDs, skips completed setup/upgrade steps and runs the compiled data-health check before committing. It finishes INSTALLED, never ACTIVE. Explicit activation is required. Notes and original note-create receipts remain usable only after current activation/permission checks pass; setup/data migration is not duplicated.

## Workspace Notes 0.2.0

The release ships both immutable 0.1.0 and reviewed 0.2.0 packages. A registered 0.1.0→0.2.0 adapter preserves maximum_body_length and defaults `default_category` to `general`; a complete explicit configuration can select `general` or `project`. Configuration version becomes 2. Navigation remains disabled until a real module screen ships in 3E.

Migration 0007 adds a nullable category column and a narrow runtime UPDATE(category) grant. Old 0.1.0 adapters continue to work without assigning category. Release migration does not backfill tenant data. The compiled `workspace_notes.upgrade.v2` step assigns only this tenant's uncategorized notes, leaving note/workspace IDs, titles, bodies and existing categories intact. It processes at most 1000 uncategorized rows synchronously; larger upgrades fail atomically and require a reviewed forward/batch repair. Category defaults affect new notes; changing configuration does not rewrite existing categories.

Note POST remains closed title/body input; category comes from validated server-side configuration. List responses now also include category (nullable for legacy data). Both versions retain their exact capability/permission guards. The original setup step and 0.1.0 artifact identity remain unchanged. Runtime readiness requires migrations 0006/0007 and the release wheel includes the new manifest/adapters.

Migration 0007 refuses downgrade when category data or v2 step lineage exists. Migration 0006 refuses incompatible retained operation history. Production recovery is a reviewed forward repair or compatible deployment; no automatic data-bearing schema downgrade is performed. The CI baseline-to-empty rehearsal clears only explicitly selected disposable fixtures after backup verification, using the guarded test helper.

## Evidence and scope

Real PostgreSQL/Redis and browser-proxy tests cover update/data preservation, recent authentication/recheck, Owner/Admin/Member denials, two tenants, stale plans, failed data/audit rollback, dependency blocking, active optional-consumer lock maintenance, uninstall/reinstall identity and lineage, bounded upgrade data, column grants/RLS and downgrade refusal. Backup restore includes nonempty 0.1/0.2 fixtures and compares categorized note content, not just row counts. See [Phase 3 status](../development/PHASE_3_STATUS.md) and its implementation PR for exact-head/main CI evidence.

Module screens and the complete user-facing journey remain Phase 3E. Staging/production hosting and live email remain separate deployment work.
