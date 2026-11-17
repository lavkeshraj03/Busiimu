# Phase 2 data ownership and tenant isolation

Status: proposed design for ADR-012. These are conceptual tables/functions and privileges, not migrations or implemented schema.

## Tables and owners

| Domain/schema | Proposed records | Scope and integrity |
|---|---|---|
| Identity / identity | users, sessions, challenge_tokens | Global user identities; canonical-email uniqueness; session/proof hashes unique; account state and session expiry/revocation |
| Tenancy / tenancy | organizations, memberships, invitations | Organization is tenant_id; unique (tenant_id,user_id) membership; explicit status and fixed role; invitation token hash/expiry/issuer |
| Tenancy / tenancy | organization_settings | One settings record per tenant; approved fields only; optimistic version column |
| Audit / audit | events | Explicit global or tenant scope, actor/session/request/action/resource/outcome/time; append-only for application credentials |
| Notifications / notifications | delivery_outbox | Scope, recipient/template, encrypted expiring payload, attempt/lease/next-attempt/outcome; no session or password data |

Use UUID IDs and UTC timestamptz. Tenant-owned references include tenant_id in uniqueness and composite FKs; a unique UUID alone is not tenant authorization. Invitations reference the issuing membership using (tenant_id,membership_id), not an arbitrary cross-tenant user pointer. A membership has one fixed role (owner/admin/member) in Phase 2; custom roles and multi-role assignments are later extensions. User IDs refer to Identity's published identity contract, not permission for tenancy repositories to query credential tables.

Do not add company/branch/workspace, products or modules merely because they appear in the target model. These remain later capabilities. Organization settings initially allow display name, timezone and locale; currency/accounting settings require their later domain decisions. Bound lengths and validate timezone identifiers. No recursive organization ownership model is introduced.

## Database roles

Keep migration/bootstrap credentials out of runtime. Existing busiimu_runtime remains a nonowner, NOSUPERUSER/NOBYPASSRLS tenant-application role with explicit grants. Add a separate restricted identity runtime role/connection pool for global identity repositories; busiimu_runtime must not read password hashes/session records. Both pools are held by the same trusted process: this narrows database privileges but does not isolate a fully compromised API process.

Migration-owned tables, schemas, policies and functions cannot be altered by runtime roles. Revoke PUBLIC CREATE and implicit function EXECUTE. Grant only required commands; never grant TRUNCATE, ownership, role membership that bypasses policies, or runtime SET ROLE into helper owners. Keep the existing SELECT-only foundation marker.

