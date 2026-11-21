# Repository guidance

Read README.md, docs/architecture/BUSIIMU_SYSTEM_ARCHITECTURE.md, the current milestone plan and relevant ADRs before changing architecture. Inspect existing files first.

## Default backend

The Busiimu ERP architecture and the deployment in `compose.yaml` govern new
workspace runtime work. The original Platform API milestone rules below apply
to the legacy rollback deployment and its retained data.

## Scope and integrity

- Implement only the user-authorized milestone and its dependencies.
- Phase 0 and ADR-001 through ADR-010 were accepted on 17 November 2026. Phase 1 is implemented. Phase 2 implementation and ADR-011 through ADR-013 were authorized by the user on 17 November 2026. Report actual implementation and verification honestly.
- Preserve domain ownership, validated tenant context, backend authorization and auditability.
- A module is not automatically a service. Introduce infrastructure only for a current requirement.
- Never use LLM output as authoritative financial or inventory calculations.
- Never commit secrets, real customer data or local environment files.
- Never execute arbitrary third-party Python packages inside the API process.
- Review proposed decisions with the user before material architectural departures. Do not mark ADRs accepted without explicit approval.

## Change verification

Document and test new API contracts, permissions, events, migrations and module manifests when implemented. Run checks appropriate to the change and report actual results and remaining gaps. Keep Docker Compose setup instructions accurate. Test tenant isolation and permission failures when those capabilities exist.

Phase 1 implementation scope is in docs/development/PHASE_1_PLAN.md. Do not create future services or empty application directories in advance.

## Current GitHub Free workflow

The repository stays private on the existing plan. Native private-branch protection is unavailable; do not claim it is enabled or require Pro to continue development. Use feature branches and PRs, review the complete diff, and verify backend/frontend/integration/containers on the exact current PR head before merging. Recheck after any new commit or base change. Verify CI again on main after merge.

Run `sh scripts/install-git-hooks.sh` after cloning for the local main-push guard. Do not silently bypass it. This hook is a local accident-prevention measure, not GitHub server enforcement. See docs/development/WORKFLOW.md.

## Phase 2 design review

Read docs/development/PHASE_2_PLAN.md and its linked auth, database, API and threat documents before Phase 2 runtime work. ADRs 011–013 are accepted for implementation. Follow their security boundaries and complete the acceptance tests; documentation alone is not implemented functionality.


## Phase 3 scope

The user authorized Phase 3A implementation on 19 November 2026. See docs/development/PHASE_3_PLAN.md, docs/modules/MANIFEST.md and docs/development/PHASE_3_STATUS.md. ADR-003 already governs trusted deployed packages and tenant activation. Phase 3A covers parsing, semantic validation, compiled inventory and dependency planning; tenant installation/database/lifecycle/UI work belongs to later slices. Example manifests must not be published as trusted runtime modules without real compiled handlers and verified schema availability.

Phase 3B installation/configuration/recovery was authorized by the user’s next-slice instruction on 19 November 2026. See docs/contracts/PHASE_3B_API.md and PHASE_3_STATUS.md. Keep installs inactive; activation/business routes, update/uninstall and module UI remain 3C–3E. Live SMTP remains disabled.

Phase 3C activation/suspension and Workspace Notes API access was authorized by the user’s next-slice instruction on 19 November 2026. See docs/contracts/PHASE_3C_API.md. Preserve the published 0.1.0 package identity, current authorization on every request and the durable lifecycle/recovery protocol. Update/uninstall and module UI remain 3D/3E.

Phase 3D reviewed updates, retained-data uninstall and reinstall were authorized by the user’s next-slice instruction on 19 November 2026. See docs/contracts/PHASE_3D_API.md. Preserve published package identities, exact dependency pins, recent authentication and atomic data/step/audit recovery. Uninstall never deletes notes or lineage. Module UI remains 3E.

Phase 3E module catalogue, management, recovery and Workspace Notes UI were authorized by the user’s Phase 3 completion request on 20 November 2026. Use current backend capabilities to gate navigation and preserve both published package identities. The full milestone closes after the two-organization browser journey, all four PR checks and post-merge main verification.


## Phase 4 scope

The user approved the Phase 4 ownership decision and first Contacts slice on 20 November 2026. See ADR-004 and the Phase 4A Contacts contract in docs/contracts/CONVENTIONS.md. Keep Contacts inside the existing Platform API with its own schema, migration, authorization and audit actions. The user authorized the remaining Phase 4 slices on 20 November 2026. Organization owns internal companies and branches, Reference Data owns units, currencies and tax references, and Product Catalogue owns products and variants. Follow the Phase 4 contract in docs/contracts/CONVENTIONS.md. Sales, purchasing workflows, price/stock rules and financial calculations remain later phases.


## Phase 5 scope

The user authorized the complete first commercial workflow on 20 November 2026. CRM owns leads and opportunities, Sales owns quotations and orders, Inventory owns warehouses and stock, and Accounting owns invoices, payments and journal postings. Reuse Phase 4 records through their owning interfaces and keep the workflow in the existing Platform API. See the Phase 5 contract in docs/contracts/CONVENTIONS.md. Event infrastructure, external integrations and wider accounting policies belong to later phases.


## Phase 6 scope

The user authorized work on the remaining roadmap on 21 November 2026. The internal Phase 6 event pipeline follows ADR-005 and ADR-006. Only committed Sales and Accounting operations emit registered domain events, and the worker has no direct access to business records. Verify RabbitMQ and the tenant-scoped projection through disposable integration. The first connector uses disposable Odoo 19 verification as selected by the user. Later AI and billing verification use local or test mode first. Use approved test fixtures and retain owner authorization at connector writes.
