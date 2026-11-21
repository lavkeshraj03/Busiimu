# Busiimu system architecture

The default deployment is the Busiimu ERP workspace. It runs a Python
application server with PostgreSQL-backed business modules. Contacts, CRM,
Sales, Purchase, Inventory, Invoicing, and the workspace extension are
installed during setup. Additional applications use the same module runtime.

## Runtime boundaries

```mermaid
flowchart LR
    Browser --> ERP[Busiimu ERP]
    Setup[Busiimu setup job] --> DB[(PostgreSQL)]
    ERP --> DB
    Setup --> Files[(Private filestore)]
    ERP --> Files
```

| Component | Responsibility |
|---|---|
| `busiimu-erp:local` | Application server, backend models, browser sessions, authorization, and business actions. |
| `setup` | Installs or upgrades the workspace and initializes the first administrator before the server accepts requests. |
| `database` | Persists the module registry, users, permissions, and business records. |
| `erp_filestore` | Persists attachments and generated assets alongside the database. |
| `addons/busiimu_brand/` | Contains Busiimu-owned controllers, model extensions, templates, and workspace assets. |

Compose uses a dedicated PostgreSQL role for the application and publishes
only the ERP HTTP port on loopback. Module permissions and record rules
control access inside the application. Preserve those rules and the owning
module's transaction boundaries when extending business workflows.

## Workspace URLs

The authenticated home is `/busiimu`. It lists the apps available to the signed-in
user. Application and record links stay under the same prefix. Existing
bookmarks redirect to their corresponding workspace paths.

## Develop and operate

Start the project with `sh scripts/start-busiimu-erp.sh`. The launcher uses
`.env.erp`, builds `busiimu-erp:local`, and waits for the setup job and
application health checks. The runtime entry point is `busiimu-erp`. Runtime
configuration and initialization code live in `deployment/erp/`.

The image uses a pinned [upstream runtime](../development/BUSIIMU_ERP_CUTOVER.md#upstream-runtime).
Keep extension compatibility, module identifiers, and upgrade paths when
changing the runtime. Use the official interfaces for cross-module operations.

Back up the database and its matching filestore together. The default Compose
project and named volumes retain their identities across deployment changes.

## Previous platform

The [legacy platform blueprint](LEGACY_PLATFORM_BLUEPRINT.md) records the
previous Platform API, workspace, and roadmap. Its services and storage use
[the separate rollback deployment](../development/LOCAL_SETUP.md).
See the [ERP cutover runbook](../development/BUSIIMU_ERP_CUTOVER.md) for recovery
and deployment commands.
