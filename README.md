# Busiimu

AI-native, multi-tenant, modular business operating system.

## Current status

Phase 0 was approved on 17 November 2026. Phase 1 source is implemented, with passing backend/frontend checks and real PostgreSQL/Redis integration tests. The frontend production build and desktop/mobile browser checks now pass after approved cache cleanup. Acceptance is pending: Docker Desktop recovery and container verification remain pending, and hosted CI has not run. See [actual verification and remaining work](docs/development/PHASE_1_STATUS.md).

Authentication, organizations, module installation and business applications are later milestones. This is not Core Platform v0.1 yet.

## Local startup

Requires Docker running, working registry access and several GB of free disk space. These commands remain unverified end to end until the recorded blockers are resolved.

```sh
python3 scripts/configure-local.py
docker compose config --quiet
docker compose build
docker compose up -d --wait postgres redis
docker compose run --rm migrate
docker compose up -d --wait platform-api web
```

Open http://localhost:3000 and http://localhost:8000/api/v1/docs. The web checks actual API/database/cache readiness. The environment generator refuses to overwrite .env and never prints generated passwords. Do not commit .env. `docker compose down` preserves PostgreSQL data.

## Documentation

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

Remote GitHub setup, branch protection, staging and production remain unconfigured.
