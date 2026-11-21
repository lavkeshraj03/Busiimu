# Busiimu — System Architecture & Development Blueprint

> Historical blueprint for the previous Platform API. See the [current ERP architecture](BUSIIMU_SYSTEM_ARCHITECTURE.md).

**Document version:** 1.0  
**Status:** Proposed architecture baseline  
**Product:** Busiimu  
**Audience:** Codex, developers, technical reviewers and future contributors  
**Primary implementation language:** Python  
**Initial team:** One developer  
**Initial deployment:** Docker Compose on a VPS  
**Target deployment:** Kubernetes on AWS EKS when justified by scale and operational needs

---

## 0. Instructions for Codex

Treat this document as the **architectural source of truth** for the Busiimu project unless a newer, explicitly approved Architecture Decision Record (ADR) supersedes it.

When working in this repository:

1. Read this document and the repository's `README.md`, `AGENTS.md`, and relevant ADRs before making architectural changes.
2. Inspect the existing code before creating, moving, or replacing files.
3. Do not generate the entire platform in one pass. Implement only the requested milestone and its dependencies.
4. Preserve the architecture boundaries, naming conventions, security requirements and development sequence defined here.
5. Do not silently introduce a new framework, database, message broker, service, or deployment platform. Explain the trade-off and request approval when a material architectural decision is needed.
6. Prefer small, testable changes over large rewrites.
7. Do not create placeholder services that appear implemented but have no working behavior. Clearly label scaffolding and TODOs.
8. Never weaken tenant isolation, authorization, financial correctness, auditability or data integrity to make a feature easier to implement.
9. Every new API, event, permission, database migration and module manifest must be documented and tested.
10. Keep local development reproducible through Docker Compose and documented commands.

### Critical implementation interpretation

Busiimu has a **domain-driven, event-driven microservices target architecture**, but it is being built initially by one developer.

Therefore:

- Design clear domain and service boundaries from the beginning.
- Start with a small number of deployable service groups, not dozens of microservices.
- A module is a business capability; it is **not automatically a separate microservice**.
- Keep internal domain boundaries explicit so services can be extracted later.
- Do not introduce Kubernetes, Kafka, service mesh, or complex distributed infrastructure during the first development milestone.
- Use Docker Compose locally and for the initial controlled deployment.
- Extract a domain into an independently deployed service only when there is a concrete need for independent deployment, scaling, security isolation, ownership or reliability.

This is an intentional incremental strategy, not a change to the long-term product vision.

---

# 1. Product vision

Busiimu is an **AI-native, multi-tenant, modular business operating system** for SMEs, MSMEs and larger organizations.

It aims to bring business operations, connected external systems, analytics, AI assistance, automation, prediction and simulation into one extensible platform.

### Product promise

Businesses should be able to:

- Operate business workflows using installable applications.
- Start with a small set of applications and add more as they grow.
- Connect existing systems without being forced to migrate immediately.
- Understand business performance across different systems.
- Ask questions about authorized business data and receive evidence-backed answers.
- Forecast likely outcomes and simulate business decisions.
- Automate approved workflows with auditable AI agents.

### Product pillars

1. **Busiimu OS:** Native business applications such as CRM, Sales, Purchase, Inventory, Accounting, HR, Projects, POS, CMS and E-commerce.
2. **Busiimu Intelligence:** Business analytics, AI Business Analyst, RAG, forecasting, specialized agents, Digital Twin and simulation.
3. **Busiimu Ecosystem:** Connectors for external applications, an integration framework, module marketplace and future third-party developer SDK.

### Two operating modes

#### Native Mode

The customer operates workflows directly in Busiimu. Busiimu owns the operational records and workflows for the installed native applications.

#### Connected Mode

The customer keeps existing systems such as Odoo, ERPNext, Salesforce, Shopify, WooCommerce or other applications. Busiimu connects to them, normalizes permitted data and provides cross-system intelligence.

Both modes should use the same platform identity, tenant, permissions, integration and intelligence foundations.

---

# 2. Architecture principles

1. **API-first:** All business capabilities must have documented interfaces.
2. **Multi-tenant by design:** Tenant context and authorization are mandatory at every data access boundary.
3. **Domain ownership:** Each domain owns its data and business rules.
4. **Modular applications:** Business modules have manifests, dependencies, permissions, events, versions and lifecycle states.
5. **Event-driven integration:** Asynchronous domain events connect independently evolving domains.
6. **No cross-domain table access:** A domain must not directly manipulate another domain's private tables.
7. **Deterministic business logic:** Financial and inventory calculations must be implemented in tested application logic, not delegated to an LLM.
8. **AI with controlled capabilities:** Agents use permission-checked tools and auditable actions.
9. **Evidence-backed intelligence:** AI responses should identify source records, documents, assumptions or calculations where possible.
10. **Incremental distribution:** Start with a small deployment footprint and extract services when justified.
11. **Observability by design:** Logs, metrics, traces, correlation IDs and audit records are required.
12. **Reproducible releases:** Versioned builds, migrations, tests, staging validation and rollback plans are required.

