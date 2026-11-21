# Busiimu ERP deployment and recovery

The default runtime image is `busiimu-erp:local`. It serves the workspace and
the installed Contacts, CRM, Sales, Purchase, Inventory, and Invoicing
modules. See the [system architecture](../architecture/BUSIIMU_SYSTEM_ARCHITECTURE.md).

## Local setup

Install Docker with Compose and run from the repository root:

```sh
sh scripts/start-busiimu-erp.sh
```

The script creates an ignored, local `.env.erp` on the first run and carries
forward credentials from the previous configuration when present. Open
[http://127.0.0.1:8069/web/login](http://127.0.0.1:8069/web/login), sign in as
`admin`, and use the value of `BUSIIMU_ERP_INITIAL_PASSWORD` from that file.
Set `BUSIIMU_ERP_PORT` in the file if port 8069 is already in use.

The setup container installs the initial modules without demo data and sets the
initial administrator password before the web service starts. A durable
database marker prevents setup from resetting it on subsequent startups.
Database management is disabled through the web UI. The PostgreSQL service
has no host port. Its runtime role owns the ERP database and has no cluster
superuser or role-creation privileges.

Stop the profile with:

```sh
docker compose --env-file .env.erp -f compose.yaml down
```

This retains the PostgreSQL and Busiimu filestore volumes. A backup must include
both PostgreSQL and the filestore. Run the setup job when applying workspace module upgrades. Keep
upgrade tests tied to the pinned runtime version.

## Existing Busiimu data

The selected cutover starts with an empty ERP database. Preserve the old
database as a local backup before retiring its services. With the existing
legacy PostgreSQL container running, use:

```sh
sh scripts/backup-legacy-busiimu.sh
```

This exports a PostgreSQL custom-format archive to the ignored
`.busiimu-backups/` directory and verifies that PostgreSQL can read its table
of contents. Archive the legacy configuration and any separately configured
document object storage through their existing backup procedures. The
PostgreSQL dump may contain customer data and must remain private. Preserve
the original volumes until the backup is available and recoverable.

The Busiimu ERP deployment uses only its own database and filestore. Legacy users,
tenant IDs, orders, invoices, documents, and audit history stay with the old
database. The old service definitions serve as the rollback path during the
transition.

## Upstream runtime

The runtime image pins a specific Community release. Upgrade it with the
standard ERP checks and preserve the existing module identifiers and storage
paths. See [third-party software notices](../../THIRD_PARTY_NOTICES.md) for
the upstream source and license.
