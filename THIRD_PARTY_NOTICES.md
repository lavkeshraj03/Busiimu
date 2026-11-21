# Third-party software notices

## ERP runtime

Busiimu builds its runtime image on the official Odoo Community 19 image
pinned in [the runtime Dockerfile](deployment/erp/Dockerfile). Odoo
Community is developed by Odoo S.A. and contributors. The upstream runtime
retains its copyright notices and license files.

- [Upstream source](https://github.com/odoo/odoo/tree/19.0)
- [Upstream license](https://github.com/odoo/odoo/blob/19.0/LICENSE)
- [Official container image](https://hub.docker.com/_/odoo)

Busiimu uses the upstream package names, module identifiers, and technical
routes for compatibility. The legacy connector references the same vendor
as an external system.
