# Busiimu

AI-native, multi-tenant, modular business operating system.

## Busiimu ERP on Odoo Community

Start the ERP profile with `sh scripts/start-busiimu-erp.sh`. It runs the
Busiimu workspace and Odoo Community 19 on local port 8069 with its own
database and filestore. See the [ERP runbook and cutover notes](docs/development/BUSIIMU_ERP_CUTOVER.md).

## Previous Platform API and workspace

Phase 0 was approved on 17 November 2026. Phase 1 is implemented and all four hosted CI jobs pass: backend, frontend, database integration and containers. Image/secret scans, clean Docker Compose startup, migrations, readiness and restart persistence passed in GitHub Actions. Local desktop/mobile browser checks also passed. See [verification evidence and remaining environment/account setup](docs/development/PHASE_1_STATUS.md).

Phase 2 implements server sessions, verified accounts, organizations, memberships, permissions, invitations, audit history and encrypted SMTP delivery. See [Phase 2 verification status](docs/development/PHASE_2_STATUS.md). Live email delivery is disabled; the user selected controlled SMTP verification. Business module access is delivered incrementally below. This is not Core Platform v0.1 yet.

Phase 3A implements bounded manifest parsing, offline schema/semantic validation, a compiled registry and deterministic dependency planning. See [Phase 3 implementation status](docs/development/PHASE_3_STATUS.md) and the [full module engine plan](docs/development/PHASE_3_PLAN.md). Phase 3B adds Owner-only tenant installation/configuration/recovery, durable idempotent operations, FORCE RLS and real Workspace Notes setup. See the [implemented API contract](docs/contracts/PHASE_3B_API.md). Phase 3C adds explicit activation/suspension, current permission/dependency checks and plain-text Workspace Notes APIs. See the [3C contract](docs/contracts/PHASE_3C_API.md). Phase 3D adds reviewed 0.1.0→0.2.0 updates, uninstall with retained data and reinstall; see the [3D contract](docs/contracts/PHASE_3D_API.md). Installation/reinstall still finishes inactive. Phase 3E adds the organization Modules page and Workspace Notes screens, including Owner previews, settings, operation history and recovery. Local/test entitlements require explicit `MODULE_ENTITLEMENT_POLICY=development`; other environments deny this policy.

Phase 4 adds the shared business foundation. Contacts provides parties, addresses and shared customer/supplier roles. Organization provides internal companies and branches. Reference Data provides tenant-managed units, currencies and tax references. Product Catalogue provides products and SKU variants. See the [Contacts API](docs/contracts/CONVENTIONS.md#phase-4a-contacts-api), the [business foundation API](docs/contracts/CONVENTIONS.md#phase-4-business-foundation-api) and [domain ownership](docs/adr/ADR-004.md#phase-4-ownership-decision).

Phase 5 adds the first commercial workflow. Use the [commercial API](docs/contracts/CONVENTIONS.md#phase-5-commercial-workflow) to qualify a lead, confirm a quotation, reserve and ship stock, then post a single-currency invoice and record payments. The same workflow runs through authenticated APIs in the integration suite.

The Purchase backend adds supplier RFQs, order confirmation and partial or full warehouse receipts linked to immutable stock movements. See the [Purchase API](docs/contracts/CONVENTIONS.md#purchase-orders-and-warehouse-receipts) and [Odoo backend roadmap](docs/development/ODOO_BACKEND_ROADMAP.md).

The internal Phase 6 event pipeline captures shipped orders and posted invoices in the business transaction. The optional Compose events profile delivers them through RabbitMQ and produces a tenant-scoped activity feed. Phase 6 also includes an Owner-controlled Odoo 19 partner import. See the [event profile](docs/contracts/CONVENTIONS.md#phase-6-internal-events) and [connector contract](docs/contracts/CONVENTIONS.md#odoo-19-contact-import).

The Commercial activity screen and API give Owners and Admins a daily report for a selected UTC date range. It reports shipped orders and posted invoices from the tenant's event projection. See the [reporting contract](docs/contracts/CONVENTIONS.md#phase-7-commercial-reporting).

The Business Analyst demo can use Gemini 3.5 Flash-Lite to explain a synthetic organization's daily report. Configure `GEMINI_API_KEY` and `GEMINI_DEMO_TENANT_ID` privately for local or test use. See the [demo contract](docs/contracts/CONVENTIONS.md#gemini-business-analyst-demo).

The Documents screen gives Owners and Admins scanned UTF-8 text uploads, private storage, keyword search and source line citations. The optional documents profile supplies disposable local dependencies. See the [document contract and setup](docs/contracts/CONVENTIONS.md#document-intake-and-keyword-retrieval).

## Local startup

Requires Docker running, working registry access and several GB of free disk space. The startup sequence is verified both on a clean GitHub Linux runner and locally on this Mac (ARM64), including migrations and restart persistence.

```sh
python3 scripts/configure-local.py
docker compose config --quiet
docker compose build
docker compose up -d --wait postgres redis
docker compose run --rm migrate
docker compose up -d --wait platform-api web
```

Open http://localhost:3000 and http://localhost:8000/api/v1/docs. The homepage introduces the app catalog. After signing in, choose an organization to open its permission-filtered workspace. The diagnostic readiness screen is at /foundation. The environment generator refuses to overwrite .env and never prints generated passwords. Do not commit .env. `docker compose down` preserves PostgreSQL data.

## Documentation

- [Phase 3 implementation status](docs/development/PHASE_3_STATUS.md)
- [Phase 3 module engine plan](docs/development/PHASE_3_PLAN.md)
- [Phase 2 implementation plan](docs/development/PHASE_2_PLAN.md)

- [Setup, checks and troubleshooting](docs/development/LOCAL_SETUP.md)
- [Phase 1 evidence](docs/development/PHASE_1_STATUS.md)
- [Toolchain](docs/development/TOOLCHAIN.md)
- [Implemented API](docs/contracts/PHASE_1_API.md)
- [Development and release workflow](docs/development/WORKFLOW.md)
- [Foundation and tenant model](docs/architecture/FOUNDATION.md)
- [API, event and module conventions](docs/contracts/CONVENTIONS.md)
- [Security baseline](docs/security/BASELINE.md)
- [Accepted ADRs](docs/adr/README.md)
- [Phase 0 assessment](docs/architecture/PHASE_0.md)
- [Approved Phase 1 plan](docs/development/PHASE_1_PLAN.md)
- [Original blueprint](docs/architecture/BUSIIMU_SYSTEM_ARCHITECTURE.md)

Repository: https://github.com/lavkeshraj03/Busiimu (private). Hosted CI is configured and passing. Development continues on GitHub Free using reviewed PRs, passing CI and a local guard against direct main pushes. Native private-branch enforcement is unavailable on Free and is not represented as enabled. Staging and production remain outside Phase 1.

## GitHub Free workflow

After cloning, run `sh scripts/install-git-hooks.sh` to install the local main-push guard. Push feature branches, open PRs, and manually verify all four CI checks on the latest commit before merging. No GitHub Pro subscription is required for development. See [the free workflow and its enforcement limits](docs/development/WORKFLOW.md#current-no-cost-workflow).