---

# 3. High-level logical architecture

```text
                         BUSIIMU PLATFORM
              AI-NATIVE BUSINESS OPERATING SYSTEM
                                  |
                         CLIENT APPLICATIONS
                 +----------------+----------------+
                 |                |                |
              Web App          Admin App       Mobile App
              Next.js          Next.js         React Native
                 |                |                |
                 +----------------+----------------+
                                  |
                           API GATEWAY / EDGE
                                  |
                      IDENTITY + TENANT CONTEXT
                                  |
       +--------------------------+--------------------------+
       |                          |                          |
  PLATFORM DOMAIN            BUSINESS DOMAINS          INTELLIGENCE
       |                          |                          |
  Identity                   Contacts                  AI Orchestrator
  Tenancy                    CRM                       Agent Runtime
  Organizations              Sales                     RAG
  Permissions                 Purchase                  Model Router
  Subscriptions               Inventory                 Forecasting
  Module Registry             Accounting                Digital Twin
  Module Lifecycle            HR / Payroll              Simulation
  Audit                       Projects                  AI Automation
  Notifications               POS / Commerce            Evaluation
       |                          |                          |
       +--------------------------+--------------------------+
                                  |
                         INTEGRATION DOMAIN
                                  |
                 Odoo / ERPNext / Salesforce / Zoho
                 Shopify / WooCommerce / Other APIs
                                  |
                         EVENT INFRASTRUCTURE
                                  |
                         RabbitMQ (when needed)
                                  |
                          DATA INFRASTRUCTURE
                                  |
                PostgreSQL | Redis | Object Storage
                                  |
                    Analytics and reporting projections
```

This diagram describes logical domains and capabilities. It does not require every box to be a separately deployed process in the first release.

---

# 4. Domain and service boundaries

## 4.1 Platform domain

| Capability | Responsibility |
|---|---|
| Identity | Authentication, sessions, OAuth/OIDC integration, token lifecycle |
| Tenant | Tenant context, organization membership and tenant boundaries |
| Organization | Business profile, company, branch and workspace hierarchy |
| User | User profiles and invitations |
| Permission | Roles, permissions and policy evaluation |
| Subscription | Plans, billing integration, entitlements and limits |
| Module Registry | Available modules and compatible versions |
| Module Installer | Installation and activation orchestration |
| Dependency Manager | Required and optional dependency resolution |
| Lifecycle Manager | Install, configure, activate, suspend, update and uninstall |
| Audit | Security and business activity audit records |
| Notification | Email, SMS, push and in-app notifications |
| Feature Flags | Controlled feature exposure |
| Usage Metering | API, AI, storage, document and automation consumption |

## 4.2 Business domains

| Domain | Owns |
|---|---|
| Contacts | Shared parties, customer/supplier identities, addresses and contact details |
| CRM | Leads, opportunities, pipelines, activities and sales qualification |
| Sales | Quotations, sales orders, pricing and sales workflow |
| Purchase | Suppliers' commercial records, requests and purchase orders |
| Inventory | Warehouses, locations, stock ledger, reservations and movements |
| Accounting | Chart of accounts, journals, invoices, payments and financial statements |
| HR | Employee records, attendance and HR workflows |
| Payroll | Payroll calculations and payslips |
| Projects | Projects, tasks, milestones and timesheets |
| POS | Point-of-sale sessions, orders and payment workflow |
| Commerce | E-commerce catalogue, carts and orders |
| CMS | Websites, pages, content and forms |
| Marketing | Campaigns, audiences and automation |
| Support | Tickets, service workflows and customer support |

These are domain boundaries. Initially, multiple domains may live in one deployable Business Operations application, provided their internal ownership and interfaces remain clear.

## 4.3 Intelligence domains

| Domain | Responsibility |
|---|---|
| AI Orchestrator | Understand requests and coordinate agents |
| Agent Runtime | Execute specialized agents and workflows |
| Tool Registry | Discover capabilities exposed by installed modules |
| Model Router | Select model based on task, policy, cost and availability |
| RAG | Document ingestion, retrieval, ranking and citations |
| Embedding | Generate and version embeddings |
| Evaluation | Measure model, retrieval and agent quality |
| Forecasting | Time-series and predictive models |
| Digital Twin | Versioned representation of business state |
| Simulation | Reproducible what-if scenarios |
| AI Automation | Controlled workflow execution |

## 4.4 Integration domain

The integration domain provides:

- Connector registry.
- Credential and token management.
- API adapters.
- Webhook receivers.
- Scheduled synchronization.
- Data mapping and normalization.
- Conflict detection and resolution.
- Retry and dead-letter handling.
- Synchronization history.
- Connector-specific permissions.

