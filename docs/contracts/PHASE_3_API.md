# Phase 3 proposed module API and browser contract

Date: 19 November 2026. Status: full-phase design. The installation/configuration/recovery subset is implemented in [PHASE_3B_API.md](PHASE_3B_API.md); activation/suspension/business API behavior is implemented in [PHASE_3C_API.md](PHASE_3C_API.md); update/uninstall/reinstall are implemented in [PHASE_3D_API.md](PHASE_3D_API.md); The 3E browser screens consume these contracts through the existing web proxy. Apply [contract conventions](CONVENTIONS.md), existing authentication/CSRF/origin checks, no-store headers and organization membership validation.

## Permissions

| Permission | Owner | Admin | Member |
|---|---|---|---|
| platform.module.read | Yes | Yes | Yes |
| platform.module.manage | Yes | No | No |
| workspace_notes.note.read | When ACTIVE and entitled | When ACTIVE and entitled | When ACTIVE and entitled |
| workspace_notes.note.create | When ACTIVE and entitled | When ACTIVE and entitled | No |

Only module-safe catalogue/status summaries are visible through module.read. Configuration, operation history, upgrade plans and recovery details require module.manage. Updates and uninstall additionally require recent authentication through the existing reauthentication flow. Custom roles and user-managed grant assignment are outside this phase.

## Endpoints under /api/v1

| Method/path | Behavior |
|---|---|
| GET /module-catalogue | Verified identity; allowlisted deployable catalogue summaries and release fingerprint; no tenant installation/configuration data |
| GET /organizations/{id}/modules | Current membership/module.read; paginated catalogue joined to this tenant's sanitized installed state and effective navigation |
| GET /organizations/{id}/modules/{name} | Module.read; sanitized status, installed/supported version and effective capabilities |
| GET /organizations/{id}/modules/{name}/configuration | Module.manage; nonsecret config/version/revision with ETag |
| POST /organizations/{id}/module-plans | Module.manage + CSRF; pure preflight for a typed lifecycle action and requested configuration/target version; no operation intent or audit of a successful mutation |
| POST /organizations/{id}/module-operations | Module.manage + CSRF; execute the bounded install/configure/activate/suspend/update/uninstall command using a fresh plan hash |
| GET /organizations/{id}/module-operations | Module.manage; paginated operation summaries, sanitized outcomes and deadlines |
| GET /organizations/{id}/module-operations/{operation_id} | Module.manage; tenant-scoped authoritative command status |
| POST /organizations/{id}/module-operations/{operation_id}/recoveries | Module.manage + CSRF; explicit recovery of a failed/overdue operation, not an automatic retry |
| GET /organizations/{id}/workspace-notes | Module read permission plus ACTIVE/entitlement/dependency guard; paginated plain-text notes |
| POST /organizations/{id}/workspace-notes | Module create permission plus the same guard; bounded note create and audit in one transaction |

The catalogue endpoint is a global reference-data exception; it must not expose tenant counts, foreign installation IDs or private configuration. The organization module list uses the URL tenant selector. Every operation/detail/demo-resource lookup includes that tenant, even when given a globally unique UUID.

Use typed closed request schemas. Plan/operation actions are install, configure, activate, suspend, update and uninstall. Body contains module_name, action, optional target_version and action-appropriate complete configuration. Reject supplied actor/tenant IDs, arbitrary manifests, handlers, entitlement flags, grants and unknown fields. Configuration is at most 4 KiB; the existing 16-KiB request boundary remains in effect. Plan output is a distinct response schema, never executable request data.

Execution additionally requires plan_hash, expected module revision (zero for absent installation), current release fingerprint and Idempotency-Key. A configuration command sends its complete validated configuration, not an ambiguous deep merge. Plan hashing binds the canonical body and graph snapshot; transaction-time authorization is still mandatory. Recovery requires expected operation revision, a typed restore/cancel decision and its own Idempotency-Key; it links rather than rewrites the original receipt. Note creation also requires Idempotency-Key.

Successful operation responses include operation_id, action, module_name, stable result state, installed version and new revision. Return 201 for a new successful install/note and 200 for other successful lifecycle commands; a replay returns the recorded status/result. Do not return raw exceptions, manifest code locations, private config to Members or a success state for a pending intent. If a response is lost, the authorized UI queries the operation and reuses the original key.

Configuration/detail reads expose integer revision ETags. Commands carry expected_revision and stale values return 409; if a future direct settings PATCH is introduced it must use If-Match consistently. Requests for module/operation records from another organization return 404. Inaccessible/inactive business module APIs also return a uniform 404 without leaking retained notes. A valid in-tenant role denial returns 403. Graph/state/stale-plan/unsupported-deployment/entitlement conflicts return 409 with bounded safe codes; invalid input returns 422, a required dependency outage 503, and setup/upgrade failures a sanitized error plus operation_id only for an authorized caller.

Lists follow limit 1–100 (default 25), nonnegative offset and stable name/ID or created_at/ID ordering with the existing envelope. Plans/operation statuses include catalogue fingerprints so the UI can explain that a new preview is required after a release.

## Audit actions

Use module.operation.started, module.operation.succeeded, module.operation.failed and module.operation.recovered, plus workspace_notes.note.created. These are audit action identifiers, not published domain events. The resource_id points to a tenant-scoped operation/note; operation records hold the validated module/action/version metadata. Do not add a broker or claim event delivery. Successful module data/state changes and their success audit commit together; started/failure/recovery records describe their own durable transactions.

## Browser journey

Open `/organizations/{id}/modules` from organization Settings to browse catalogue releases and the current organization's installation states. Owner controls show a dependency/change preview followed by explicit confirmation, progress/status, configuration and recovery. Admin/Member see readable status/navigation and no lifecycle controls. Backend denial must hold for direct API calls regardless of UI visibility.

Use server session checks and the existing same-origin request helper. Keep request keys stable after an uncertain response and reset them only for a new user command. GET/prefetch must never install, configure, activate, recover or consume a confirmation. Display module version, retained-data consequences and dependency blockers in ordinary language; keep registry internals and SQL out of product screens.

The web application registers `/organizations/{id}/workspace-notes` against the backend's effective `workspace_notes.notes.list` capability for both supported releases. This keeps the published 0.1.0 and 0.2.0 package identities intact. The note form also requires `workspace_notes.notes.create`. Suspending/uninstalling removes that navigation and denies the backend on subsequent requests, including stale tabs. Separate organization tabs keep explicit selectors. A removed membership must not retain module/configuration/operation access through cached UI state.

The Owner can inspect a failed or overdue operation and explicitly restore its previous installation state. Browser refresh/focus rechecks current access, and the server revalidates every preview, command and note request. Recovery uses the operation revision. A retry after an interrupted response reuses the same idempotency key and submitted payload.
