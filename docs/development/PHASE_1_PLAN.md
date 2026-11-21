# Phase 1 implementation plan

Status: approved for implementation by the user on 17 November 2026. Actual verification is recorded in PHASE_1_STATUS.md.

## Scope and topology

Build one Next.js/React/TypeScript web app, one FastAPI/Pydantic Platform API, PostgreSQL with SQLAlchemy/Alembic, Redis and Docker Compose. The API groups future platform domains internally. Do not implement authentication, organization CRUD, module installation, business workflows, AI, broker, worker, storage service or cloud infrastructure in this phase.

Phase 1 homepage is a truthful foundation/status screen, not a simulated login or business dashboard. This plan is not a request to publish a website.

## Planned files

| Path | Purpose |
|---|---|
| apps/web/ | Next.js app, TypeScript configuration, basic tests, Dockerfile, lockfile |
| services/platform-api/ | FastAPI package, configuration, health endpoints, logging, dependency setup, Dockerfile and dependency lock |
| services/platform-api/alembic/ | Controlled migration environment and documented baseline |
| services/platform-api/tests/ | Configuration/API/health and dependency-failure checks |
| compose.legacy.yaml | web, platform-api, postgres and redis; health checks, private networking and named volumes |
| .env.example | Documented local configuration with placeholders and no real secrets |
| .github/workflows/ci.yml | Lint, type, test, migration, build and scanning jobs |
| docs/development/LOCAL_SETUP.md | Verified prerequisites, startup, migration, tests, shutdown and troubleshooting commands |
| README.md | Actual setup instructions and verified implementation status |

Create only the directories needed by implemented code. Git initialization/remote creation and GitHub protections are separate operational setup steps; do not claim they exist before checking them.

## Environment inventory to implement

| Variable | Meaning |
|---|---|
| APP_ENV | local/test/staging/production; reject unsupported values |
| LOG_LEVEL | Structured log verbosity |
| API_PORT, WEB_PORT | Local exposed ports |
| POSTGRES_DB, POSTGRES_USER, POSTGRES_PASSWORD | Local database bootstrap configuration |
| DATABASE_URL | Runtime PostgreSQL connection; secret; never expose to frontend |
| MIGRATION_DATABASE_URL | Elevated migration connection; supplied to release jobs only |
| REDIS_URL | Internal Redis endpoint; credentials where configured |
| CORS_ORIGINS | Explicit permitted browser origins |
| NEXT_PUBLIC_API_BASE_URL | Public browser-reachable API URL; no secrets |

The actual example must distinguish host addresses from Compose DNS names. Provision a restricted runtime database role separately from the bootstrap/migration owner. Do not add auth, AI, storage or billing keys before their features exist. Keep secrets out of Docker build arguments and public Next.js variables. Validate required values at startup and document any development-only defaults.

## Implementation sequence

1. Review Phase 0 proposals and confirm scope. Verify supported toolchain versions against official documentation; select compatible versions and lock them.
2. Initialize application packages and verified developer tooling. Keep global deployment decisions out of app code.
3. Add database connections, migration environment, restricted runtime credentials and Redis connection checks.
4. Implement liveness/readiness with dependency timeouts; structured logs and request IDs without secret leakage.
5. Add Compose and environment documentation; test reproducibility from clean local state with disposable data.
6. Add meaningful backend/frontend/migration tests and CI jobs; run the same checks locally.
7. Update README and report what passes locally versus what still needs external GitHub/hosting setup.

## Acceptance evidence

- A clean checkout can start all four services using documented commands and a configured local environment.
- Web loads; API liveness is healthy; readiness checks actual dependencies and returns 503 when unavailable.
- Alembic upgrade succeeds on a fresh database; no speculative business tables or authentication claims.
- Configuration rejects invalid/missing required settings; API errors/logs do not reveal credentials.
- Backend lint/type/tests, frontend lint/type/tests/build, migration and image checks pass.
- Compose configuration validates; restart preserves intended database data; destructive cleanup is clearly documented.
- CI workflow is committed; distinguish local checks from a real passing GitHub run. Branch protection requires external repository setup.

Remaining decisions: authentication strategy before Phase 2; hosting/registry and deployment secrets before remote releases; supported production recovery objectives before production. No staging or production claim is part of Phase 1 acceptance.