Initial connectors to consider: Odoo, ERPNext, Shopify and WooCommerce. Add others based on customer demand.

---

# 5. Multi-tenant and organization model

The initial architecture should support shared infrastructure with strict tenant isolation.

Suggested hierarchy:

```text
Busiimu Platform
  |
  +-- User
  |
  +-- Organization A
  |     +-- Workspaces
  |     +-- Companies
  |     +-- Branches
  |     +-- Memberships
  |     +-- Installed Modules
  |     +-- Subscription / Entitlements
  |
  +-- Organization B
        +-- Workspaces
        +-- Companies
        +-- Branches
        +-- Memberships
        +-- Installed Modules
        +-- Subscription / Entitlements
```

A user may belong to multiple organizations and have different roles in each.

### Mandatory tenant security rules

- Resolve tenant context from authenticated membership and validated request context.
- Never trust a client-supplied tenant ID without membership and authorization checks.
- Include tenant scope in business records where appropriate.
- Use tenant-aware repositories and service methods.
- Use PostgreSQL Row-Level Security where appropriate as defense in depth.
- Scope cache keys, jobs, event payloads, object storage paths, logs, exports and analytics by tenant.
- Enforce tenant and permission filters before RAG retrieval results are passed to an LLM.
- Test cross-tenant access attempts for every relevant service.
- Ensure background jobs carry a validated tenant context.
- Prevent cross-tenant leakage through errors, logs, search, reports and generated files.

Do not treat frontend filtering as a security boundary.

### Data isolation evolution

Initial model: shared PostgreSQL cluster with tenant-scoped records and strict access controls.

Future option: dedicated database or isolated deployment for enterprise customers when commercial, regulatory or performance requirements justify it.

---

# 6. Module engine architecture

The module engine is a central differentiator and must be designed before building many business modules.

## 6.1 Module contract

Every official module should define:

- Unique name and version.
- Display name and description.
- Category and module type.
- Required dependencies.
- Optional dependencies.
- Compatibility requirements.
- Database migrations.
- API routes or capability registrations.
- Permissions.
- Published and subscribed events.
- Frontend navigation metadata.
- AI tool declarations, if applicable.
- Configuration schema.
- Tests and documentation.

Example illustrative manifest:

```json
{
  "name": "crm",
  "display_name": "CRM",
  "version": "1.0.0",
  "category": "business",
  "type": "official",
  "dependencies": ["core", "contacts"],
  "optional_dependencies": ["sales", "marketing"],
  "permissions": [
    "crm.lead.read",
    "crm.lead.create",
    "crm.lead.update",
    "crm.lead.delete"
  ],
  "events": {
    "publishes": [
      "crm.lead.created",
      "crm.lead.converted"
    ],
    "subscribes": [
      "contacts.customer.updated"
    ]
  },
  "navigation": {
    "enabled": true,
    "route": "/crm"
  }
}
```

This example is not yet the final schema. Define and validate a formal JSON Schema before relying on manifests in production.

## 6.2 Module lifecycle

```text
AVAILABLE
   |
   v
DEPENDENCY VALIDATION
   |
   v
INSTALLING
   |
   v
MIGRATIONS + REGISTRATION
   |
   v
INSTALLED
   |
   v
CONFIGURING
   |
   v
ACTIVE
   |
   +----> SUSPENDED
   |
   +----> UPDATING
   |
   +----> UNINSTALLING
```

Installation orchestration should:

1. Check subscription entitlement.
2. Validate module compatibility.
3. Resolve dependencies and detect cycles.
4. Acquire an installation lock.
5. Run versioned migrations safely.
6. Register permissions, APIs, events and navigation.
7. Register approved AI tools.
8. Create default configuration.
9. Record installation state and version.
10. Activate only after health checks pass.

Uninstallation must not silently destroy business records. Define archive, retention, dependency and data-export behavior.

## 6.3 Module versus microservice

These are separate concepts:

- **Module:** installable business capability and customer entitlement.
- **Service:** independently deployable runtime and data ownership boundary.

A module can be hosted by a service that contains several related modules. Do not force one deployment per module.

## 6.4 Third-party modules

Initially support trusted, versioned official packages only.

Future marketplace extensions must use a controlled extension model with:

- Signed packages.
- Declared permissions.
- Version compatibility.
- Resource limits.
- Sandboxed execution or remote extension services.
- Review and publishing workflow.
- Audit and revocation.

Never execute arbitrary third-party Python code inside the main API process.

---

# 7. Shared business data model

Create shared identity and reference capabilities, but preserve domain ownership.

Examples of shared entities:

- Party / Contact.
- Customer and Supplier roles.
- Address.
- Product and Product Variant.
- Product Category.
- Unit of Measure.
- Currency.
- Tax reference.
- Payment Terms.
- Company and Branch.

A shared entity should have a stable identifier and documented lifecycle.

