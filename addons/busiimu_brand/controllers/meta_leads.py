import logging

from psycopg2.errors import UniqueViolation

from odoo import _, fields, http
from odoo.exceptions import AccessError, UserError
from odoo.http import request

from ..meta_graph import MetaError
from .analyst import _reply
from .copilot import _company_env


_logger = logging.getLogger(__name__)


def _scope():
    env = _company_env()
    if not env.user.has_group("sales_team.group_sale_manager"):
        raise AccessError(_("CRM manager access is required."))
    store = env["busiimu.meta.lead.connection"].sudo()
    return env, store


def _find(env, store):
    return store.search([("company_id", "=", env.company.id)], limit=1)


def _checked_company(env):
    if request.httprequest.form.get("company_id") != str(env.company.id):
        raise UserError(_("The active company changed. Reload this page before continuing."))


def _status(env, record):
    return {
        "company_id": env.company.id,
        "company": env.company.name,
        "connected": bool(record),
        "page": record.page_name or "",
        "app_id": record.app_id or "",
        "status": record.status or "",
        "last_sync": record.last_sync.isoformat() + "Z" if record.last_sync else None,
        "last_count": record.last_count or 0,
    }


class MetaLeadAds(http.Controller):
    @http.route("/busiimu/meta-leads/status", type="http", auth="user", methods=["GET"])
    def status(self):
        try:
            env, store = _scope()
            return _reply(_status(env, _find(env, store)))
        except AccessError:
            return _reply({"error": _("CRM manager access is required.")}, 403)

    @http.route("/busiimu/meta-leads/connect", type="http", auth="user", methods=["POST"], csrf=True)
    def connect(self, **params):
        try:
            env, store = _scope()
            _checked_company(env)
            form = request.httprequest.form
            with env.cr.savepoint():
                record = store._connect_page(
                    env.company, env.user,
                    *(form.get(field, "").strip() for field in ("app_id", "app_secret", "page_token")),
                )
                env.ref("busiimu_brand.cron_meta_leads").sudo()._trigger()
            _logger.info("Meta Lead Ads connected for company %s by user %s", env.company.id, env.uid)
            return _reply(_status(env, record))
        except AccessError:
            return _reply({"error": _("CRM manager access is required.")}, 403)
        except UserError as error:
            return _reply({"error": error.args[0]}, 400)
        except UniqueViolation:
            return _reply({"error": _("A connection changed while you were saving. Reload and try again.")}, 409)
        except MetaError as error:
            message = (
                _("Meta rejected access. Check that the Page token belongs to this App and has Lead Ads access.")
                if str(error) == "permission"
                else _("Meta could not verify the Page. Check the credentials and try again.")
            )
            return _reply({"error": message}, 400)

    @http.route("/busiimu/meta-leads/<any(sync,disconnect):operation>", type="http", auth="user", methods=["POST"], csrf=True)
    def manage(self, operation=None, **params):
        try:
            env, store = _scope()
            _checked_company(env)
            record = _find(env, store)
            if not record:
                return _reply({"error": _("Connect a Meta Page first.")}, 400)
            if not record.try_lock_for_update():
                return _reply({"error": _("A sync is running. Try again in a moment.")}, 409)
            if operation == "disconnect":
                record.unlink()
                _logger.info("Meta Lead Ads disconnected for company %s by user %s", env.company.id, env.uid)
                return _reply(_status(env, store))
            record.next_sync = fields.Datetime.now()
            env.ref("busiimu_brand.cron_meta_leads").sudo()._trigger()
            return _reply({**_status(env, record), "queued": True})
        except AccessError:
            return _reply({"error": _("CRM manager access is required.")}, 403)
        except UserError as error:
            return _reply({"error": error.args[0]}, 400)
