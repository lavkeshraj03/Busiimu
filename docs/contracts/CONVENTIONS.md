# Contract conventions

Status: accepted conventions, 17 November 2026. API implementation status is documented separately. Phase 3A implements module manifest validation/registry/planning; module lifecycle execution and event delivery remain later milestones.

## API

Use /api/v1, plural resource names, Pydantic schemas and generated OpenAPI. Request/response schemas explicitly allow writable fields to prevent mass assignment. JSON timestamps are UTC ISO 8601; IDs are UUID strings; financial amounts are decimal strings with currency. PATCH updates permitted fields only.

Initial list convention: limit (default 25, maximum 100), offset (default 0), explicit allowed filters and sort fields, stable ordering with ID tie-breaker. Envelope: {"items": [], "limit": 25, "offset": 0, "total": 0}. Change pagination contract through a reviewed versioned decision if measured needs require cursors.

Error envelope: {"error": {"code": "resource_not_found", "message": "Resource not found", "details": []}, "request_id": "..."}. Use 400 for invalid operation semantics, 401 for unauthenticated, 403 for denied capability, 404 for nonexistent or inaccessible tenant records, 409 for conflicts, 422 for schema validation, 429 for throttling and 503 for dependency unavailability. Never leak SQL, stack traces or another tenant's existence.

Generate/validate bounded request IDs and return X-Request-ID; correlation identifiers are for tracing, never authentication. Idempotency-Key is required for retryable consequential commands when introduced: scope by tenant, actor, operation and key; store a canonical payload hash and outcome; reject key reuse with a changed payload; define retention per operation. No automatic retry of unprotected writes.

Public health proposal: /health/live checks process responsiveness; /health/ready checks required PostgreSQL/Redis dependencies using bounded timeouts and returns 503 on failure. Do not expose connection strings or diagnostics. These endpoints and /api/v1/OpenAPI contracts must be documented and tested in Phase 1.

Document deprecations with migration guidance and an explicit retirement date before removal. Define endpoint limits as capabilities arrive; usage metering is separate.

## Domain events

Canonical name: domain.entity.action, for example crm.lead.created. Version is a separate schema_version integer. Envelope requires event_id, event_type, schema_version, occurred_at, producer, tenant_id, correlation_id, nullable causation_id and data. Use UTC timestamps and stable IDs; publish minimum necessary data and no secrets.

Contracts live in packages/event-schemas when implemented. Consumers validate schema, tenant and producer trust, acknowledge only after durable handling, and deduplicate with a durable consumer/event ID record. Delivery is at least once. Define aggregate sequence and ordering needs per event; do not assume global ordering.

Persist outbox records in the producer's business transaction. A dispatcher retries publication; duplicates remain possible. Specify retry/backoff bounds, dead-letter ownership, inspection/redrive authorization and reconciliation before rollout. Task queue payloads are not domain contracts. RabbitMQ/outbox implementation starts in Phase 6 unless a separately authorized earlier workflow requires it.

## Official module manifest contract

Phase 3 must implement a versioned JSON Schema, fixtures and semantic validator. Required contract groups:

| Field | Contract |
|---|---|
| manifest_version | Explicit supported schema version |
| name, version | Unique stable machine name; semantic package version |
| display_name, description, category, type | Descriptive metadata; initial type official only |
| compatibility | Supported platform version constraints |
| dependencies, optional_dependencies | Named modules with version constraints; no cycles or self-dependency |
| migrations | Ordered packaged migration identifiers, no executable input from tenant requests |
| capabilities | Named registered API capabilities; no arbitrary Python import paths or uploaded code |
| permissions | Unique domain.resource.action names |
| events | Published/subscribed event names with schema versions |
| navigation | Known local route, label and permission requirements |
| ai_tools | Empty or approved tool references with schemas, permissions and effect classification |
| configuration_schema | Versioned JSON Schema; secrets referenced separately, never embedded values |

Reject unknown structural fields, duplicate names, unsupported versions, broken references and incompatible dependency graphs. Syntax validation alone is insufficient. Tests must cover valid fixtures, malformed/unknown fields, incompatible constraints and semantic failures.

## Lifecycle and schema deployment

Trusted module code and DDL are deployed through releases globally; installation activates that deployed capability for an individual tenant. Tenant installation runs scoped data/configuration setup, not ad-hoc per-tenant migrations on shared tables. Route registration is global; every module API independently checks tenant activation and permissions. Hidden navigation is not access control.

Persist installation state/version, operation ID and failure reason. Lock installation operations per tenant, recheck dependencies under lock and make retries idempotent. Proposed states: INSTALLING → INSTALLED → CONFIGURING → ACTIVE; ACTIVE → SUSPENDED; installed states → UPDATING/UNINSTALLING; failures → FAILED with recorded prior state and explicit recovery. AVAILABLE and dependency validation are catalogue/preflight concepts. Final transition table and recovery tests are required in Phase 3.

Block suspension/uninstall when active dependents require the module unless an explicitly approved dependency operation handles them. Uninstall removes entitlement/configuration access by default and retains business records; deletion/export/retention require separately defined policies. Activation requires setup validation and records an audit event. Initial development entitlements are explicit local policy; billing is Phase 9, not an unrestricted entitlement bypass.
