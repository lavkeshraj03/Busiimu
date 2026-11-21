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


## Phase 5 commercial workflow

All routes below are relative to `/api/v1/organizations/{organization_id}`. Use the Phase 4 APIs to create an active customer party, company and branch, unit, currency, product and SKU variants. The commercial walkthrough uses API calls to create all business data and runs in the disposable integration suite.

| Step | Routes and fields |
|---|---|
| Qualify a lead | POST `/leads` with `display_name`, `party_id` and optional `qualified`. PUT the lead with `qualified=true` and its current `If-Match`. |
| Open an opportunity | POST `/opportunities` with `display_name` and the active qualified `lead_id`. A lead has at most one opportunity. Successful quotation confirmation marks it won. |
| Quote and order | POST `/quotations` with `opportunity_id`, matching `customer_id`, `branch_id`, `currency_id` and 1–50 `lines`. Each line has a unique `variant_id`, `quantity` and `unit_price`. POST `/quotations/{quote_id}/orders` confirms that quotation once and returns the order in `confirmed` state. |
| Establish stock | POST `/warehouses` with `display_name`, `code` and `company_id`. POST `/stock-receipts` with `warehouse_id`, `variant_id` and `quantity`. GET `/warehouses/{warehouse_id}/stock/{variant_id}` returns on-hand, reserved and available quantities. GET `/stock-movements` shows immutable receipts and shipments. |
| Reserve and ship | POST `/sales-orders/{order_id}/reservations` with `warehouse_id` to reserve the complete order at one warehouse in the same company. POST `/sales-orders/{order_id}/fulfillment/ship` ships it. POST `/sales-orders/{order_id}/fulfillment/release` instead releases the reservation and restores the confirmed state. Each transition requires the current quoted order version in `If-Match`. |
| Set up posting accounts | POST `/accounts` with company, code, name and one `role` of `receivable`, `revenue` or `cash`. Each company has at most one account per role. |
| Invoice and collect | POST `/invoices` with `order_id` to post one invoice for a shipped order. POST `/invoices/{invoice_id}/payments` with decimal-string `amount` to record a partial or full payment. GET the invoice for amount, paid, and outstanding. GET `/invoices/{invoice_id}/journals` and `/accounts/{account_id}/balances` to reconcile postings. |

- Leads, opportunities, warehouses and accounts use the Phase 4 list, detail and versioned-replacement conventions. Collections of quotations, orders, movements, invoices and per-invoice journals return paginated lists. Quotation detail and order detail expose the immutable quote lines and commercial snapshot. Order detail also returns its ETag.
- Owner and Admin can read and write CRM, Sales, Inventory and Accounting. Member can read CRM, Sales and Inventory. Billing records and accounts require Accounting access. The conversion, fulfillment and invoice commands check the permissions of the participating domains. All writes use current tenant membership, same-origin CSRF protection and attributed audit. POST uses the existing mandatory idempotency key. An authorized same-key replay returns the recorded outcome; changed payload returns 409.
- Quantities and unit prices are decimal strings with up to eight integer digits and six fractional digits. A quantity must be positive and a price may be zero. The API multiplies each quantity and price exactly, rounds each line half up to the selected currency precision, and sums the rounded lines. Total must be positive. Currency code, precision, customer name, SKU, variant label, unit code and amounts are snapshotted. The test workflow supports products without a tax classification and one currency per document.
- Reservation increments reserved stock and checks the whole order before commit. Shipment removes reserved and on-hand quantities together and posts a matching movement. Release changes only reserved stock. A shortfall, stale version or failed audit rolls back the entire action. PostgreSQL also enforces `0 <= reserved <= on_hand`.
- Invoice posting debits the company receivable account and credits revenue for the same exact amount. Payments debit cash and credit the invoice's original receivable account. They use the invoice currency, respect its precision and cannot exceed outstanding. The tenant lock serializes competing payments. Postings are immutable and constrained to their invoice and company. Balances report debit, credit and net debit per currency from those postings.
- This initial workflow records manual stock receipts and payments and supports single-warehouse fulfillment. Tax calculation, exchange, purchases, stock valuation, credit notes, refunds and period close are separate capabilities.
- Migration `0010_commercial_workflow` requires the previous foundation revision and adds 14 FORCE RLS tables. Runtime DML excludes document, movement, payment and journal edits or deletion. Cross-domain handoffs call the owning application interface in the same transaction. Retained workflow data requires forward repair. Run the standard Compose migration command before starting the upgraded API.


