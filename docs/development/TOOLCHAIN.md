# Phase 1 toolchain

Selected on 17 November 2026. Exact application dependencies and hashes are recorded in services/platform-api/uv.lock and apps/web/package-lock.json. Install through uv sync --frozen and npm ci; do not hand-edit locks.

- Backend: Python 3.12, FastAPI, Pydantic Settings, SQLAlchemy asyncio, psycopg, Alembic and Redis asyncio. uv 0.13.4 manages reproducible Python dependencies; Ruff, mypy and Pytest supply checks.
- Frontend: Node 24 LTS, Next.js 16.4.6 App Router, React 19.3.1 and TypeScript. ESLint, Prettier and Vitest supply checks. CSS uses local system fonts; no runtime CDN/font dependency.
- Compose: PostgreSQL 18.7-bookworm and Redis 8.2-bookworm, with Python 3.12-slim and Node 24-trixie-slim application bases. Base tags are explicit but mutable patch tags; production release work must record immutable image digests and apply scanned base updates.
- CI actions are pinned to verified official v6 commit revisions. Trivy 0.76.2 supplies source secret/image scans. No publishing/deployment credentials are required for PR checks.

Framework compatibility and lock practices were checked against [Next.js installation](https://nextjs.org/docs/app/getting-started/installation), [FastAPI version guidance](https://fastapi.tiangolo.com/deployment/versions/) and [uv project documentation](https://docs.astral.sh/uv/guides/projects/). PostgreSQL support policy is documented by [PostgreSQL](https://www.postgresql.org/support/versioning/). Verify updates against official sources and run the existing compatibility/security checks before changing pins.

Tailwind/shadcn, Celery, RabbitMQ, pgvector, object storage and telemetry backends remain deferred until they have an implemented use. Their presence in the long-term stack does not require installing them in Phase 1.

The first hosted image scan caught CVE-2026-85091 in zlib and GHSA-hq85-5cpj-mr62 in uv 0.9.30. Both application images now apply available OS security upgrades, the web base uses Debian trixie with a published zlib fix, and uv is pinned to patched 0.13.4 in CI/build tooling. The API runtime copies only its virtual environment, source and migrations from a build stage; uv is absent from the final runtime. See the [uv advisory](https://github.com/advisories/GHSA-hq85-5cpj-mr62) and [Debian tracker](https://security-tracker.debian.org/tracker/CVE-2026-85091).

A follow-up scan found vulnerable brace-expansion/undici dependencies in the Node image's global npm installation. The standalone web runtime removes npm and Yarn, while build stages retain the package tools needed for npm ci/build. Runtime startup and health checks use node directly.

Local PostgreSQL is packaged as busiimu-postgres:local on the same PostgreSQL 18.7-bookworm base. Its bootstrap script is copied with mode 0644 so initialization does not execute a Mac host bind mount. Compose retains the internal data network and uses a separate bridge for loopback-only host developer ports.