Domain ownership examples:

- Contacts owns the party identity and contact details.
- CRM owns leads and opportunities.
- Sales owns quotations and orders.
- Inventory owns stock ledger and reservations.
- Accounting owns journal entries and financial balances.

Do not create a universal table that becomes the owner of every business concept. Shared data should be limited to genuinely shared identities and reference data.

---

# 8. Inter-service communication and events

Use two patterns:

## 8.1 Synchronous

Use REST for normal request/response APIs. Consider gRPC for internal communication only when there is a clear performance or contract benefit.

## 8.2 Asynchronous

Use domain events for work that can happen independently.

Illustrative workflow:

```text
CRM
  |
  | CustomerCreated
  v
Event Infrastructure
  |
  +--> Sales
  +--> Marketing
  +--> Analytics
```

Another workflow:

```text
Sales Order Confirmed
  |
  v
Inventory Reservation
  |
  v
Accounting Invoice Workflow
  |
  v
Analytics Projection
```

### Reliability requirements

- Transactional outbox for events produced from database transactions.
- Idempotent consumers.
- Event schema versioning.
- Retry with backoff.
- Dead-letter queues.
- Correlation and causation IDs.
- Event processing status and observability.
- Explicit ordering requirements where needed.
- Reconciliation for workflows that span services.

Do not assume distributed services share one ACID transaction. Use explicit workflow/saga patterns where a business process spans service boundaries.

### Initial messaging choice

RabbitMQ is the initial recommended broker when asynchronous event processing is introduced. Celery can execute background tasks using the selected broker. Keep business event contracts separate from task implementation details.

Do not add Kafka until event volume, replay, streaming or analytical requirements justify it.

---

# 9. Data and storage architecture

| Technology | Purpose |
|---|---|
| PostgreSQL | Transactional business and platform data |
| pgvector | Initial vector search for RAG |
| Redis | Cache, rate limits and ephemeral coordination |
| RabbitMQ | Asynchronous domain messaging |
| S3-compatible object storage | Documents, attachments and generated files |
| Celery | Background task execution |

### Database ownership

Each independently deployable service must own its data. Other services must use APIs or events, not direct access to private tables.

Initially, several service-owned schemas or databases can run on one PostgreSQL cluster. Separate database servers are not required per service.

### Data correctness

- Use decimal-safe numeric types for money.
- Store currency explicitly.
- Define timezone and date handling.
- Use immutable or auditable financial ledger patterns.
- Use migrations for all schema changes.
- Define transaction boundaries.
- Add indexes based on measured query patterns.
- Use backups and regularly test restores.
- Never rely on an LLM for accounting, tax or inventory calculations.

### Analytics

Initially build reporting projections from authorized domain data and events. A separate analytical database or warehouse can be introduced when reporting workloads justify it.

---

# 10. AI and model architecture

Busiimu should provide one shared intelligence platform with specialized agents.

```text
User Request
    |
Authentication + Tenant Context
    |
AI Orchestrator
    |
Intent / Policy / Task Planning
    |
    +--> Business Agent
    +--> Sales Agent
    +--> Finance Agent
    +--> Inventory Agent
    +--> Marketing Agent
    |
Tool Registry
    |
Permission-Checked Domain APIs
    |
Evidence / Results
    |
AI Response + Audit
```

### Model routing

Support model selection by:

- Task type.
- Model capability.
- Latency.
- Cost.
- Tenant policy.
- Data sensitivity.
- Availability.
- Context length.

Do not assume every task requires a GPU LLM. Business APIs, retrieval, calculations and many ML workloads can run on CPU infrastructure.

### AI action security

- Read-only by default.
- Tools must declare permissions and input/output schemas.
- Check user and tenant permissions at execution time.
- Require approval for consequential operations such as sending campaigns, changing prices, issuing refunds, posting financial transactions or modifying inventory.
- Record inputs, outputs, tool calls, approvals and outcomes.
- Add limits for loops, execution time, token usage and cost.
- Support cancellation and safe retries.

### Model development

Start with suitable open-source models and build evaluation, routing and serving capabilities. Fine-tuning can be introduced when there is a validated need. Pretraining a foundation model from scratch is not part of the initial product roadmap.

---

# 11. RAG architecture

```text
Document Upload
    |
File Validation + Malware Scanning
    |
Object Storage
    |
Document Processing
    |
Text / Table Extraction
    |
Chunking + Metadata
    |
Embedding Generation
    |
Vector + Keyword Index
    |
Tenant- and Permission-Filtered Retrieval
    |
Reranking
    |
Context Assembly
    |
LLM Response
    |
Source References
```

Initial formats: PDF, DOCX, XLSX, CSV and TXT.

Requirements:

