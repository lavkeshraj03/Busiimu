"""Authenticated private entry points for Nila."""

from odoo import _, http
from odoo.exceptions import AccessError, UserError
from odoo.http import request

from .analyst import _reply


def _company_env():
    env = request.env
    if not env.user.active or not env.user.has_group("base.group_user"):
        raise AccessError(_("Nila requires an internal workspace account."))
    value = request.httprequest.cookies.get("cids", "").partition("-")[0]
    company_id = env.company.id
    if value:
        if not value.isascii() or not value.isdecimal() or len(value) > 10:
            raise AccessError(_("Select an authorized company."))
        company_id = int(value)
    if company_id not in env.user.company_ids.ids:
        raise AccessError(_("Select an authorized company."))
    return env(context={**env.context, "allowed_company_ids": [company_id], "tz": env.user.tz})


class NilaController(http.Controller):
    @http.route("/busiimu/nila/command", type="http", auth="user", methods=["POST"], csrf=True)
    def command(self, command=None):
        try:
            result = _company_env()["busiimu.copilot.approval"]._command(command, request.session.sid)
        except AccessError:
            return _reply({"error": _("You do not have access to this operation.")}, 403)
        except UserError as error:
            return _reply({"error": error.args[0]}, 400)
        return _reply(result)

    @http.route("/busiimu/nila/confirm", type="http", auth="user", methods=["POST"], csrf=True)
    def confirm(self, token=None):
        try:
            env = _company_env()
            with env.cr.savepoint():
                result = env["busiimu.copilot.approval"]._confirm(token, request.session.sid)
        except AccessError:
            return _reply({"error": _("You do not have access to this approval or record.")}, 403)
        except UserError as error:
            return _reply({"error": error.args[0]}, 400)
        return _reply(result)
