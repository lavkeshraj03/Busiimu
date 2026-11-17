# Security baseline

Status: accepted security requirements, 17 November 2026. Controls become implemented only with their milestone.

## Phase gates

Phase 1: validated configuration, no secrets in Git, explicit development origins, safe error responses, redacted structured logs, dependency/container scanning, database/cache kept private, bounded dependency checks and separate migration/runtime credentials. No unauthenticated business APIs. Local samples must never be described as production credentials.

Phase 2: threat-reviewed authentication/session design, secure password storage if passwords are used, secure cookie/token handling, CSRF protection for cookie-authenticated mutations, session revocation, throttling, invitation expiry/single use, backend RBAC, tenant constraints/RLS and audit. Define recovery and account lifecycle before customer onboarding. Test missing/forged tenant context, inactive memberships, cross-tenant list/detail/write access and pooled connection reuse.

Phase 3: official package allowlist, validated manifests, lifecycle authorization, dependency locks and auditable failures. Suspended/uninstalled modules must deny backend capabilities. No arbitrary tenant-provided Python execution.

Before production: TLS, secrets provisioning/rotation, least privilege infrastructure access, persistent volume protection, encrypted backups outside the application host where practical, tested restores, monitoring/alerts, incident ownership and documented recovery objectives. Set retention and deletion requirements for customer data and audit records. Do not use real customer records in CI.

Before uploads: validated file size/type, malware scanning, authorized object access and untrusted content handling. Before AI: tenant/permission filtering before retrieval, prompt-injection defenses, source evidence and permission checks at every tool execution. Read-only by default; consequential writes require explicit approval bound to action inputs with expiry and revalidation. Audit approved action outcome and bound usage, loops and runtime.

## Audit and logging

Audit records include tenant (or explicit global scope), actor, action, resource, UTC time, request/correlation IDs and outcome. Deny routine application update/delete of audit history. Define retention and privileged access separately. Never log passwords, tokens, full authorization headers or unredacted sensitive payloads. Application diagnostics and audit records have different access/retention requirements.

## Required failure tests as capabilities arrive

Check denied permissions as well as successful access; duplicate/replayed operations; tenant changes during jobs; document citation/cache leakage; revoked sessions/invitations; module API access when disabled; unauthorized exports and secret retrieval. Review the relevant threat surface at every milestone rather than claiming all future controls already exist.
