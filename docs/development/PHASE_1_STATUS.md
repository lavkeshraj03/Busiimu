# Phase 1 status

17 November 2026 — foundation verified in hosted CI and on the local Mac. Development continues privately on GitHub Free; native private-branch enforcement is not enabled.

## Implemented foundation

Next.js/React/TypeScript web, FastAPI settings/health/OpenAPI/errors/JSON request logging, SQLAlchemy/psycopg, PostgreSQL/Alembic, Redis checks, restricted runtime database credentials, Docker Compose, dependency locks, tests and GitHub Actions.

## Verification evidence

| Check | Actual result |
|---|---|
| Backend lint, formatting and strict typing | Passed |
| Configuration/API/health tests | 19 passed |
| Frontend lint/format/types/build and readiness tests | Passed; 9 tests |
| Real PostgreSQL/Redis integration | Passed in CI and 4 tests passed against the actual local containers |
| Application image builds | Passed in CI and on local ARM64 Docker Desktop |
| Image/secret scans | Passed in hosted CI; source scan had 0 findings |
| Clean Compose startup and migrations | Passed in CI; local setup verified after repairing interrupted bootstrap |
| Fresh packaged PostgreSQL bootstrap | Passed in a disposable local container with restricted-role/password checks |
| Local API readiness and web HTTP | HTTP 200; API reports status ok |
| Local browser hydration | Real Platform is ready state confirmed against the running API |
| Loopback developer data ports | PostgreSQL 55432 and Redis 56379 reachable |
| Full-stack restart persistence | Passed locally and in CI; PostgreSQL data retained |
| Native Git push guard | 7 real-Git tests passed, including main updates/force/deletion, feature push and installer safety |
| Workflow/protection JSON/documentation checks | Validated |
| Private GitHub workflow | PRs + all four CI checks + manual review; no paid plan required |

[Main CI run 44059038400](https://github.com/lavkeshraj03/Busiimu/actions/runs/44059038400) passed all four jobs after [PR #1](https://github.com/lavkeshraj03/Busiimu/pull/1). The current local/free-workflow follow-up is verified through its own PR and [CI history](https://github.com/lavkeshraj03/Busiimu/actions).

## Local recovery and portability fixes

Regenerable Chrome HTTP/code caches, downloaded test-browser binaries and generated frontend node_modules were cleared. Browser profile storage, source and lockfiles were preserved. Docker unused build-cache cleanup reclaimed 4.18 GB, followed by 1.004 GB of intermediate build cache after image creation. Images/containers/database volumes were not pruned. Downloaded test browsers and node_modules can be reinstalled when needed.

Offloaded Git metadata required explicit per-file restoration; the local checkout was fast-forwarded without resets or discarded work. Docker's stale host backend was stopped only after confirming its VM was absent, then Desktop started normally. No Docker settings/disk-image reset was performed.

The first local PostgreSQL initialization failed when the standard entrypoint tried to execute a host bind-mounted script. The database image now COPYs the script with mode 0644 for the entrypoint to source. The partially initialized local database was preserved: only the missing runtime role was created before applying migrations. A separate fresh container verified clean initialization.

Docker Desktop did not publish host ports on the internal-only data network. A separate host-access bridge now enables the documented loopback ports; the frontend remains on its own edge network. Both ports and integration tests against the real containers passed.

## Free GitHub workflow and limits

GitHub returned HTTP 403 for both native private-branch protection and rulesets on this plan. The repository remains private and billing is unchanged. Pro is not required for current development: work on feature branches, open a PR, review the diff and require backend/frontend/integration/containers to pass on the current head before merging. Verify main afterward.

The installed local pre-push hook blocks main updates/deletion from this checkout. It cannot enforce GitHub web/API merges or other checkouts, and hooks can be bypassed. This limitation is explicit; no equivalent server-side protection is claimed. BRANCH_PROTECTION.json is optional future configuration, not a purchase prerequisite.

Keep sufficient free disk space for builds and keep the checkout downloaded to avoid cloud eviction. Local environment credentials live only in ignored .env. Staging/production, authentication, tenancy, module installation and business/AI capabilities remain later milestones. Phase 1 is not Core Platform v0.1 completion.
