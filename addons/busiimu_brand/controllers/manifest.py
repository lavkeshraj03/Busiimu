from odoo.addons.web.controllers.webmanifest import WebManifest
from odoo.http import request


class BusiimuManifest(WebManifest):
    def _get_webmanifest(self):
        manifest = super()._get_webmanifest()
        name = request.env["ir.config_parameter"].sudo().get_param("web.web_app_name")
        manifest.update(
            name=name if name and name != "Odoo" else "Busiimu",
            background_color="#081e3a",
            theme_color="#081e3a",
            icons=[
                {
                    "src": f"/busiimu_brand/static/img/app-{size}.png",
                    "sizes": f"{size}x{size}",
                    "type": "image/png",
                }
                for size in (192, 512)
            ],
        )
        return manifest
