# Phase 3 — module engine implementation plan

Date: 19 November 2026. Status: Phase 3A implemented following the user's authorization on 19 November 2026; slices 3B–3E implemented. The release gate is tracked separately in PHASE_3_STATUS.md. See PHASE_3_STATUS.md for validation/release evidence. ADR-003 already accepts trusted deployed modules, tenant activation, dependency locking and data retention on uninstall. This package specifies that decision; it does not mark a new ADR accepted.

## Starting point before Phase 3A

Phase 2 provides verified identities, opaque sessions, explicit organization selectors, fresh membership checks, fixed role permissions, transaction-local tenant context, FORCE RLS, audit writing and a same-origin web proxy. Reuse those boundaries. The current permission catalogue is a Python constant; no manifest loader, module registry, installation tables or module access guard exists yet.

Keep one web application and the existing grouped Platform API. Official module code and shared-table DDL arrive through reviewed releases. Tenant installation performs bounded tenant data/configuration work against already-deployed schema. No package download, arbitrary import path, tenant SQL, new microservice, broker or billing integration is introduced.

## Design package

- [Manifest contract, validation and resolver](../modules/MANIFEST.md)
- [Manifest JSON Schema](../modules/manifest.schema.json)
- [Workspace Notes 0.1.0 example](../modules/examples/workspace_notes-0.1.0.json)
- [Workspace Notes 0.2.0 update example](../modules/examples/workspace_notes-0.2.0.json)
- [Lifecycle, storage, locking and recovery](../modules/LIFECYCLE.md)
- [API, permissions and browser contract](../contracts/PHASE_3_API.md)
- [Threats and acceptance evidence](../security/PHASE_3_THREATS.md)
- [Design artifact validation results](../modules/VALIDATION.md)

The manifest schema is now shipped and validated by the Phase 3A library. The example manifests remain illustrative fixtures. The separate packaged Workspace Notes 0.1.0 ships real setup/schema with navigation disabled in 3B. See ../contracts/PHASE_3B_API.md for implemented endpoints; 3C activation/suspension and Notes HTTP access are described in ../contracts/PHASE_3C_API.md; 3D reviewed updates/uninstall/reinstall are described in ../contracts/PHASE_3D_API.md; The 3E browser screens are described in the [browser contract](../contracts/PHASE_3_API.md#browser-journey).

## Implementation slices

| Slice | Concrete deliverable | Required evidence |
|---|---|---|
| 3A — contract and registry | Strict JSON parsing, manifest/schema validation, semantic checks, immutable packaged catalogue and deterministic resolver | Positive/negative fixtures, duplicate JSON keys, unsupported schema/operators, missing references, version conflicts, required/selected-optional cycles and deterministic lock output |
| 3B — tenant installation | Engine tables, FORCE RLS, dependency locks, idempotent operation intents, tenant setup and failure/recovery records | Real runtime-role isolation; atomic setup/audit; lost response, retry, timeout and crash recovery; existing Phase 2 data preserved |
| 3C — access and lifecycle | Registered permission definitions, fixed role grants, navigation metadata, configuration, activation and suspension | Backend denial before activation/after suspension; current session/membership checks; dependent blocking and concurrent transition tests |
| 3D — update and uninstall | Reviewed version adapters, configuration/data upgrades, retained-data uninstall and explicit recovery | 0.1.0 → 0.2.0 update; injected migration failure; prior data intact; blocked dependent update/uninstall; reinstall without duplicate setup |
| 3E — installed-module UI and journey | Catalogue, dependency preview, operation status/recovery, settings and Workspace Notes screen | Two real organizations, different activation states, role changes and stale tabs through the actual web proxy; all four CI jobs and post-merge main pass |

Implement these as working increments on feature branches. Record evidence per slice rather than claiming the full engine after schema validation alone. Do not expose a new tenant table/API until its isolation and denied-permission checks pass.

## Phase 3A implementation scope

1. Add a module-engine package inside the existing Platform API when its implementation starts.
2. Select maintained JSON Schema/SemVer tooling, verify compatibility/advisories, pin through the existing lockfile and audit it. Do not reuse a transitive test dependency as an undeclared runtime dependency.
3. Implement bounded parsing and schema validation using the fixtures in this package.
4. Add semantic validation and the compiled, allowlisted registry. The examples alone must not become a trusted runtime catalogue.
5. Implement deterministic dependency planning against packaged inventory and the installed lock snapshot. Return safe, reproducible failures and a release-bound plan hash.
6. Add real contract/resolver tests. No database tables, application module navigation or installation success claims are needed to prove 3A.

## Demonstration module

Use Workspace Notes: tenant-scoped plain-text notes with a bounded title/body, a maximum-body-length setting, list/create APIs and registered read/create permissions. It has no financial calculations, uploads, HTML rendering, notifications, AI tools or published events. Owner/Admin can create; all active organization members can read while the module is active. Lifecycle management is Owner-only initially.

The second example adds a default-category setting and demonstrates a configuration-version upgrade. It remains an illustrative fixture. The separately packaged 0.2.0 release uses the actual 0007 category schema and preserves its published manifest. The 3E web route uses current backend capability metadata for navigation. Initial dependencies are empty; graph behavior is proved by additional synthetic registry fixtures, not unnecessary real business modules.

## Integration work that must not be missed

- Introduce Owner-only platform module read/manage checks with the first 3B operation routes; do not defer lifecycle authorization to 3C. Extend the current fixed permission catalogue through a validated registry while preserving every Phase 2 permission and grant. Registration does not create custom roles or let manifests grant platform permissions.
- Reuse the organization control-row lock and its existing lock order. Module state checks belong on every backend capability; navigation is only a view of those results.
- Keep audit writes in the affected transaction through the Audit domain interface. No direct modification of identity/tenancy data or module-owned notes from engine repositories.
- Use controlled release migrations with migration credentials. Add a forward-only Phase 2 upgrade path and restricted runtime grants before exposing endpoints.
- Extend the existing browser proxy allowlist only for the documented catalogue/tenant routes, and retain body limits, CSRF, fixed origin/destination and no-store behavior.
- Persist catalogue/release fingerprints so different API instances cannot silently resolve different inventories. A release requires compatible handlers for every still-supported installed version; otherwise deny affected module capabilities and report the deployment incompatibility.

## Completion gate

An Owner can preview dependencies, install, configure, activate, suspend, update, uninstall with data retained, and reinstall the official demo module. Operations are persisted, idempotent, permission checked and audited; stale/failed operations have an explicit recovery path. Member/Admin lifecycle attempts fail. Backend APIs deny inactive, unsupported or inaccessible modules regardless of visible navigation. Two organizations remain isolated through SQL, API and browser checks. Phase 2 authentication/recovery/tenancy and existing container checks continue passing.

Before merging runtime changes, review the complete diff, verify backend/frontend/integration/containers on the exact final PR head and unchanged base, then verify main after merge. Keep the repository private on the current GitHub Free workflow. Production hosting and live SMTP remain deployment work; this phase does not enable them.