## Purchase orders and warehouse receipts

All routes are relative to `/api/v1/organizations/{organization_id}`. Owners
and Admins have `purchase.read` and `purchase.write`. Posting receipts also
requires `inventory.write`. The API verifies tenant access and current
permissions for each request. All commands require CSRF and an
`Idempotency-Key`. Transitions and receipt posting also require the latest
quoted `If-Match` version from purchase order detail. An authorized retry with
the same operation, key, and payload returns the original result.

| Method and path | Contract |
|---|---|
| POST `/purchase-orders` | Create a draft RFQ with `supplier_id`, `branch_id`, `warehouse_id`, `currency_id` and 1–50 unique variant `lines` with `variant_id`, `quantity`, and `unit_price`. Returns `id`, `state`, and `version`. |
| GET `/purchase-orders` | Paginated summaries with supplier, destination, state, version, currency code, and amount. |
| GET `/purchase-orders/{id}` | Order summary, line snapshots and received and remaining quantities per line. Returns the current `ETag`. |
| POST `/purchase-orders/{id}/transitions/confirm` | Confirm the draft with no body. Returns the order ID, `confirmed` state and updated version. |
| POST `/purchase-orders/{id}/transitions/cancel` | Cancel a draft or confirmed order before any receipt, with no body. Returns the order ID, `cancelled` state and updated version. |
| POST `/purchase-orders/{id}/receipts` | Post `lines` with unique `order_line_id` values and positive `quantity` values up to the line's remaining quantity. Returns the receipt `id`, `order_id`, new order `version`, and `partially_received` or `received` state. |
| GET `/purchase-orders/{id}/receipts` | Paginated immutable receipt headers for this order. |
| GET `/purchase-orders/{id}/receipts/{receipt_id}` | Receipt header and lines with variant, order-line and Inventory movement IDs, and received quantity. |

Quantities and prices are decimal strings. Each line rounds its amount half up
to the order currency precision before summing. The API requires a positive
total, an active supplier, active references, a warehouse in the branch's
company, and items without a tax classification. Confirmation rechecks the
supplier and destination references and creates no stock. A posted receipt
changes Inventory stock, inserts the matching immutable movement and Purchase
receipt records, advances the order version, and writes their audits in the
same transaction. Purchase derives received quantities from the posted receipt
lines. Concurrent commands are serialized within the tenant. Stale versions,
invalid transitions, excess quantities, and changed payloads under a repeated
key return 409.

Migration `0014_purchase_workflow` adds four tenant tables with FORCE RLS,
tenant-inclusive references, and restricted runtime grants. Apply the standard
migration command before starting the upgraded API. Retained purchase data
requires forward repair. The slice tracks a single warehouse and currency per
order. Vendor bills, payments, returns, taxes, RFQ edits and sending, and stock
valuation remain separate work.

## Phase 6 internal events

Sales emits `sales.order.shipped` after successful shipment. Accounting emits `accounting.invoice.posted` after journal posting. Each version-1 envelope has `event_id`, `event_type`, `schema_version`, `occurred_at`, `producer`, `tenant_id`, `correlation_id`, nullable `causation_id` and `data.resource_id`. Event payloads carry the order or invoice ID. The allowlisted schema validates version, producer, tenant and shape.

The producer commits the outbox entry, domain mutation, audit and idempotency receipt together. A worker leases rows with PostgreSQL `SKIP LOCKED`, publishes persistent messages to a durable RabbitMQ quorum queue, and records publication after a mandatory publisher confirm. A crash after confirmation can cause duplicate delivery. The consumer compares each message with its canonical database envelope, inserts one activity row per event, and acknowledges only after commit. It reads event-owned data with a restricted worker role. Broker publication retries use bounded exponential backoff and an operator-visible terminal state. The consumer rejects invalid events and uses a quorum dead-letter queue for terminal broker deliveries.

| Method and route under `/api/v1/organizations/{organization_id}` | Access |
|---|---|
| GET `/event-schemas` | Owner or Admin. JSON Schema for supported versioned envelopes. |
| GET `/event-log` | Owner or Admin. Paginated delivery status, attempt count and safe failure reason. |
| POST `/event-log/{event_id}/redrives` | Owner with CSRF and `Idempotency-Key`. A dead outbox item returns to pending with the same event ID and an audit record. |
| GET `/commercial-activity` | Owner or Admin. Paginated, eventually consistent and deduplicated order/invoice activity. |

