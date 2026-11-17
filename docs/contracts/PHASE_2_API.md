# Phase 2 proposed API contract

Status: implemented API contract for Phase 2. Apply the accepted /api/v1, error-envelope, pagination and request-ID conventions. Mutation schemas reject unknown fields. All browser mutations validate Origin and the applicable CSRF token; every tenant route also validates current membership, role and active organization.

## Identity and session

| Method/path under /api/v1 | Behavior |
|---|---|
| GET /auth/csrf | No-store CSRF bootstrap for valid session or rate-limited pre-session; never business data |
| POST /auth/register | Validated email/password; uniform 202; create pending account and verification delivery when appropriate |
| POST /auth/email-verification-requests | Uniform 202; bounded resend, no existence disclosure |
| POST /auth/email-verifications | Consume single-use proof; activate account; invalidate restricted sessions and require login |
| POST /auth/login | Generic 401 on invalid login; 200 + fresh HttpOnly session cookie on success; pending users receive restricted verification state |
| GET /auth/session | Current sanitized user/account state and session expiry; 401 if invalid; never session token/hash |
| POST /auth/logout | Revoke current session and clear cookie; CSRF protected; safe repeated logout uses an appropriate pre-session challenge when already unauthenticated |
| POST /auth/session-revocations | Reauthenticated revoke-all, clear current cookie |
| POST /auth/password-reset-requests | Uniform 202; queue bounded recovery delivery only for eligible account |
| POST /auth/password-resets | Consume proof, replace hash and revoke sessions atomically; 204, no auto-login |
| PUT /auth/password | Current-password/recent-authentication check; change password and revoke other sessions |
| POST /auth/reauthentication | Check current password and record a short recent-auth window; does not create organization authority |

GET /auth/session returns user ID, display email, verification/account status and expiry; no cross-tenant details. Organization discovery uses its own endpoint. Login, registration and recovery must not accept role, user ID, tenant ID, hash, verification state or admin flags from request bodies.

## Organizations and membership

| Method/path | Permission and effect |
|---|---|
| GET /organizations | Authenticated verified user; own active organization summaries only |
| POST /organizations | Verified active identity; create organization and owner atomically; support scoped Idempotency-Key |
| GET /organizations/{id} | Active membership; sanitized profile |
| GET/PATCH /organizations/{id}/settings | Read membership; update requires organization.update and optimistic version/If-Match |
| GET /organizations/{id}/memberships | membership.read; Member retrieves only self through GET /organizations/{id}/memberships/me |
| PATCH /organizations/{id}/memberships/{membership_id} | Role changes bounded by grant matrix; no owner assignment |
| DELETE /organizations/{id}/memberships/{membership_id} | Permission-checked removal; no last-owner deletion |
| POST /organizations/{id}/membership-departures | Leave own organization; refuse last owner |
| POST /organizations/{id}/ownership-transfers | Reauthenticated owner; atomic promotion/demotion with current target membership and idempotency key |
| GET/POST /organizations/{id}/invitations | Authorized list/issue; allow only roles the issuer may grant; issue returns ID/state, never raw proof |
| DELETE /organizations/{id}/invitations/{invitation_id} | Authorized pending-proof revocation |
| POST /invitation-acceptances | Authenticated verified recipient + token; resolve tenant through narrow proof lookup, never client authority |
| GET /organizations/{id}/audit-events | audit.read; tenant-filtered pagination; redacted records |

The organization selector is explicit in URLs rather than a mutable global session tenant. Tabs can work in different organizations without a last-selected-tenant race. The UI may remember a selected ID for navigation only; every request is revalidated. Global invitation acceptance is an explicit capability exception, never a general unscoped tenant endpoint.

Invitation default expiry: 72 hours. Reissue rotates proof and invalidates the old one. Owner role is not invitational. Acceptance locks and checks current issuer authority and membership state; duplicate/replayed acceptance cannot change roles. Existing membership conflicts return a safe 409 after verifying token/recipient scope. Errors for foreign organization/resource IDs use 404 without existence disclosure.

Use 401 for missing/invalid authentication, 403 for denied in-tenant capability/CSRF or unverified account, 404 for foreign/missing resources, 409 for state/version/ownership conflicts, 422 for malformed schemas, 429 for enforceable rate limits and 503 when required security dependencies fail. Do not return validation details containing passwords or proofs. Concurrent settings changes fail with 409 and preserve the prior value; timestamps and IDs remain accepted canonical types.

Permission registration is a documented fixed platform catalogue in Phase 2; dynamic module permission registration belongs to Phase 3. OpenAPI examples use synthetic identities only and never copy local .env credentials or live proofs.

## Implemented details

Organization creation, invitation issue and ownership transfer require `Idempotency-Key` (1–128 characters). Reusing a key with a different payload fails with 409. Keys are scoped to actor, operation and organization; organization creation scopes to its creator. Ownership-transfer replay returns the original success after the previous owner becomes Admin, without granting new authority. Use a fresh key for a new command, and retain the existing key when retrying an uncertain response.

Settings reads return an ETag containing the integer version. PATCH requires matching `If-Match`; stale values fail with 409. Only display name, timezone and locale are accepted. Role, status, ownership and arbitrary extra fields cannot be patched through settings.

Organization/membership/invitation/audit lists accept `limit` (1–100, default 25) and nonnegative `offset`, and return `items`, `limit`, `offset`, `total`. Organization discovery sorts the actor's active organizations by case-folded name and ID, and paginates this result. No other actor's directory is exposed.

Current session includes `email_delivery_configured`, reflecting the operator's deployment flag; it does not guarantee SMTP delivery. Proof-issue responses state that email is queued, and never state that it was sent. Verification/reset/invitation proofs are never returned by APIs. Bodies are bounded to 16 KiB at the web and API boundaries, including actual bytes rather than only trusting Content-Length. Streaming browser mutations require a bounded JSON body; direct chunked API mutations are rejected.

The Phase 2 fixed permission catalogue is in `authorization/service.py`, with these version-1 strings: `platform.organization.read`, `platform.organization.update`, `platform.membership.read`, `platform.membership.manage`, `platform.invitation.manage`, `platform.owner.transfer`, `platform.audit.read`. This is a fixed catalogue, not the future module registration system.
