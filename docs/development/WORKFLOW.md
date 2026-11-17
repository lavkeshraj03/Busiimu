# Development, testing and release workflow

Status: accepted operating process, 17 November 2026. Actual CI/deployment setup is tracked in PHASE_1_STATUS.md.

## Daily changes

Use feature/* branches and pull requests into main. Use hotfix/* for urgent fixes; develop and release branches remain optional. Keep changes small and describe resulting behavior, validation and limitations. Solo review means an explicit self-review of the diff and CI results, not a fictitious second reviewer. Add independent required reviewers when collaborators exist. Use the merge gate below for the current private Free repository; never merge or release with failing required checks.

## Phase 1 CI checks

On pull requests and pushes to main, use least-privilege GitHub Actions permissions, pinned action revisions, locked dependencies and cancellation of superseded PR runs. Do not expose deployment secrets to pull requests or execute untrusted PR code with privileged workflow triggers.

Parallel jobs: backend lint/format/type checks and Pytest; frontend lint/format/TypeScript/tests/build; database migration checks against disposable PostgreSQL (Redis available where required); Docker build and image/dependency scanning. Validate Compose configuration without real secrets. Artifacts identify their commit. Configure exact tools/versions after compatibility verification in Phase 1 and document matching local commands.

Tests grow with implementation: API/config/health first; tenancy/permission tests in Phase 2; module contracts/lifecycle in Phase 3; business correctness and browser journeys in Phases 4/5; event contracts/idempotency/recovery in Phase 6; retrieval and agent evaluations in Phases 7/8. Load tests are a gate before significant scale-up. Do not create empty passing suites to imply coverage.

## Environments

Local uses Compose with synthetic data. A shared development deployment is added when integration needs it. Staging validates release candidates before production using isolated databases, secrets and storage; it must not accidentally send real campaigns or payments. UAT is a validation activity, initially performed in staging. A customer sandbox is a later application feature and is not a prerequisite to having staging.

Phase 1 does not provision hosting, GitHub credentials, a registry, production or a customer sandbox. Record those external setup steps as incomplete until actually configured.

## Release procedure before production exists

1. Merge a reviewed passing PR; build immutable commit-tagged images and record image digests.
2. Deploy candidate digests to staging with environment-specific configuration.
3. Review migration plan, take required backups, run migrations once as a controlled release job and verify readiness.
4. Run smoke tests, affected workflow/UAT checks and upgrade/data-preservation tests.
5. Record release approval with commit, digests, migration revision, evidence and approver.
6. Promote the same images to production; do not rebuild after staging approval.
7. Verify health, errors and the affected workflow; monitor workers/queues when introduced.

Use release tags such as v0.1.0 only when their definition of done passes. A documentation milestone is not a working Core Platform release.

## Recovery

Keep the prior image digests and configuration available. Prefer expand/contract migrations; application rollback works only while schema compatibility holds. Never automatically downgrade destructive database changes. Define and rehearse restore or forward repair, with a risk assessment of writes made since backup. Set RPO/RTO, backup schedule/retention and incident ownership before production, then test recovery rather than merely recording commands.

Phase 1 local verification and CI do not substitute for staging release validation.

## GitHub configuration status

Repository: https://github.com/lavkeshraj03/Busiimu (private). The user authorized its initial push. Hosted CI runs the backend, frontend, integration and containers checks.

GitHub refused branch-protection access with HTTP 403: "Upgrade to GitHub Pro or make this repository public to enable this feature." The repository remains private; no account plan or visibility change was made. [GitHub documents the plan requirement](https://docs.github.com/en/rest/branches/branch-protection).

[BRANCH_PROTECTION.json](BRANCH_PROTECTION.json) is the prepared configuration to apply after the account supports private-repository protection. It requires all four checks and up-to-date branches, applies to administrators, requires a pull request and resolved conversations, and prevents force pushes/deletion. The initial solo workflow requires zero external approving reviews; self-review remains mandatory. Increase the approving-review count when independent reviewers join. The file is configuration evidence, not a claim that protection is enabled.

## Current no-cost workflow

GitHub Pro is not required to develop Busiimu, keep this repository private, open pull requests or run the existing CI. Keep the current account plan and private visibility. Native private-branch protection/rulesets remain unavailable on this plan; that feature is not claimed to be enabled.

1. Work on a feature/fix branch and open a pull request into main.
2. Review the complete diff and verify backend, frontend, integration and containers all pass on the current PR head. Recheck after any new commit; do not rely on an older green run.
3. If main changes, update/retest the PR before merging. Resolve review conversations and explicitly self-review while working solo.
4. Squash-merge only after these checks. Verify the post-merge CI run before proceeding to another milestone or release.

After cloning, run `sh scripts/install-git-hooks.sh`. It configures only this checkout and refuses to replace existing custom hook configurations. The tracked pre-push hook blocks direct updates, force pushes and deletion of main from this checkout; feature branches remain usable. GitHub web/API merges and other checkouts are outside its scope, and local hooks can be bypassed. It is an accident-prevention guard, not server-side branch protection.

The guard is tested with disposable local Git remotes by `python3 -m unittest discover -s tests/tooling -v`; CI includes these seven tests in the backend job. The optional BRANCH_PROTECTION.json remains available if native enforcement is chosen later. No subscription upgrade or public-repository conversion is required for the current development workflow.