- Tenant and access-control metadata on every document and chunk.
- Filter before context is passed to a model.
- Track source document, page/sheet and chunk references.
- Version ingestion and embedding pipelines.
- Support reprocessing and deletion.
- Treat documents as untrusted content; defend against prompt injection.
- Evaluate retrieval quality and answer grounding.
- Never expose another tenant's documents through retrieval, caches or citations.

Use PostgreSQL + pgvector initially. Consider a dedicated vector database only after measured needs justify it.

---

# 12. Digital Twin and Simulation

Digital Twin and Simulation are separate domains.

```text
Business Data
    |
Normalization + Data Quality
    |
Versioned Business State Snapshot
    |
Digital Twin Model
    |
Simulation Engine
    |
Scenario A / Scenario B / Scenario C
    |
Comparison + Prediction
    |
AI Explanation
    |
User Review / Approval
```

Example scenarios:

- Increase product price by 10%.
- Open another branch.
- Increase advertising spend by 20%.
- Change supplier or purchase volume.
- Forecast inventory demand.
- Estimate break-even timing.

Requirements:

- Explicit assumptions.
- Versioned input data and model versions.
- Reproducible calculations.
- Scenario comparison.
- Confidence and limitations.
- Separation of observed facts from predictions.
- Deterministic financial calculations.
- No automatic real-world action from a simulation without authorization.

---

# 13. Integration architecture

Each connector should implement a standard adapter contract.

Responsibilities:

- Authenticate with external provider.
- Read and write only permitted resources.
- Map external IDs to Busiimu IDs.
- Normalize data.
- Handle pagination and rate limits.
- Receive webhooks.
- Schedule synchronization.
- Detect conflicts.
- Retry transient failures.
- Record sync history.
- Support credential rotation and revocation.

Initial integration priorities:

1. Odoo.
2. ERPNext.
3. Shopify.
4. WooCommerce.

Add Salesforce, HubSpot, Zoho, QuickBooks, Xero and other providers based on validated customer demand.

Do not assume external systems have identical data models. Maintain explicit mapping and synchronization rules.

---

# 14. API and gateway standards

The public API should be versioned, documented and consistent.

Recommended conventions:

- Base path: `/api/v1`.
- REST resource naming.
- Pydantic request/response schemas.
- Consistent error envelope.
- Pagination, filtering and sorting standards.
- Idempotency keys for operations that may be retried.
- Request IDs and correlation IDs.
- Authentication and tenant authorization.
- Rate limits by IP, user, tenant, plan and endpoint where appropriate.
- OpenAPI documentation.
- Deprecation policy.

Kong is the proposed future API gateway. During initial development, a simpler reverse proxy or application entry point is acceptable. Do not add gateway complexity before there are multiple independently deployed services that need it.

Rate limiting and usage metering are different:
- Rate limiting controls request frequency.
- Usage metering records billable consumption such as AI tokens, documents, storage and automation executions.

---

# 15. Security architecture

Security is a release requirement, not a later enhancement.

Implement:

- Secure authentication and session lifecycle.
- RBAC and policy checks.
- Tenant isolation.
- Service-to-service authentication when services are separated.
- Input validation and output encoding.
- Rate limiting and abuse protection.
- Secret management.
- Encryption in transit and at rest.
- Audit logging.
- Backup and recovery.
- Dependency and container scanning.
- Secure file upload and malware scanning.
- AI tool permissions and approval flows.
- RAG tenant and permission filtering.
- Signed and sandboxed future marketplace packages.

Never store secrets in source code or commit `.env` files.

---

# 16. Observability and reliability

Adopt:

- Structured JSON logs.
- Request and correlation IDs.
- Metrics for API latency, errors, throughput and saturation.
- Database connection and query monitoring.
- Queue depth and consumer failure monitoring.
- Background job status.
- AI latency, tokens, cost and error monitoring.
- Distributed tracing when services are separated.
- Alerts for service health and critical workflows.

Recommended tools:

- Sentry for application errors.
- Prometheus for metrics.
- Grafana for dashboards.
- OpenTelemetry for traces and instrumentation.

Define health, readiness and liveness endpoints for deployable services.

---

# 17. Technology stack

The following is the proposed standard stack. Adopt components when their phase is reached.

| Layer | Technology |
|---|---|
| Web frontend | Next.js, React, TypeScript |
| UI | Tailwind CSS, shadcn/ui |
| Mobile (later) | React Native, Expo |
| Backend | FastAPI, Python |
| Validation | Pydantic |
| ORM | SQLAlchemy |
| Migrations | Alembic |
| Primary database | PostgreSQL |
| Vector search | pgvector |
| Cache | Redis |
| Messaging | RabbitMQ |
| Background jobs | Celery |
| Object storage | S3-compatible storage / AWS S3 |
| API contract | OpenAPI |
| Synchronous service APIs | REST; selective gRPC |
| AI serving | vLLM or suitable model server |
| ML | Scikit-learn, XGBoost, Statsmodels |
| Containers | Docker |
| Local orchestration | Docker Compose |
| Future orchestration | Kubernetes / AWS EKS |
| CI/CD | GitHub Actions |
| Error tracking | Sentry |
| Metrics | Prometheus |
| Dashboards | Grafana |
| Tracing | OpenTelemetry |
| Secrets (AWS) | AWS Secrets Manager |

