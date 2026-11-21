from odoo import http
from odoo.addons.portal.controllers.web import Home
from odoo.http import request

WORKSPACE = "/busiimu"
LEGACY = "/odoo"


def workspace_path(path):
    pathname = path.partition("?")[0]
    if pathname == LEGACY or pathname.startswith(f"{LEGACY}/"):
        return WORKSPACE + path[len(LEGACY):]
    return path


class BusiimuWorkspace(Home):
    @http.route()
    def index(self, *args, **kw):
        response = super().index(*args, **kw)
        if response.location:
            response.location = workspace_path(response.location)
        return response

    @http.route([
        "/web", "/odoo", "/odoo/<path:subpath>",
        "/busiimu", "/busiimu/<path:subpath>", "/scoped_app/<path:subpath>",
    ])
    def web_client(self, s_action=None, **kw):
        req = request.httprequest
        path = req.full_path if req.query_string else req.path
        canonical = workspace_path(path)
        if canonical != path:
            return request.redirect(canonical, code=303)
        return super().web_client(s_action, **kw)
