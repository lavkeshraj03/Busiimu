# Phase 2 threat model and verification gate

Status: release verification requirements. Actual evidence and any gaps are recorded in docs/development/PHASE_2_STATUS.md. Assets: credentials, sessions/proofs, organization membership/roles/settings, audit history and delivery secrets. Trust boundaries: browser/web forwarding, Platform API, its domain interfaces and database pools, Redis, PostgreSQL helper functions/RLS, SMTP and administrative migration access.

| Threat/failure | Required control | Verification evidence before release |
|---|---|---|
| Password disclosure/guessing | Argon2id, bounded hashing, no secret logs, generic failures and atomic account/IP limits | Hash verification/rehash and input bounds; unknown-user path; concurrency/load; log/response redaction |
| Session fixation/theft/replay | New opaque cookie, stored digest, expiry/revocation and correct cookie flags | Old/pre-session token fails after login; logout/reset/disable invalidate; idle/absolute time tests with controlled clock |
| Login or authenticated CSRF | Pre-session/session synchronizer token and fixed-origin checks | Missing/wrong/replayed-across-session token, malicious/null Origin, simple-form requests, actual browser/proxy tests |
| Cookie/proxy leakage | Same-origin fixed destination, no-store, no token storage in browser persistence | Forwarding headers/cookies checked; malicious callback/host cannot select upstream; SSR does not cache identity across users |
| Reset/verification link scanning | Fragment proof, explicit POST, purpose/expiry/single-use | GET/prefetch changes nothing; simultaneous consume permits one winner; no referrer/log proof leakage |
| Email/account enumeration | Uniform request envelopes and rate limits | Known/unknown request responses agree in status/shape; no global member/email search |
| Forged tenant/object IDs | Principal-derived context, membership validation, scoped repositories and RLS | Two tenants: list/detail/update/delete/audit/invitation requests cannot cross boundaries |
| Pooled connection leakage | Transaction-local actor/tenant and fail-closed missing context | Reuse one connection across A→B→unscoped after commit, rollback, timeout, cancellation and exception |
| Recursive or bypassed RLS | Nonowner runtime, FORCE RLS, narrow helper policies | Test as actual runtime role; no superuser/BYPASSRLS; inspect grants/function owners; table owner/superuser tests do not count |
| Bootstrap enumeration/escalation | Narrow owner/discovery/invitation functions | Other actor arguments rejected; functions cannot return unrelated memberships, create another user's owner or expose Identity tables |
| SQL/function search-path attacks | Parameterization, trusted search_path, qualified references, no runtime DDL/helper-role membership | Temporary-object shadowing, SQL-like input and direct unauthorized EXECUTE/SET ROLE/DDL fail |
| Role escalation or stale membership | Explicit grant matrix, fresh role checks, organization lock | Admin cannot promote self/others to owner/admin; removed/suspended membership denies next request; privileged mutation/removal race serialized |
| Ownerless organization | Atomic transfer, organization-level lock and last-owner invariant | Concurrent removals/transfers cannot yield zero owners; inactive/foreign target rejected |
| Invitation replay or privilege resurrection | Verified email binding, expiry, issuer-authority recheck, locked consume | Wrong recipient, old proof, revoked issuer, duplicate membership and cross-tenant invited-member ID all fail safely |
| Partial business/security state | Shared action/audit/outbox transaction | Inject failure before commit and prove no partial organization/membership/proof/action audit/scheduled delivery |
| Audit erasure/data leakage | Append-only grants, tenant read permission, redaction | UPDATE/DELETE/TRUNCATE denied as runtime; tenant audit cannot expose global auth or another tenant |
| Redis/SMTP unavailable | Explicit failure policy and bounded retry/lease | Security checks fail closed; delivery outage queues encrypted work and reports pending state without claiming mail sent |
| Delivery-secret compromise | Short proof lifetimes, encrypted outbox, restricted access, fixed links | Wrong/rotated key handling and key loss runbook; no proofs in API output/logs; expiry/revocation safe across retries |
| Bad migration/release | Fresh + Phase 1 upgrade and actual role setup | Preserve foundation marker/data, transactional grants/RLS setup, existing-volume credential provisioning, backward-compatible rollback or documented forward repair |

## Required browser journey

Use actual Postgres/Redis and controlled SMTP delivery in an isolated test environment. User A registers, verifies, logs in, creates Organization A, invites User B and exercises permitted roles. Create Organization B and seed distinct settings/memberships. Verify authorized navigation and API state, switch organizations in separate tabs, mutate/remove a membership, test a stale tab, then reset the password and prove old sessions fail. Inspect the authorized audit trail. Tests must assert denied API requests, not only hidden buttons.

Run browser tests through the same-origin web path and API security tests directly with explicit trusted-origin headers. Retain existing Phase 1 health/readiness/build/restart checks. Add one migration test for fresh schema, one for upgrade from 0001, and real-runtime-role isolation tests. Unit tests alone do not establish RLS, SMTP delivery or browser cookie/CSRF behavior.

## Release gate and operational gaps

All new APIs, permissions, schemas/migrations and notifications are documented and tested. All four CI jobs pass on the exact reviewed PR head and main using the current private GitHub Free manual merge gate. No automatic server-side private-branch protection is implied.

Before customer onboarding: configure working TLS and actual email delivery; validate rate limits/password-hash resource use; test backup restore; set retention and incident/recovery ownership; define support-assisted account recovery without secret sharing. Invitation email must not be replaced by copying a token from server logs. Do not label a partial local identity demo as finished Phase 2.