Do not add a technology just because it appears in this list. Every dependency must have a clear use in the current milestone.

---

# 18. Repository and code organization

Use a monorepo initially. Keep independently deployable services in separate directories as they are extracted.

Illustrative target structure:

```text
busiimu/
├── apps/
│   ├── web/
│   ├── admin/
│   └── mobile/                  # Later
│
├── services/
│   ├── identity-service/
│   ├── tenant-service/
│   ├── module-service/
│   ├── subscription-service/
│   ├── business-service/        # Initial grouped business domains
│   ├── integration-service/
│   ├── notification-service/
│   ├── ai-orchestrator/
│   ├── rag-service/
│   ├── model-router/
│   ├── analytics-service/
│   ├── forecasting-service/
│   ├── digital-twin-service/
│   └── simulation-service/
│
├── packages/
│   ├── api-contracts/
│   ├── event-schemas/
│   ├── shared-python/
│   ├── frontend-ui/
│   └── sdk/                     # Later
│
├── infrastructure/
│   ├── docker/
│   ├── compose/
│   ├── reverse-proxy/
│   ├── monitoring/
│   ├── kubernetes/              # Later
│   └── terraform/               # Later
│
├── deployment/
│   ├── development/
│   ├── staging/
│   └── production/
│
├── docs/
│   ├── architecture/
│   ├── adr/
│   ├── api/
│   ├── database/
│   ├── security/
│   └── development/
│
├── tests/
│   ├── integration/
│   ├── contract/
│   ├── e2e/
│   └── performance/
│
├── compose.legacy.yaml
├── .env.example
├── README.md
└── AGENTS.md
```

This is the target repository shape, not a requirement to create every directory now. Create directories when their implementation begins.

### Initial deployment groups

For one developer, start with a small number of deployables:

1. Web application.
2. Platform API (identity, tenant, organization, permissions and module management initially grouped where appropriate).
3. Business API (initial business domains with internal boundaries).
4. Background worker.
5. PostgreSQL, Redis and object storage.

Add RabbitMQ when reliable asynchronous domain events are introduced. Split AI and integration workloads into separate services when their needs justify it.

---

# 19. Development, testing and release workflow

Required pipeline:

```text
VS Code
   |
Feature Branch
   |
GitHub Pull Request
   |
Lint + Type Check
   |
Unit Tests
   |
Integration / Contract Tests
   |
Build Docker Image
   |
Development Deployment
   |
Staging
   |
Sandbox / UAT
   |
Release Approval
   |
Production
```

### Environments

| Environment | Purpose |
|---|---|
| Local | Developer workstation and Docker Compose |
| Development | Integration testing |
| Staging | Release candidate validation |
| Customer Sandbox | Isolated customer experimentation |
| Production | Live customer workloads |

Staging is a deployment environment. A customer sandbox is an application-level isolated workspace. They are not interchangeable.

### Git strategy

Use a simple branch model:

- `main`: production-ready.
- `develop`: integrated development, if the team needs it.
- `feature/*`: feature branches.
- `release/*`: release preparation when useful.
- `hotfix/*`: urgent production fixes.

Protect `main`; require CI checks and review before merging.

### Tests required

- Unit tests.
- API tests.
- Database migration tests.
- Tenant isolation tests.
- Permission tests.
- Contract tests.
- Event consumer idempotency tests.
- Integration tests.
- End-to-end browser tests.
- Load and performance tests before significant scale-up.

### Release safety

- Version application images.
- Run migrations as controlled release steps.
- Back up before risky data migrations.
- Use backward-compatible schema changes where possible.
- Use feature flags for gradual rollout.
- Maintain rollback procedures.
- Test restore and rollback procedures rather than merely documenting them.

---

# 20. Infrastructure evolution

## Initial development and pilot

Use Docker Compose on a development machine and a VPS for controlled staging or early deployment.

```text
GitHub
  |
GitHub Actions
  |
Docker Images
  |
VPS / Docker Compose
  |
+------------------------------+
| Web                          |
| Platform API                 |
| Business API                 |
| Worker                       |
| PostgreSQL                   |
| Redis                        |
+------------------------------+
  |
Object Storage
  |
Optional separate GPU inference
```

Keep backups and object storage independent from the application VPS where practical.

## Future AWS architecture

```text
AWS
 |
Route 53
 |
CloudFront
 |
Application Load Balancer
 |
EKS
 |
+-------------------+-------------------+
|                   |                   |
Platform Services   Business Services   AI Services
|                   |                   |
RDS PostgreSQL      RDS PostgreSQL      GPU Inference
ElastiCache Redis   RabbitMQ            S3
S3                  S3                  Observability
```