Run the standard migration command to deploy revision `0011_business_events`. Existing stacks can continue recording pending events while the worker is disabled. For the local worker, use the event fields from `.env.example` with separate generated passwords. The local generator supplies distinct values when creating a new `.env`. For an existing `.env`, set `EVENT_DATABASE_PASSWORD`, `EVENT_DATABASE_URL`, `EVENT_BROKER_USER`, `EVENT_BROKER_PASSWORD` and `EVENT_BROKER_URL` before rerunning the migration/provision command. Then run `docker compose -f compose.legacy.yaml --profile events up -d --wait rabbitmq event-worker`. RabbitMQ and the worker stay on the internal network. Staging and production broker connections require TLS.

Inspect dead outbox entries through the tenant API and use the owner action after resolving a publisher outage. Broker operators inspect `busiimu.commercial-activity.dead.v1` in the event virtual host. They can republish a valid original envelope through the same exchange after resolving a consumer outage. The producer event ID is the deduplication key. Retained outbox rows prevent destructive downgrade.


### Odoo 19 contact import

An Owner can import up to 50 active Odoo partners with POST `/integrations/odoo/partner-imports` under the organization API prefix. Use the standard CSRF header and an idempotency key. The request uses the deployment's approved Odoo origin, database and read-only API key. The connector is bound to one explicit organization through configuration. HTTPS is required except for loopback local/test instances. The client uses Odoo JSON-2 `res.partner/search_read` for the name, company flag, email and phone.

The import creates unmapped parties. Existing email matches and invalid contact data are counted as skipped for owner review. The source and external ID have a durable tenant-scoped mapping. Success saves the cursor, import receipt, Contacts audit and connector audit in one transaction. A failure upstream leaves the cursor available for retry. The network request runs before the write lock, and the API rechecks the session, tenant permission and cursor before saving. GET on the same route lists the tenant's paginated import history. Repeated POST with the same key returns its original summary. A fresh key continues from the latest committed cursor. The connector supports on-demand, create-only import.

Set `ODOO_TENANT_ID`, `ODOO_ORIGIN`, `ODOO_DATABASE` and `ODOO_API_KEY` privately after deploying migration `0012_odoo_partner_imports`. Choose an Odoo 19 instance whose JSON-2 API is available. The repository's integration job uses a disposable official Odoo image and a temporary key. Production configuration should use a dedicated Odoo user with least-privilege partner read access.


## Phase 7 commercial reporting

GET `/api/v1/organizations/{organization_id}/analytics/commercial-daily` requires the current tenant's `events.read` permission, granted to Owners and Admins. Members without this permission receive 403. Callers outside the organization receive 404 for a valid query.

Supply required `from_date` and `to_date` parameters as ISO dates. The inclusive range covers 1–90 UTC dates. Invalid ranges return 422. The response includes `from_date`, `to_date`, `timezone` (`UTC`), `last_projected_at` and `items`. Each item has `day`, `orders_shipped` and `invoices_posted`. Items are in ascending date order and include days with zero activity.

