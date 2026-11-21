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
docker compose --env-file .env.odoo -f compose.odoo.yaml down
```

This retains the PostgreSQL and Odoo filestore volumes. A backup must include
both PostgreSQL and the filestore. To install a newer version of the branding
add-on after editing its views, plan an Odoo module upgrade with `-u
busiimu_brand` and restart the ERP service. Keep upstream upgrade tests tied
to the pinned image version.

## Existing Busiimu data

The replacement starts in a separate database and filestore. Existing Busiimu
users, tenants, contacts, orders, invoices, documents, and audit rows still
belong to the previous application. PostgreSQL table layouts and permissions
differ between the two applications. Any existing records that need to carry
over require a separate mapping, import, and reconciliation. Review which
organizations and records need to carry over and validate the imported data
before retiring the old services and their storage.

The existing Compose deployment remains a rollback path during evaluation.
There is no dependency on the old Platform API, Next.js web app, Redis,
RabbitMQ, or Gemini when running the ERP profile.

## Upstream

The runtime is [Odoo Community 19](https://github.com/odoo/odoo/tree/19.0)
from its [official image](https://hub.docker.com/_/odoo). Upstream code,
copyright notices, and [license terms](https://github.com/odoo/odoo/blob/19.0/LICENSE)
remain with the runtime. The Busiimu add-on extends upstream interfaces.