Potential AWS services:

| Requirement | AWS service |
|---|---|
| Kubernetes | EKS |
| Container registry | ECR |
| Relational database | RDS PostgreSQL |
| Cache | ElastiCache |
| Object storage | S3 |
| Load balancing | Application Load Balancer |
| CDN | CloudFront |
| DNS | Route 53 |
| Secrets | Secrets Manager |
| Monitoring | CloudWatch plus selected observability stack |
| GPU inference | EC2 GPU instances or suitable managed compute |

EKS is a future option, not a day-one requirement. Evaluate its fixed and operational costs before migration.

---

# 21. Development roadmap — where to start

The full target architecture is broad. Build it in vertical, testable milestones.

## Phase 0 — Architecture and engineering standards

**Target: first milestone**

Create and approve:

1. Product scope and terminology.
2. System architecture.
3. Domain boundaries.
4. Initial deployment boundaries.
5. Database and tenant model.
6. Module manifest contract.
7. API conventions.
8. Event conventions.
9. Security baseline.
10. CI/CD and environment strategy.

Create ADRs for decisions that may change.

**Exit criteria:** The first implementation scope is clear and the architecture is documented.

## Phase 1 — Repository and local infrastructure

Implement:

- Monorepo.
- Next.js app.
- FastAPI application.
- PostgreSQL.
- Alembic.
- Redis.
- Docker Compose.
- Environment configuration.
- Linting and formatting.
- Pytest.
- Basic frontend tests.
- GitHub Actions.
- Health and readiness endpoints.
- Structured logging.

**Exit criteria:** A developer can clone the repository, configure environment variables, start the platform with documented commands and run passing tests.

## Phase 2 — Platform foundation

Implement:

1. User registration and login.
2. Secure session/token handling.
3. Organization creation.
4. Membership management.
5. Tenant context resolution.
6. Roles and permissions.
7. Audit logging.
8. Basic organization settings.

**Exit criteria:** A user can create an organization, invite another user, assign roles and access only authorized organization data. Cross-tenant isolation tests pass.

## Phase 3 — Module engine

Implement:

1. Manifest schema and validation.
2. Module registry.
3. Dependency resolver.
4. Dependency-cycle detection.
5. Installation state machine.
6. Versioned migrations.
7. Permission registration.
8. Navigation registration.
9. Activation and suspension.
10. Safe update and uninstall behavior.
11. Installed-module UI.

Start with one small demonstration module to prove the lifecycle.

**Exit criteria:** A tenant can install, configure, activate and deactivate a trusted official module, with state persisted and audited.

## Phase 4 — Shared business foundation

Implement:

- Contacts / Parties.
- Customers and supplier roles.
- Addresses.
- Products and variants.
- Units of measure.
- Currency references.
- Tax references where required.
- Company and branch model.

**Exit criteria:** Shared entities have stable IDs, tenant scope, permissions and APIs, and can be safely consumed by business domains.

## Phase 5 — First commercial business workflow

Build a complete vertical slice:

1. Contacts.
2. CRM leads and opportunities.
3. Sales quotations.
4. Sales orders.
5. Basic product catalogue.

Then add Inventory and Accounting with dedicated correctness tests.

**Exit criteria:** A real test business can execute a complete workflow without manual database intervention.

## Phase 6 — Event infrastructure and integrations

Implement:

- Event schema registry/versioning.
- Transactional outbox.
- RabbitMQ.
- Idempotent consumers.
- Retry and dead-letter handling.
- Event logs.
- First external connector.

**Exit criteria:** A business workflow can safely notify other domains without direct cross-domain table access or lost events.

## Phase 7 — Analytics and RAG

Implement:

- Reporting projections.
- Document upload and processing.
- Tenant-filtered retrieval.
- Source references.
- Embeddings and retrieval evaluation.
- AI Business Analyst read-only tools.

**Exit criteria:** A user can ask questions about authorized records and documents and receive answers with traceable evidence.

## Phase 8 — Advanced intelligence

Implement incrementally:

- Specialized agents.
- Model router.
- Usage metering.
- Forecasting.
- Digital Twin.
- Simulation.
- Approved AI automation.

**Exit criteria:** Every AI capability has evaluations, permission checks, usage controls and auditability.

## Phase 9 — Commercial ecosystem

Implement:

- Subscription billing.
- Module entitlements.
- Customer sandbox.
- Integration marketplace.
- Third-party SDK.
- Package signing and review.
- Enterprise isolation options.

**Exit criteria:** The platform can safely onboard and support paying customers and controlled extensions.

---

# 22. First commercial release scope

Do not wait for the entire target platform to be complete.

A reasonable first commercial release should include:

| Area | Initial capability |
|---|---|
| Platform | Authentication, organizations, memberships and permissions |
| Module engine | Official module catalogue and installation lifecycle |
| Contacts | Customers and suppliers |
| CRM | Leads, opportunities and activities |
| Sales | Quotations and sales orders |
| Products | Basic products, categories and pricing |
| Inventory | Basic stock and warehouse workflows, only after tested |
| Accounting | Carefully scoped invoicing and financial records, only after validated |
| Analytics | Basic operational dashboards |
| AI | Read-only Business Analyst with evidence and tenant-scoped access |

Do not advertise accounting, inventory or AI functionality as production-ready until the relevant workflows, edge cases, security and data correctness have been validated.

---

# 23. Non-negotiable engineering rules

1. Never access another domain's private tables directly.
2. Never trust tenant IDs from the client without authorization.
3. Never allow an LLM to perform financial calculations as the source of truth.
4. Never execute arbitrary third-party module code inside the main API process.
5. Never allow AI agents unrestricted write access.
6. Never release a database migration without a tested migration plan.
7. Never commit secrets.
8. Never treat staging and customer sandbox as the same environment.
9. Never add infrastructure without a current requirement.
10. Never create a service merely because a module exists.
11. Every business-critical action must be auditable.
12. Every asynchronous consumer must handle duplicate delivery safely.
13. Every tenant-scoped retrieval and background job must enforce tenant context.
14. Every module must declare dependencies, permissions and compatibility.
15. Every release must pass automated tests and controlled staging validation.

---

# 24. Initial definition of done

The first milestone, **Busiimu Core Platform v0.1**, is complete only when all of the following work:

- [ ] User can register and log in.
- [ ] User can create an organization.
- [ ] User can invite another user.
- [ ] Organization memberships are enforced.
- [ ] Roles and permissions are enforced by the backend.
- [ ] Tenant isolation tests pass.
- [ ] Module manifests are validated.
- [ ] Module dependencies are resolved.
- [ ] A trusted sample module can be installed.
- [ ] Module activation and deactivation work.
- [ ] Dynamic navigation reflects installed modules and permissions.
- [ ] Module actions are audited.
- [ ] Database migrations run from a clean database.
- [ ] Docker Compose starts the required local infrastructure.
- [ ] CI runs linting, type checks and tests.
- [ ] Setup and operational documentation is current.

---

# 25. Architecture decisions to record as ADRs

Create one ADR per significant decision. Initial suggested ADRs:

- ADR-001: Modular monolith first, domain-driven service extraction later.
- ADR-002: Multi-tenant shared PostgreSQL strategy.
- ADR-003: Module manifest and lifecycle design.
- ADR-004: Domain ownership and database boundaries.
- ADR-005: REST and event communication standards.
- ADR-006: RabbitMQ adoption criteria.
- ADR-007: AI tool permission and approval model.
- ADR-008: RAG tenant isolation and document security.
- ADR-009: Initial Docker Compose deployment.
- ADR-010: Kubernetes/EKS adoption criteria.

An ADR records context, options, decision, consequences and status.

---

# 26. Codex execution instructions: first task

Do not ask Codex to implement the complete architecture in one request.

Use this initial instruction after placing this file in the repository as `docs/architecture/BUSIIMU_SYSTEM_ARCHITECTURE.md`:

> Read `docs/architecture/BUSIIMU_SYSTEM_ARCHITECTURE.md`, `README.md` and `AGENTS.md` if present. Inspect the existing repository before making changes.
>
> We are beginning Phase 0 and Phase 1 only. Do not implement CRM, Accounting, Inventory, AI agents, RAG, Digital Twin, Simulation, Kubernetes or a collection of microservices yet.
>
> First, assess the repository and produce:
> 1. A summary of the existing structure and implementation.
> 2. A gap analysis against Phase 0 and Phase 1.
> 3. A proposed initial repository structure.
> 4. The minimum local development architecture and Docker Compose services.
> 5. The initial environment variable list in `.env.example` without real secrets.
> 6. A proposed GitHub Actions CI workflow.
> 7. A list of files that need to be created or changed.
> 8. Risks, assumptions and decisions requiring approval.
>
> Do not modify files until the assessment and implementation plan are presented and approved.
>
> After approval, implement only the agreed Phase 0/Phase 1 scope. Keep the implementation small, testable, documented and consistent with the architecture. Run the relevant checks and report exactly what works, what remains incomplete and how to run it locally.

---

## Final architectural direction

Busiimu's long-term architecture is **domain-driven, event-driven microservices**.

Its initial implementation should use a small number of deployable components with strict domain boundaries, not dozens of premature services.

The key distinction is:

- Design the entire platform now.
- Build the shared foundation first.
- Prove the module engine.
- Deliver complete business workflows.
- Add intelligence and integrations.
- Extract services and adopt Kubernetes when actual operating requirements justify them.

**The first development objective is Busiimu Core Platform v0.1—not the entire Busiimu ecosystem.**