Counts use the deduplicated Phase 6 event projection and reflect committed business activity as the worker processes it. `last_projected_at` is the most recent projection time among events in the requested range, or null if the range contains no projected events. Enable the [Compose events profile](#phase-6-internal-events) to process queued events. The report reads the existing projection and requires no additional migration.

### Gemini Business Analyst demo

GET `/api/v1/organizations/{organization_id}/analytics/analyst` returns `{available}` after the current `events.read` check. POST on the same path requires that permission, the session's origin and CSRF headers, and a JSON body with `from_date`, `to_date` and `question`. Supported questions are `overview`, `shipments` and `invoices`. Dates follow the daily report's inclusive 1–90 UTC day contract.

The response includes a run `id`, `model`, generated `answer` and the exact authoritative `source` report used for the answer. Gemini receives a predefined question, report dates and aggregate counts. The service keeps the provider key server-side and sends no tenant ID, record IDs, customer details or documents. Use the source report for decisions involving business data. The analyst submits no domain mutations and has no access to model tools. Audit actions `analytics.analyst.requested` and `analytics.analyst.completed` use the same run ID and omit provider payloads. The API checks the session and permission again before returning any answer.

Use a Google AI Studio project on the free tier without billing enabled. Google's unpaid-service terms restrict sending confidential, sensitive and personal information. Set `GEMINI_API_KEY` and `GEMINI_DEMO_TENANT_ID` in the private local environment using a disposable tenant seeded only with synthetic data. Restart the API after changing these values. The demo is disabled in staging and production and is available in local/test for only the configured tenant. Local limits allow at most 3 requests per actor per minute and 5 per tenant per minute, with a 25-request daily tenant limit. The API returns 429 for exhausted local or provider quota and 503 for an unavailable provider. See [Google's Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing/) and [unpaid-service terms](https://ai.google.dev/gemini-api/terms).

### Document intake and keyword retrieval

The Documents screen uses `/api/v1/organizations/{organization_id}/knowledge`. Owners and Admins have `knowledge.read` and `knowledge.write`. Access applies to the organization's library and is checked on every request. Both tables enforce PostgreSQL FORCE RLS. A Member receives 403, and callers outside the organization receive 404. Writes require the normal session, origin and CSRF protections.

| Method and path | Contract |
|---|---|
| GET `/documents` | Paginated metadata for ready and unfinished documents. |
| POST `/documents` | JSON with `filename` ending in `.txt` and `text` containing up to 8192 bytes of UTF-8 plain text. Requires `Idempotency-Key` and returns 201 after indexing. |
| GET `/search?q=...` | Ranked keyword search across ready passages. Returns up to 10 matches by default and 20 at most. |
| GET `/documents/{id}/chunks/{ordinal}` | The same authorized passage with document ID, filename, chunk number, first source line and line count. |
| DELETE `/documents/{id}` | Withdraws citations and search results, deletes the original, and returns 204. Repeat after a 503 to finish an interrupted deletion. |

The API rejects binary formats, oversized inputs and scanner detections before storage. It limits upload attempts to 20 per minute per organization. It stores the original UTF-8 text in a private S3-compatible bucket and indexes passages in PostgreSQL. A network failure after reservation leaves a pending upload. The same actor, key and payload resume it. A changed payload or reuse after deletion returns 409. Keep the original file and operation key until the upload completes. Repeated deletion of a completed document succeeds, and audit records contain IDs and outcomes without document content. Search and citations use only the current ready index. This slice uses keyword ranking. Gemini stays on the separate synthetic commercial-report workflow.

For local development with synthetic text, apply the normal migration command and set these fields in the private `.env`:

```dotenv
DOCUMENT_STORAGE_ENDPOINT=http://documents-s3:9090
DOCUMENT_STORAGE_BUCKET=busiimu-documents
DOCUMENT_STORAGE_REGION=us-east-1
DOCUMENT_STORAGE_ACCESS_KEY=local-test-access
DOCUMENT_STORAGE_SECRET_KEY=local-test-secret
DOCUMENT_SCANNER_HOST=documents-scanner
DOCUMENT_SCANNER_PORT=3310
```

Run `docker compose -f compose.legacy.yaml --profile documents up -d documents-s3 documents-scanner`, let ClamAV load its signatures, and recreate the API with `docker compose -f compose.legacy.yaml up -d --build platform-api`. The document dependencies have no published host ports. S3Mock accepts local fixture credentials and is for testing. A deployed environment requires a private HTTPS S3-compatible endpoint, a dedicated unversioned bucket, restricted object credentials and a ClamAV daemon reachable only through the private scanner network. Back up the document bucket independently of PostgreSQL and verify both in recovery. See the [ClamAV protocol](https://docs.clamav.net/manual/Usage/ClamdProtocol.html) and [S3Mock documentation](https://github.com/adobe/S3Mock).

### Gemini document excerpts

POST `/api/v1/organizations/{organization_id}/knowledge/answers` takes `{"q":"search terms"}` in the configured synthetic Gemini demo organization. It requires `knowledge.read`, origin and CSRF checks. This operation shares the commercial analyst's actor and tenant limits. With no matching passages the API returns an empty excerpt list without calling Gemini.

The service ranks source passages within the current tenant and sends at most three passages to Gemini. The provider receives passage text and temporary numeric labels. It receives no search terms, tenant IDs, document IDs or filenames. Each returned excerpt must match a contiguous substring of its selected passage. The service rechecks the session, permission and every included passage before returning verified quotes with source citations. If evidence changed during the request, the API returns 409. Provider errors and unverifiable output return 503, and quota failures return 429. Audit records use the answer run ID without storing passage content.
