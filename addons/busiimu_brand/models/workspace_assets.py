"""Apply the palette to built-in components with literal theme colors."""

import re
from functools import lru_cache
from hashlib import sha256

from lxml import etree

from odoo import models
from odoo.tools import file_open


# These shipped assets use literals outside the theme's Sass variables.
_THEME_ASSETS = frozenset({
    "/html_editor/static/src/main/link/link_popover.js",
    "/html_editor/static/src/main/table/table_picker.scss",
    "/mail/static/src/core/common/out_of_focus_service.js",
    "/point_of_sale/static/src/app/components/odoo_logo/odoo_logo.xml",
    "/pos_self_order/static/src/app/kiosk_style.js",
    "/pos_self_order/static/src/app/pages/landing_page/landing_page.xml",
    "/pos_self_order/static/src/app/primary_variables.scss",
    "/spreadsheet/static/src/o_spreadsheet/o_spreadsheet.js",
    "/spreadsheet/static/src/o_spreadsheet/o_spreadsheet_variables.scss",
    "/web_tour/static/src/js/tour_pointer/tour_pointer.xml",
})

_LEGACY_THEME_COLOR = re.compile(
    r"\#(?:704b66|714b67|71629e|71639e)\b"
    r"|rgb\(\s*(?:112\s*,\s*75\s*,\s*102|113\s*,\s*75\s*,\s*103"
    r"|113\s*,\s*98\s*,\s*158|113\s*,\s*99\s*,\s*158)\s*\)",
    re.IGNORECASE,
)


@lru_cache(maxsize=len(_THEME_ASSETS) * 2)
def _workspace_asset(filename, last_modified):
    with file_open(filename, "r") as source:
        original = source.read()
    content = _LEGACY_THEME_COLOR.sub("#08745a", original)
    if filename.endswith("/out_of_focus_service.js"):
        content = content.replace(
            "/mail/static/src/img/odoobot_transparent.png",
            "/busiimu_brand/static/img/app-192.png",
        )
    if content == original:
        return None
    if filename.endswith(".xml"):
        # Inline XML assets must contain their parsed template children.
        parser = etree.XMLParser(ns_clean=True, remove_comments=True, resolve_entities=False)
        root = etree.fromstring(content.encode(), parser)
        children = root if root.tag in ("templates", "template") else [root]
        content = "".join(etree.tostring(child, encoding="unicode") for child in children)
    return content, sha256(content.encode()).hexdigest()


class QWeb(models.AbstractModel):
    _inherit = "ir.qweb"

    def _get_asset_content(self, bundle, assets_params=None):
        files, external = super()._get_asset_content(bundle, assets_params)
        for asset in files:
            if asset["url"] not in _THEME_ASSETS:
                continue
            revised = _workspace_asset(asset["filename"], asset["last_modified"])
            if revised:
                content, fingerprint = revised
                asset.update(content=content, last_modified=fingerprint)
        return files, external
