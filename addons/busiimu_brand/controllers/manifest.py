from odoo.addons.web.controllers.webmanifest import WebManifest
from odoo import http
from odoo.http import request

from .workspace import WORKSPACE, workspace_path


class BusiimuManifest(WebManifest):
    def _get_webmanifest(self):
        manifest = super()._get_webmanifest()
        name = request.env["ir.config_parameter"].sudo().get_param("web.web_app_name")
        manifest.update(
            name=name if name and name != "Odoo" else "Busiimu",
            background_color="#081e3a",
            theme_color="#081e3a",
            scope=WORKSPACE,
            start_url=WORKSPACE,
            icons=[
                {
                    "src": f"/busiimu_brand/static/img/app-{size}.png",
                    "sizes": f"{size}x{size}",
                    "type": "image/png",
                }
                for size in (192, 512)
            ],
        )
        for shortcut in manifest["shortcuts"]:
            shortcut["url"] = workspace_path(shortcut["url"])
        return manifest

    @http.route()
    def service_worker(self):
        response = super().service_worker()
        response.headers["Service-Worker-Allowed"] = WORKSPACE
        return response

    def _get_service_worker_content(self):
        return (
            super()._get_service_worker_content()
            .replace('"/odoo"', f'"{WORKSPACE}"')
            .replace('"/odoo?', f'"{WORKSPACE}?')
            .replace('"odoo-sw-cache"', '"busiimu-sw-cache"')
        )

    @http.route(["/odoo/offline", "/busiimu/offline"])
    def offline(self):
        if request.httprequest.path != f"{WORKSPACE}/offline":
            return request.redirect(f"{WORKSPACE}/offline", code=303)
        return super().offline()
