# Busiimu

Busiimu is a business workspace for Contacts, CRM, Sales, Purchase,
Inventory, and Invoicing. Install additional applications from the Apps menu.

## Start the ERP

Requires Docker with Compose and OpenSSL.

```sh
sh scripts/start-busiimu-erp.sh
```

Open [Busiimu ERP](http://127.0.0.1:8069/web/login). Sign in as `admin` using
`BUSIIMU_ERP_INITIAL_PASSWORD` from the ignored `.env.erp` file created by
the startup script. [Setup and cutover runbook](docs/development/BUSIIMU_ERP_CUTOVER.md)

## Project layout

[System architecture](docs/architecture/BUSIIMU_SYSTEM_ARCHITECTURE.md)

- `compose.yaml` starts the Busiimu backend, its setup job, and PostgreSQL.
- `addons/busiimu_brand/` contains the Busiimu frontend add-on.
- `deployment/erp/` builds the Busiimu runtime image and contains first-run configuration.
- `compose.legacy.yaml` retains the previous Busiimu deployment for backup and rollback.
  [Legacy local setup](docs/development/LOCAL_SETUP.md)

The two deployments use separate databases and storage. The ERP starts
fresh. Back up the old PostgreSQL database with
`sh scripts/backup-legacy-busiimu.sh` while the legacy database is available.

Development uses feature branches and reviewed PRs. Run
`sh scripts/install-git-hooks.sh` after cloning.
[Repository workflow](docs/development/WORKFLOW.md)
