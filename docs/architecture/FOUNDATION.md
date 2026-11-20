# Foundation architecture

Status: accepted Phase 0 design, 17 November 2026.

## Runtime boundaries

Phase 1: browser → Next.js web → FastAPI Platform API → PostgreSQL and Redis. Local traffic stays on a Docker Compose network; expose only required developer ports, bind database/cache ports to loopback if host access is needed. The web and API are separate runtimes. Configure development CORS to an explicit local origin.

The Platform API initially groups identity, organizations, memberships, authorization, module management and audit. Keep separate domain packages and explicit application interfaces. Add grouped Business API when Phase 4/5 requires business workflows. Add worker and object storage when tasks and documents exist. Add broker when asynchronous domain integration begins. No admin/mobile application, AI runtime, Kubernetes, gateway product or empty services in Phase 1.

Future extracted services own their database credentials, migrations and private data. One PostgreSQL cluster may host multiple service databases/schemas. Shared physical infrastructure does not grant shared table access.

## Ownership map

| Owner | Records and responsibilities |
|---|---|
| Identity | Global users, credentials/sessions and identity lifecycle |
| Organization/tenancy | Organizations, memberships, companies, branches, workspaces, invitations |
| Authorization | Permission definitions, organization roles and scoped assignments |
| Module management | Trusted catalogue, dependency graph, tenant installations/configuration |
| Audit | Attributed security and business action history |
| Contacts | Parties, addresses and customer/supplier identities |
| Product Catalogue | Products and variants |
| Reference Data | Units of measure, currency codes and reusable tax references |
| CRM | Leads, opportunities and activities |
| Sales / Purchase | Their own commercial documents and workflow rules |
| Inventory | Stock movements, reservations and warehouses |
| Accounting | Journals, invoices, payments and balances |
| Integration | Credential references, external-ID mappings, sync state/conflicts |
| Intelligence | Authorized projections, document indexes and versioned analytical artifacts |

The approved Phase 4 ownership decision defines the Product Catalogue and Reference Data boundaries. The Phase 4 domains ship in the existing Platform API. Companies are the tenant’s own internal entities, and each branch belongs to one company. Parties represent external business identities. Catalogue uses stable Reference Data IDs through the owning application interface, with tenant-inclusive constraints on the current shared database. [ADR-004](../adr/ADR-004.md#phase-4-ownership-decision)

## Conceptual tenant model

- Global User has zero or more Memberships linking it to Organization with status and scoped role assignments.
- Organization is the initial tenant. Organization owns Company, Branch (under Company), Workspace and ModuleInstallation. The precise workspace/company relationship remains a Phase 2/4 modeling decision.
- Use UUID identifiers, explicit tenant_id for tenant-owned rows, UTC timezone-aware timestamps, and Decimal-compatible database numeric fields with explicit currency for money.
- Tenant is selected through request context and resolved against current authenticated active membership; client selection is only a selector, never authorization evidence.
- Tenant repositories require validated context. Deny missing context. Resource queries include tenant scope; never fetch an unscoped record and authorize only afterward.
- Tenant-owned uniqueness includes tenant_id. Composite references must prevent tenant A referencing tenant B even where object IDs are globally unique.
- Cross-domain identifiers are references, not permission to query another domain's private tables. Use application interfaces in the same process; APIs/events across services.
- Enforce RLS on tenant-owned tables before their release. Application roles must not own tables or have bypass privileges. Set tenant context transaction-locally and verify connection reuse cannot leak it. Use a separate migration role. Test with the actual runtime role.
- Global identity/registry tables require explicit access rules; do not apply tenant filters blindly to global data. Bootstrap membership validation must use a narrow reviewed path and cannot depend on trusting a supplied tenant.

Use Alembic for all DDL. Do not create speculative business tables in Phase 1. Migration CI must upgrade a clean database; later changes additionally test upgrade from the prior release and data preservation.

## Data outside PostgreSQL

Cache keys, storage paths, job envelopes, exports, retrieval indexes and projections carry tenant scope. Scoped names complement authorization; they do not replace it. Workers revalidate tenant status and applicable permissions when executing. Redis is not the authoritative ledger, tenant registry or durable domain event system.