Enable and FORCE RLS on all tenant-owned tables before exposing them. Use both USING and WITH CHECK to constrain reads and writes; grant only necessary SQL commands. Global identity tables have explicit Identity-only access rules rather than a fictitious tenant ID. [PostgreSQL RLS semantics](https://www.postgresql.org/docs/current/ddl-rowsecurity.html).

## Request and transaction order

1. Identity validates the cookie, account state and unexpired/nonrevoked session; returns an immutable principal (user/session IDs and verified-email state).
2. Parse the requested organization UUID from the route. It is a selector only; reject conflicting organization selectors rather than guessing.
3. Start a database transaction and set app.actor_id using parameterized transaction-local set_config(...,true), derived only from the principal.
4. Use the narrow membership resolver to validate active membership and active organization; derive its current role. Set app.tenant_id locally only after validation.
5. Execute permission checks and tenant-aware application/repository operations on this same transaction/connection. Writes and their successful audit append commit together.
6. On every exit, commit/rollback and return the connection cleanly. Never use session-level SET or inherit actor/tenant values from a pooled connection. Revalidate context for each new transaction.

RLS predicates use current_setting(...,true) with safe missing/empty handling and compare both validated actor/tenant where appropriate. Missing context yields no rows or an authorization failure. Never interpolate an ID into SQL. RLS is defense in depth against application scoping mistakes, not a sandbox for arbitrary SQL execution: code holding runtime credentials must not execute user-supplied SQL or let user input set context.

Membership/role changes lock the organization membership-control row. Protected mutations use the same lock before their final authorization check so membership removal cannot race a privileged commit. Session revocation is effective on subsequent requests; do not claim it can undo an already committed or in-flight operation. Sensitive actions require recent reauthentication and appropriate transaction locks.

## Resolving membership before tenant context

A normal membership-table policy cannot require a tenant that has not been selected. It also must not recurse by querying itself to establish membership.

Propose narrow SECURITY DEFINER functions for list_my_organizations and resolve_my_membership. They verify the passed user matches transaction-local app.actor_id and return only that actor's minimal organization/membership records. Their dedicated NOLOGIN owner has explicitly limited SELECT rights and helper-specific policies on just the necessary tenancy tables; no ownership/superuser/BYPASSRLS, credential-table access or arbitrary search capability.

Fix the function search_path to pg_catalog, pg_temp (temporary schema explicitly last) and fully qualify every application object; permit no dynamic SQL or user-selected identifiers. Revoke EXECUTE FROM PUBLIC and grant only the intended runtime caller. Test forged actor arguments, missing context, changed search paths, temporary-object shadowing and unrelated-user enumeration. [Security-definer guidance](https://www.postgresql.org/docs/current/sql-createfunction.html#SQL-CREATEFUNCTION-SECURITY).

Use a separate narrow create_organization_with_owner operation for the initial tenant and first owner. It receives the validated actor, creates organization/membership and audit atomically with least-privilege bootstrap grants; callers cannot nominate another owner or arbitrary role. Its dedicated NOLOGIN helper owner gets only the required bootstrap privileges and explicit helper policies. Runtime gets no general tenant-creation bypass. Exact SQL and policy definitions require migration/negative tests before implementation is considered complete.

Invitation lookup/acceptance has its own minimal token-scoped function, because the recipient has no membership yet. Match the token hash, expiry, active organization and authenticated principal's verified canonical email. Identity supplies that email through its application contract; tenancy does not directly query Identity's private tables. Lock/recheck the invitation and issuer's current authority before accepting; insert membership and consume proof with one transaction/audit append. Invalid or inaccessible proofs return a uniform error. Do not grant general invitation-table access to nonmembers.

## Roles and ownership invariants

| Capability | Owner | Admin | Member |
|---|---|---|---|
| Read organization and own membership | Yes | Yes | Yes |
| Read member list | Yes | Yes | No (own membership only) |
| Update organization settings | Yes | Yes | No |
| Invite/revoke Member invitations | Yes | Yes | No |
| Invite/assign Admin | Yes | No | No |
| Remove/change Member | Yes | Yes, other Members only | No |
| Remove/change Admin | Yes | No | No |
| Transfer ownership | Yes, reauthenticated | No | No |
| Read tenant audit | Yes | Yes | No |

No role can assign a capability it lacks. Fixed permission strings are versioned in the Authorization domain and backend checked; navigation is derived from these results. Examples: platform.organization.read/update, platform.membership.read/manage, platform.invitation.manage, platform.owner.transfer, platform.audit.read. Identity/session operations do not need a tenant permission.

Creation yields one owner. Generic membership endpoints cannot grant/revoke owner. Ownership transfer locks the organization, promotes an active verified existing member and demotes the previous owner atomically; no intermediate ownerless state. Membership removal/leave cannot remove the last owner. Locking must defeat concurrent last-owner changes, not just a count check. Invitation acceptance cannot create duplicate membership, override an existing role or resurrect a removed membership silently; conflicts require an explicit authorized resolution.

## Audit and delivery integrity

Audit domain accepts an explicit principal/context and appends through its own application interface using the transaction shared with the action. Grant runtime INSERT and scoped SELECT only; deny UPDATE/DELETE/TRUNCATE. Global auth events use an explicit global scope and constrained identity-role grants; do not expose them in organization audit listings. Redact credentials, proofs, cookies, CSRF values and sensitive payloads. Administrative database owners can still alter storage; application append-only access is not an absolute tamper-proof guarantee.

Notification outbox insertion uses the same transaction as issuing its proof; its encrypted payload expires and is removed after delivery/retention expiry. Delivery retries must not grant roles, consume proofs or create new tokens. Record sanitized failure metadata, never raw SMTP messages or URLs containing proofs. A bounded delivery lease prevents overlapping worker/drain invocations from duplicating normal delivery; SMTP ambiguity can still produce duplicate emails, so proof consumption remains single-use and replay safe.
