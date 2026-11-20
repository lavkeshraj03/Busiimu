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


## Phase 4A Contacts API

The Contacts domain in the Platform API owns parties and addresses. A party represents one person or organization and can carry both customer and supplier roles. IDs are stable UUIDs. The tenant is selected by the organization in the URL and authorized through current membership.

All routes are under `/api/v1/organizations/{organization_id}/parties`.

| Method and relative route | Behavior |
|---|---|
| GET / | Lists parties ordered by display name and ID. Optional `active=true` or `active=false` filters by state. |
| POST / | Creates a party and returns 201 with `{id}`. |
| GET /{party_id} | Returns the party and its quoted version ETag. |
| PUT /{party_id} | Replaces editable party fields and returns the record and new ETag. |
| GET /{party_id}/addresses | Lists the party's addresses ordered by creation timestamp and ID. |
| POST /{party_id}/addresses | Adds an address to an active party and returns 201 with `{id}`. |
| GET /{party_id}/addresses/{address_id} | Returns the address and its quoted version ETag. |
| PUT /{party_id}/addresses/{address_id} | Replaces editable address fields and returns the record and new ETag. |

- Owner, Admin and Member have `contacts.read`. Owner and Admin also have `contacts.write`. Writes require the existing origin and CSRF checks. Missing tenant access and wrong-parent lookups return 404. A current member without write access receives 403.
- Party creation requires `kind` of `person` or `organization` and a trimmed `display_name` of 1–160 characters. Kind is immutable. Optional `email` is normalized, and optional `phone` is a nonblank string up to 40 characters. `is_customer` and `is_supplier` default to false. `active` defaults to true.
- Address bodies require `label` (up to 80 characters), `line1` (up to 160), and `country_code` (two uppercase letters). Optional fields are `line2` (160), `locality` and `region` (120 each), and `postal_code` (24). `active` defaults to true. Country-code validation is structural in this slice.
- PUT requires a quoted integer `If-Match` from the latest read. Stale versions return 409. Editable fields omitted from a replacement take their creation defaults. Setting `active=false` archives a record while retaining its ID and stored data. Historical parties and addresses remain readable by current authorized members.
- Lists return `items`, `total`, `limit` and `offset`. Limit is 1–100 and defaults to 25. Records include `id`, `version` and `created_at`. Address records also include `party_id`.
- POST requires an `Idempotency-Key` of 1–128 ASCII letters, digits, or `._:-`. The tenant, actor and operation scope the key. Same normalized request replays the recorded ID after current authorization checks. Changing the request, including the parent party on address creation, returns 409. The Contacts receipt retains the ID and a request hash for the tenant lifetime.
- Mutation data, create receipts and attributed audit actions commit together. The actions are `contacts.party.created`, `contacts.party.updated`, `contacts.address.created` and `contacts.address.updated`. Audit records use stable resource IDs and exclude contact details.
- Migration `0008_contacts` adds three Contacts tables with FORCE RLS, composite tenant/party references, and narrow runtime grants. The API readiness check requires the Contacts tables. A downgrade with retained Contacts data requires a forward repair. The normal Compose migration command upgrades existing data.


## Phase 4 business foundation API

The remaining Phase 4 resources use the existing Platform API. Each collection is under `/api/v1/organizations/{organization_id}`. Resource IDs are stable UUIDs in an explicitly selected tenant.

| Collection | Owning domain | Create fields in addition to `display_name` and optional `active` |
|---|---|---|
| `companies` | Organization | `code` |
| `branches` | Organization | `code`, `company_id` |
| `units` | Reference Data | `code`, optional `symbol` |
| `currencies` | Reference Data | Three-uppercase-letter `code`, integer `minor_units` from 0 to 9 |
| `tax-references` | Reference Data | `code`, `jurisdiction` |
| `products` | Product Catalogue | `code`, `unit_id`, optional `description` and `tax_reference_id` |
| `variants` | Product Catalogue | `sku`, `product_id`, optional `attributes` |

- GET on a collection returns the page envelope with an optional `active` filter, ordered by display name and ID. Branch and variant lists also accept `parent_id` for their company and product, respectively. GET on an individual record returns its quoted version ETag.
- POST on a collection returns 201 with `{id}` and requires `Idempotency-Key`. The Platform API's tenant command receipt retains a normalized request hash and returned ID, scoped by tenant, actor, and operation. A same-key replay checks current permission and returns the original ID. Changed payload returns 409.
- PUT on an individual record replaces mutable fields and requires the latest quoted version in `If-Match`. It returns the record and incremented ETag. Stale writes and duplicate codes return 409. Bodies are closed to unknown fields. Read responses include `id`, `version`, and `created_at`.
- Codes and SKUs are 1–32 uppercase letters, digits, or `._-`, starting with a letter or digit. Company, unit, currency, product and variant identifiers are unique within the tenant for their collection. Branch codes are unique within the company. Tax codes are unique within the jurisdiction and tenant.
- `display_name` is 1–160 characters. Optional unit symbols are 1–24 characters. Tax jurisdictions are 1–80 characters. Optional product descriptions are 1–2000 characters. Variant attributes hold up to 16 named text values of up to 80 characters each.
- Codes, SKUs, parent IDs, currency precision, and tax jurisdictions are immutable. The product's unit and tax reference are editable. Use `active=false` to archive a record and take it out of active selection. Archived records and their historical references remain readable. An active branch, variant, or product create or edit requires active referenced records. Archiving a reference preserves existing links, so callers choosing records for new business use must inspect the referenced records' current state.
- Owner, Admin and Member have the `.read` permission for `organization.structure`, `reference_data` and `catalogue`. Owner and Admin also have each domain's `.write` permission. Current membership and CSRF rules apply. Unknown and cross-tenant record IDs return the same 404. Permission denials within a visible tenant return 403.
- Reference records are tenant-managed. Currency code checks enforce syntax. Tax references store reusable classifications; statutory rates, conversions, monetary amounts, inventory and tax calculation belong to consuming workflows.
- Domain writes and actor-attributed audit records commit together. The audit prefixes are `organization.company`, `organization.branch`, `reference_data.unit`, `reference_data.currency`, `reference_data.tax_reference`, `catalogue.product`, and `catalogue.variant`, with suffixes `.created` and `.updated`.
- Migration `0009_business_foundation` adds seven tenant tables with FORCE RLS, narrow runtime grants, and tenant-inclusive database constraints on parent and reference IDs. Catalogue validation reads Reference Data through its owning application interface. Readiness requires the deployed schema. Existing installations upgrade with the standard migration command, and retained data requires forward repair if the migration needs to be reversed.
