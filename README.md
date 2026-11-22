# Busiimu

Busiimu is a business workspace for Contacts, CRM, Sales, Purchase,
Inventory, and Accounting. The Apps catalog shows what is installed, what
can be activated, and which entries require a separate license.

## Start the ERP

Requires Docker with Compose and OpenSSL.

```sh
sh scripts/start-busiimu-erp.sh
```

Open [Busiimu ERP](http://127.0.0.1:8069/busiimu). Sign in as `admin` using
`BUSIIMU_ERP_INITIAL_PASSWORD` from the ignored `.env.erp` file created by
the startup script. [Setup and cutover runbook](docs/development/BUSIIMU_ERP_CUTOVER.md)

## Accounting

Open **Accounting** for the journal overview, customer invoices, vendor
bills, payments, and journal entries. The initial administrator can use the
Community accounting features through the existing accounting roles.
The **Advanced Accounting** catalog entry requires a separate licensed package.

## Point of Sale

Activate **Point of Sale** from Apps to use the Busiimu register, including
checkout, receipts, and the customer display. The design add-on activates
automatically alongside Point of Sale.

## Nila AI

Open **Nila AI** from the app launcher to type or dictate commands for live
ERP reports and preview CRM leads and draft quotations. Reporting and record
creation follow the signed-in user's ERP permissions and active company.
[Commands, permissions and API contract](docs/development/ASK_BUSIIMU.md)

## Meta Lead Ads

Open **CRM → Configuration → Meta Lead Ads**, paste the Meta App ID, App Secret,
and Page access token, then select **Connect Page**. Busiimu detects the Page
and syncs submissions into CRM every five minutes. [Meta Lead Ads setup](docs/development/META_LEAD_ADS.md)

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
