# Phase 2 — platform foundation implementation plan

Date: 17 November 2026. Status: implemented; controlled SMTP and local security verification completed. See PHASE_2_STATUS.md for release evidence. ADRs 011–013 are accepted. The user selected controlled SMTP tests; live email delivery remains disabled.

## Repository assessment before Phase 2

Phase 1 has one web application and a grouped Platform API, working Compose startup, migration 0001_foundation, PostgreSQL/Redis readiness, structured request logs and CI. The database runtime role can only read the foundation marker. The frontend is a foundation status screen. No users, sessions, memberships, tenant repositories, RLS policies, authorization or audit persistence exist. Current CORS allows GET without credentials; the browser calls the API on a separate local port. These choices must change deliberately for authenticated browser workflows.

Existing stack and deployment groups remain. Authentication and tenancy stay inside the Platform API; no identity microservice, broker, Kubernetes or external identity platform is introduced.

## Review package

- [Authentication and browser security](../security/PHASE_2_AUTH.md)
- [Database, tenant bootstrap and RLS](../database/PHASE_2_MODEL.md)
- [Proposed API contracts](../contracts/PHASE_2_API.md)
- [Threats and release checks](../security/PHASE_2_THREATS.md)
- [ADR-011: browser authentication](../adr/ADR-011.md)
- [ADR-012: tenant bootstrap and RLS](../adr/ADR-012.md)
- [ADR-013: notification delivery](../adr/ADR-013.md)

## Implementation slices

| Slice | Working behavior and acceptance evidence |
|---|---|
| 2A — identity and session security | Registration, email verification, login/logout, current session, password recovery and revoke-all; protected browser UI; CSRF, throttling and real session expiry/revocation tests |
| 2B — organization bootstrap and tenant isolation | Verified user creates an organization and first owner atomically; organization selection validates membership per request; scoped settings and actual-runtime-role RLS/pool-reuse tests |
| 2C — memberships and authorization | Invite/accept/revoke, member management, Owner/Admin/Member permission matrix, atomic owner transfer and last-owner protection; role changes take effect on subsequent requests |
| 2D — audit and complete journey | Append-only global/security and tenant audit records, authorized audit view, organization settings, two-organization browser journey and upgrade/restore evidence |

Audit writing and isolation are required from the first affected operation, not postponed until 2D. Slice 2D completes their UI and end-to-end validation. A slice cannot expose tenant data before its RLS/authorization tests pass. Verification/recovery transport is tested against controlled SMTP, as selected by the user. This establishes the application transport contract; live email delivery remains a deployment prerequisite.

## Code organization

Create packages as their implementations begin under services/platform-api/src/busiimu_platform: identity, tenancy, authorization, audit and notifications. Each owns its repositories and application interfaces. Keep transaction/context utilities narrowly scoped; do not put cross-domain queries in a shared repository. Identity uses a distinct restricted database pool; tenancy/authorization/audit collaborate through explicit application contracts inside the existing process.

Frontend routes: /register, /login, /verify-email, /forgot-password, /reset-password, /organizations, /organizations/new, /organizations/[id]/settings, /organizations/[id]/members, /invitations/accept and /organizations/[id]/audit. Group authenticated pages behind a server/session check and still authorize every API call. Keep the current foundation/health view available as a development diagnostic, not a fake authenticated dashboard.

Add versioned migrations after 0001: identity/session tables; tenant bootstrap, memberships, constraints and RLS; invitations, audit and notification delivery as required by each slice. Exact revision names are implementation choices. Runtime access must not precede schema/privilege/policy installation in the same controlled migration. Test upgrade from Phase 1 with the foundation marker preserved, clean upgrade, role provisioning on an existing volume and application/schema rollback compatibility.

## Configuration and dependencies

Proposed settings: canonical WEB_ORIGIN; internal PLATFORM_API_ORIGIN for same-origin forwarding; cookie security mode derived from APP_ENV; session/pre-session durations; authentication rate-limit values; restricted IDENTITY_DATABASE_URL; SMTP host/port/username/password/from address and TLS policy; encrypted-mail payload key for the delivery outbox; a distinct account-rate-key HMAC secret. Existing DATABASE_URL remains the tenant-scoped runtime credential. Migration/admin credentials never reach the web/API runtime.

Installed and locked: pwdlib[argon2] for Argon2id, cryptography for authenticated outbox encryption, and email-validator for canonical account addresses. Controlled SMTP tests use aiosmtpd as a development dependency. Runtime dependencies are audited in CI. Use Python's SMTP client through a bounded adapter; select no paid provider by default. No JWT library is needed for the browser-session design.

## Email delivery boundary

Use a tenant/global scoped notification outbox with encrypted, expiring payloads, bounded retries and a lease. A bounded delivery command supports one-shot mode for tests and a polling form for real email delivery. When email is enabled, run the polling form as one lightweight notification worker from the same API image; this is a justified deployment-group addition for actual delivery, not a new framework or broker. In tests use controlled SMTP capture; a running worker, configured SMTP endpoint and retry verification are required for customer email delivery. Controlled SMTP tests are the authorized verification target for this implementation. Tokens must not appear in API success responses, console logs or a public developer inbox. A third-party email account/provider remains a deployment choice, not an inferred credential request.

## Accepted decisions

1. Opaque server sessions and same-origin browser access instead of browser JWTs (ADR-011).
2. Separate identity database privileges and narrow tenant bootstrap functions, with fail-closed RLS before release (ADR-012).
3. SMTP/outbox delivery and its encryption/key-management cost (ADR-013).
4. Initial policy defaults: fixed roles, session lifetimes, invitation expiry, email normalization and account lifecycle documented in the design.

The user explicitly authorized implementation and these decisions on 17 November 2026. Architectural departures still require review.

## Phase 2 completion gate

A verified user can register/login, create an organization, invite a second user, assign permitted roles, update authorized settings and see appropriate audit history. Two real organizations remain isolated across list/detail/mutation APIs, membership discovery, invitations and pooled connections. Session theft/CSRF/revocation/expiry and concurrent ownership/invitation cases pass. Backend, frontend, migrations, real database/RLS integration and browser CI pass on the exact reviewed head, followed by main. No CRM, module engine or AI implementation is part of this phase.
