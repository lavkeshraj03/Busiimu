# Phase 1 API implementation

Only operational health endpoints exist. Authentication, tenant context and business routes are later milestones; there is no unauthenticated business data API.

| Endpoint | Success | Failure |
|---|---|---|
| GET /health/live | 200 {"status":"ok"}; process responsiveness | Process unavailable |
| GET /health/ready | 200 {"status":"ok"}; PostgreSQL query, migrated foundation marker and Redis ping succeed | 503 dependencies_unavailable; no private diagnostics |
| GET /api/v1/openapi.json | Generated OpenAPI contracts | Standard errors |
| GET /api/v1/docs | Interactive API documentation | Standard errors |

Readiness checks run concurrently, each bounded by DEPENDENCY_TIMEOUT_SECONDS (default 2). A healthy process may be unready; liveness never requires database/cache access. The platform.foundation table is a technical migration marker, not a business feature. Its SELECT-only runtime grant is explicit in migration 0001_foundation.

Responses include X-Request-ID and Cache-Control: no-store. Bounded alphanumeric/underscore/hyphen request IDs are accepted; invalid/missing values are replaced by generated IDs. These IDs confer no authority. JSON request logs include safe IDs, method, status and duration, excluding URL query strings, credentials and request bodies.

Errors use the accepted envelope in CONVENTIONS.md. Missing routes return 404/resource_not_found, unsupported methods 405/method_not_allowed, validation errors 422/validation_error and unexpected failures 500/internal_error. Dependency exception messages never reach callers. The readiness 503 envelope is declared in OpenAPI. Tests verify envelopes, IDs, CORS, dependency failures, configuration and runtime database privileges.

CORS permits configured exact origins for GET checks, without credentials; new authenticated APIs must revise this deliberately with their security requirements. No permissions, domain events, module manifests or tenant tables are introduced by this phase.
