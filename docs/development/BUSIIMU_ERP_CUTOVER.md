# Busiimu ERP on Odoo Community

The ERP profile runs the official Odoo Community 19 image with an add-on that
owns the Busiimu sign-in page, branding, workspace navigation, and theme.
Odoo supplies authentication, PostgreSQL models, permissions, application
installation, and business operations. The profile starts with Contacts, CRM,
Sales, Purchase, Inventory, and Accounting. Other Community applications are
available through Apps and use their upstream dependency graph. Enterprise
add-ons require their own distribution and licensing.

## Local setup

Install Docker with Compose and run from the repository root:

```sh
sh scripts/start-busiimu-erp.sh
```

The script creates an ignored, local `.env.odoo` on the first run. Open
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
docker compose --env-file .env.odoo -f compose.yaml down
```

This retains the PostgreSQL and Odoo filestore volumes. A backup must include
both PostgreSQL and the filestore. To install a newer version of the branding
add-on after editing its views, plan an Odoo module upgrade with `-u
busiimu_brand` and restart the ERP service. Keep upstream upgrade tests tied
to the pinned image version.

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

The Odoo profile uses only its own database and filestore. Legacy users,
tenant IDs, orders, invoices, documents, and audit history stay with the old
database. The old service definitions serve as the rollback path during the
transition.

## Upstream

The runtime is [Odoo Community 19](https://github.com/odoo/odoo/tree/19.0)
from its [official image](https://hub.docker.com/_/odoo). Upstream code,
copyright notices, and [license terms](https://github.com/odoo/odoo/blob/19.0/LICENSE)
remain with the runtime. The Busiimu add-on extends upstream interfaces.
