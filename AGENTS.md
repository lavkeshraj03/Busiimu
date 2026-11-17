# Repository guidance

Read README.md, docs/architecture/BUSIIMU_SYSTEM_ARCHITECTURE.md, the current milestone plan and relevant ADRs before changing architecture. Inspect existing files first.

## Scope and integrity

- Implement only the user-authorized milestone and its dependencies.
- Phase 0 and ADR-001 through ADR-010 were accepted on 17 November 2026. Phase 1 is implemented. Phase 2 design preparation is authorized; ADR-011 through ADR-013 remain Proposed. Do not represent the design as implemented or accepted.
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

Read docs/development/PHASE_2_PLAN.md and its linked auth, database, API and threat documents before Phase 2 runtime work. The design package is prepared for review; new ADRs remain Proposed until explicitly accepted. No authentication dependency, migration or product endpoint is implemented by these documents.
