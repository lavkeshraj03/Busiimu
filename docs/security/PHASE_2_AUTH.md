# Phase 2 authentication and browser security

Status: proposed, for review with ADR-011. No authentication code is implemented by this document.

## Browser boundary

Browser → same-origin /api/v1 requests on the Next.js web origin → fixed internal Platform API origin. Implement a narrow fixed-destination forwarding layer for /api/v1; preserve Set-Cookie, request IDs, methods and status codes, bound request sizes/timeouts, and reject destination overrides. The API owns authentication and authorization; Next.js forwards it rather than duplicating identity rules. Health checks remain direct operational endpoints.

Set WEB_ORIGIN explicitly (local http://localhost:3000; an HTTPS origin for nonlocal deployment). Compare the incoming Origin to configured values, never derive trust from Host, forwarded headers or client-selected callback URLs. Test the proxy's actual cookie/header behavior; do not assume rewrites automatically meet this contract. SSR forwards only the session needed by its fixed internal API destination; never forward cookies to arbitrary URLs or cache personalized fetches/pages.

Phase 2 does not support third-party browser origins or public bearer-token clients. Direct API integration, mobile/OIDC and service credentials need separate designs. UI authentication checks improve navigation but confer no API authority.

## Password and account policy

Use Argon2id through a maintained library, automatic unique salts and encoded parameters. Proposed starting floor: 19 MiB memory, 2 iterations, parallelism 1; benchmark on the constrained local Mac and target server, cap concurrent hashing, and raise cost when feasible. Never reduce below the reviewed floor to pass tests. Rehash after a successful login when parameters change. Do not implement password cryptography manually. [Password-storage reference](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html).

Proposed product policy: passwords 15–128 characters, spaces/Unicode permitted, no trimming/truncation or arbitrary composition rules. Bound request bytes separately and reject oversized inputs before hashing. Do not normalize passwords. Use generic authentication/recovery failures; verify a fixed dummy hash for unknown users to reduce simple enumeration differences. Test relative code paths; do not claim perfect timing equality.

Email policy for this initial product: one canonical account per normalized email; trim surrounding whitespace, validate syntax, normalize the domain and case-fold the account identifier consistently across registration/login/invites. Do not collapse plus aliases or provider-specific dots. This intentionally does not support case-sensitive mailbox distinctions; document and test it. Store original delivery/display spelling separately. Database uniqueness resolves races.

User states: pending_verification, active and disabled. A pending user may log in only to a restricted verification/account session; cannot create/join/access organizations. Disabled users lose all sessions and deny new login. Customer account deletion and disabling are not exposed in Phase 2: define retention, ownership transfer and last-owner handling before adding those management operations. An operational disable must follow that reviewed lifecycle rather than silently leaving organizations without an eligible owner. Email change, MFA, SSO, passkeys and administrator account recovery remain separate scope; do not offer a database-edit recovery shortcut.

## Opaque sessions

Generate a fresh cryptographically random 256-bit token on login. Store SHA-256(token), user ID, session ID, issued/last-seen/absolute-expiry/revoked timestamps and an independent random CSRF token in identity.sessions. Never persist or return the raw authentication token except through Set-Cookie. The stored CSRF token alone cannot authenticate a session; it must still be redacted from logs. PostgreSQL is authoritative; Redis is not the durable session store. [Session reference](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html).

Proposed defaults: 30-minute idle timeout and 12-hour absolute timeout, no remember-me mode. Validate both using server time on every authenticated request; keep last-seen refresh bounded and atomic. Do not keep positive session/role caches that permit access after revocation. Proposed recent-authentication window: 5 minutes. Rotate session identifiers after successful authentication and privilege-sensitive reauthentication; never accept a supplied session ID as the new authenticated session. Logout revokes that session and clears the cookie; revoke-all/password reset/disable invalidate all applicable sessions.

Nonlocal cookie: __Host-busiimu_session, Secure, HttpOnly, SameSite=Lax, Path=/, no Domain; Max-Age no longer than the absolute lifetime. Local HTTP uses busiimu_session with Secure=false only when APP_ENV=local/test and WEB_ORIGIN is loopback. Fail startup for insecure staging/production configuration. Do not store browser authentication tokens in URLs, localStorage or sessionStorage. Return no-store headers on auth/personalized responses.

## CSRF and login CSRF

Use a synchronizer token in X-CSRF-Token for unsafe methods, plus strict Origin validation. The server validates the token in constant time against the current authenticated session's stored CSRF value. Obtain it from GET /api/v1/auth/csrf, keep it in browser memory and attach it only to the trusted same-origin API. HttpOnly authentication cookies remain unreadable to JavaScript. SameSite is defense in depth, not the entire CSRF strategy. [CSRF reference](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html).

Anonymous auth mutations also need protection. GET /auth/csrf may mint a rate-limited, 10-minute pre-session: random opaque HttpOnly cookie and Redis entry keyed by its hash, holding a random CSRF value. Protect register/login/recovery/reset/verification posts using this pre-session token and exact Origin. On login success destroy the pre-session and issue an unrelated authenticated session; never promote the anonymous identifier. This security-bootstrap GET creates no business action. Keep all other GET/HEAD handlers free of state-changing operations, including consuming reset/invitation links.

Reject missing/foreign/null Origin for browser mutations; require JSON for nonempty bodies and reject form/multipart auth submissions. Configure CORS/preflight narrowly and test the browser/proxy path, not only API mocks. Redis loss denies pre-session minting and rate-limited auth actions with 503; it must not disable CSRF or throttling. An XSS compromise can defeat CSRF, so eliminate unsafe HTML rendering and third-party scripts from token-handling pages and set a tested CSP compatible with Next.js before release.

## Verification, recovery and throttling

Verification and reset proofs are random 256-bit, purpose-specific, single-use tokens stored only as hashes in identity.challenge_tokens. Proposed expiries: verification 24 hours; recovery 30 minutes. A new request invalidates older proofs for that purpose. Request endpoints return the same 202 envelope for known and unknown addresses; enqueue only when appropriate. Apply atomic IP and canonical-account limits without retaining plaintext emails as Redis keys; use a dedicated HMAC key for account-rate keys.

Email links use a fixed configured WEB_ORIGIN and a URL fragment. The page captures the proof into memory, clears the fragment, then submits a CSRF-protected POST; GET/prefetch never consumes it. Do not build links from request Host. Templates include no analytics/tracking scripts. Password reset consumes the proof, changes the hash, revokes sessions and records audit in one transaction; do not automatically sign in. Normal password change requires current password/recent authentication and revokes other sessions. Expired/replayed/wrong-purpose proofs fail generically.

Proposed initial limits: login 5 attempts/account/5 minutes and 30/IP/5 minutes; registration 5/IP/hour; verification/recovery send 3/account/hour and 10/IP/hour. All values require load/abuse review. Use atomic Redis operations and bounded backoff, not permanent account lockouts an attacker can trigger. IP identity comes only from a validated trusted-proxy configuration; never trust arbitrary X-Forwarded-For. When limits cannot be enforced, return 503 rather than silently bypassing them. Responses may include Retry-After without revealing account existence.
