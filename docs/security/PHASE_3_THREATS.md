# Phase 3 threats and acceptance checks

Date: 19 November 2026. Status: full-engine verification requirements. Phase 3A contract/registry/planning evidence is in ../development/PHASE_3_STATUS.md; tenant lifecycle/RLS/module-browser results are not claimed by 3A.

| Threat or failure | Required control and evidence |
|---|---|
| Tenant uploads code/SQL/manifest URLs | No upload/install-from-URL API; strict closed schemas and compiled allowlist; malicious bodies, import paths and missing registry identifiers rejected |
| Manifest parser/schema abuse | Bounded bytes/depth/graph/search; duplicate-key/nonfinite-number rejection; supported offline schema subset; no remote references or regex-driven configuration execution |
| Invalid dependency resolution | Deterministic SemVer parsing, bounded backtracking and exact locks; incompatible diamonds, missing versions, required/optional cycles, prereleases and complexity exhaustion tested |
| Cross-tenant installations, operations or notes | Validated context, tenant-aware queries/composite FKs and FORCE RLS; actual runtime-role list/detail/write/recovery/lock tests across two organizations |
| Pool contamination | Commit, rollback, exception, timeout and cancellation followed by reused/unscoped connections expose no prior tenant state |
| Activation bypass through hidden APIs | Every capability independently checks state/version/entitlement/current role/dependencies; absent/INSTALLED/SUSPENDED/FAILED/UNINSTALLED and stale tabs denied |
| Manifest grants platform authority | Namespace/uniqueness/reference validation and server-owned role policy; business manifest cannot grant module.manage, owner transfer or another module's permissions |
| Concurrent lifecycle and membership changes | Existing organization row lock, fresh post-lock membership checks and one pending graph reservation; race install/install, suspend/write, update/uninstall and Owner removal/transfer |
| Duplicate or uncertain command | Canonical payload hash, scoped durable key, step uniqueness and operation lookup; replay cannot duplicate notes/setup or change a successful result |
| Crash creates partial setup or misleading state | Durable intent plus atomic apply/audit; inject failure at each commit boundary, terminate after intent and after apply commit, and recover explicitly without partial DML |
| Revoked actor continues an operation | Revalidate at apply; no background use of stale principal; current Owner alone can recover an abandoned intent; test actor removal/session revocation between phases |
| Dependency deactivation breaks a consumer | Repeat graph checks under lock; active required dependents block suspension and all installed required dependents block uninstall; optional absence fails only the affected optional feature |
| Unsafe update/deployment rollback | Packaged supported adapters, global schema gate, retained snapshots and release fingerprint; inject tenant upgrade failure, deploy incompatible registry, rehearse forward repair/restore |
| Uninstall erases business or shared data | Retained notes/setup lineage; no destructive cascade into Identity/Tenancy/audit; uninstall/reinstall restores access only after explicit reactivation, without duplicate seeding |
| Entitlement bypass | Explicit development allowlist policy; reject request entitlement flags; fail closed for unsupported nonlocal policy and test missing/revoked entitlement |
| Configuration or diagnostic leakage | Bounded nonsecret schema, Owner-only config/operation details, safe failure codes; no raw SQL, traces, tokens, free-text note bodies or full configuration in logs/audit |
| Inconsistent API instances/releases | Immutable catalogue fingerprint in plans/locks; mixed release or removed handler fails closed and rejects stale plans rather than choosing a different graph |

## Required browser and database journey

Use actual PostgreSQL/Redis, production web proxy/cookies and synthetic accounts. Owner A creates two organizations; activate Workspace Notes in A only and create a note. Confirm B cannot read A's note/operation/configuration through forged organization/resource IDs, and cannot call its own inactive note API. Invite a second user with controlled SMTP, prove Member read/denied create and Admin create/denied lifecycle behavior, then remove membership and test the stale tab.

Suspend A, prove direct reads/writes fail, configure while suspended, and reactivate. Update packaged 0.1.0 → 0.2.0 with existing notes preserved. Inject an upgrade/audit failure in the controlled test environment; prove no partial note/configuration/step changes and recover using the documented API. Uninstall with data retained, prove denial, reinstall without duplicate setup and explicitly reactivate. Inspect the authorized audit/operation history.

Use synthetic extra catalogue fixtures to exercise dependencies and cycles rather than adding real CRM/Contacts modules prematurely. Test actual runtime-role RLS and grants, not only a migration-owner connection. Include both Phase 2 → Phase 3 upgrade and fresh install, persistence across restart, meaningful nonempty backup restore, and recorded data-preserving rollback/forward-repair compatibility. Keep all Phase 2 tests, controlled SMTP and existing health/container scans intact.

## Release evidence

Record test counts/results, migration revision, release/catalogue fingerprint, reviewed commit and image identifiers in a Phase 3 status document as implementation proceeds. Run backend/frontend/integration/containers on the exact final PR head and unchanged base, then on merged main. This plan does not provision staging/production or establish customer readiness. Live SMTP remains disabled until deliberately configured by the user.
