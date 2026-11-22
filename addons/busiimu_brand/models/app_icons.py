from pathlib import Path

from odoo import api, fields, models


APP_ICONS = frozenset(path.stem for path in (
    Path(__file__).resolve().parents[1] / "static" / "img" / "apps"
).glob("*.svg"))
ICON_ROOT = "/busiimu_brand/static/img"
MENU_ICONS = {
    "base.menu_administration": "settings",
    "base.menu_management": "apps",
    "busiimu_brand.menu_nila": "nila",
}
MODULE_ICONS = {"hr_timesheet": "timesheet_grid", "sale": "sale_management"}


def _app_icon(module):
    key = MODULE_ICONS.get(module, module)
    return f"{ICON_ROOT}/apps/{key if key in APP_ICONS else 'default'}.svg"


class AppCatalogModule(models.Model):
    _inherit = "ir.module.module"

    busiimu_icon_url = fields.Char(compute="_compute_busiimu_icon_url")

    @api.depends("name")
    def _compute_busiimu_icon_url(self):
        for module in self:
            module.busiimu_icon_url = _app_icon(module.name)


class WorkspaceMenu(models.Model):
    _inherit = "ir.ui.menu"

    @api.model
    def load_web_menus(self, debug):
        menus = super().load_web_menus(debug)
        for menu_id in menus["root"]["children"]:
            menu = menus[menu_id]
            xmlid = menu["xmlid"] or ""
            key = MENU_ICONS.get(xmlid, xmlid.partition(".")[0])
            if key == "nila":
                menu["webIconData"] = f"{ICON_ROOT}/nila-mark.svg"
            else:
                menu["webIconData"] = _app_icon(key)
            menu["webIconDataMimetype"] = "image/svg+xml"
        return menus
