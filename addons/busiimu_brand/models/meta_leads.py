import base64
import hashlib
import hmac
import json
import os
import re
from datetime import datetime, timedelta, timezone

from cryptography.fernet import Fernet, InvalidToken
from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from ..meta_graph import MetaError, MetaGraph


def _cipher():
    key = os.environ.get("BUSIIMU_META_KEY", "")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", key):
        raise UserError(_("The workspace administrator must configure the Meta credential encryption key."))
    return Fernet(base64.urlsafe_b64encode(bytes.fromhex(key)))


def _number(value):
    if isinstance(value, (str, int)) and re.fullmatch(r"[0-9]{1,32}", str(value)):
        return str(value)
    raise MetaError("invalid_response")


def _safe_text(value, limit):
    return value.strip()[:limit] if isinstance(value, str) else ""


def _contact_values(data):
    answers = {}
    for entry in data if isinstance(data, list) else []:
        if not isinstance(entry, dict):
            continue
        key = _safe_text(entry.get("name"), 120)
        values = entry.get("values")
        if key and isinstance(values, list):
            values = [value for item in values[:10] if (value := _safe_text(item, 500))]
            if values:
                answers[key] = ", ".join(values)
    name = answers.pop("full_name", "") or " ".join(
        part for key in ("first_name", "last_name") if (part := answers.get(key))
    )
    for key in ("first_name", "last_name"):
        answers.pop(key, None)
    values = {
        "contact_name": name[:200],
        "email_from": (answers.pop("email", "") or answers.pop("work_email", ""))[:250],
        "phone": (answers.pop("phone_number", "") or answers.pop("work_phone_number", ""))[:80],
        "partner_name": answers.pop("company_name", "")[:200],
    }
    values["description"] = Markup("<br/>").join(
        Markup("{}: {}").format(escape(key), escape(value))
        for key, value in list(answers.items())[:30]
    )
    return values


class CrmLead(models.Model):
    _inherit = "crm.lead"

    meta_lead_id = fields.Char(copy=False, readonly=True, index=True)

    _meta_lead_company_unique = models.Constraint(
        "UNIQUE(company_id, meta_lead_id)", "This Meta lead was already imported into the company."
    )


class MetaLeadConnection(models.Model):
    _name = "busiimu.meta.lead.connection"
    _description = "Meta Lead Ads connection"
    _log_access = True

    company_id = fields.Many2one("res.company", required=True, ondelete="cascade")
    connected_by = fields.Many2one("res.users", ondelete="set null")
    app_id = fields.Char(required=True)
    page_id = fields.Char(required=True)
    page_name = fields.Char(required=True)
    credentials = fields.Text(required=True, copy=False)
    cursor_at = fields.Datetime(required=True)
    next_sync = fields.Datetime(required=True, index=True)
    last_sync = fields.Datetime()
    last_count = fields.Integer()
    status = fields.Selection(
        [("ready", "Connected"), ("permission", "Check Meta permissions"), ("retry", "Sync delayed")],
        required=True, default="ready",
    )

    _one_company = models.Constraint("UNIQUE(company_id)", "There is already a Meta connection for this company.")
    _one_page = models.Constraint("UNIQUE(page_id)", "This Meta Page is already connected in the workspace.")

    @api.model
    def _connect_page(self, company, actor, app_id, secret, token):
        if not (
            re.fullmatch(r"[0-9]{1,32}", app_id or "")
            and re.fullmatch(r"[0-9a-fA-F]{32}", secret or "")
            and re.fullmatch(r"[-A-Za-z0-9_.|]{16,4096}", token or "")
        ):
            raise UserError(_("Enter a Meta App ID, App Secret, and Page access token."))
        encrypt = _cipher()
        current = self.search([("company_id", "=", company.id)], limit=1)
        if current and not current.try_lock_for_update():
            raise UserError(_("A sync is running. Try again in a moment."))

        metadata = MetaGraph(f"{app_id}|{secret}").get("debug_token", input_token=token).get("data")
        if not isinstance(metadata, dict) or not metadata.get("is_valid") or str(metadata.get("app_id")) != app_id:
            raise MetaError("permission")
        scopes = metadata.get("scopes", [])
        if metadata.get("type") != "PAGE" or not isinstance(scopes, list) or "leads_retrieval" not in scopes:
            raise MetaError("permission")
        proof = hmac.new(secret.encode(), token.encode(), hashlib.sha256).hexdigest()
        graph = MetaGraph(token, proof)
        page = graph.get("me", fields="id,name")
        page_id = _number(page.get("id"))
        if metadata.get("profile_id") and str(metadata["profile_id"]) != page_id:
            raise MetaError("permission")
        if self.search_count([("page_id", "=", page_id), ("company_id", "!=", company.id)]):
            raise UserError(_("This Page is already connected in the workspace."))
        forms = graph.get(f"{page_id}/leadgen_forms", fields="id", limit=1).get("data")
        if not isinstance(forms, list) or any(not isinstance(form, dict) for form in forms):
            raise MetaError("invalid_response")
        if forms:
            graph.get(f"{_number(forms[0].get('id'))}/leads", fields="id", limit=1)

        now = fields.Datetime.now()
        new_values = {
            "company_id": company.id, "connected_by": actor.id, "app_id": app_id,
            "page_id": page_id, "page_name": _safe_text(page.get("name"), 250) or page_id,
            "credentials": encrypt.encrypt(json.dumps({"token": token, "proof": proof}).encode()).decode(),
            "next_sync": now, "status": "ready",
        }
        if not current or current.page_id != page_id:
            new_values.update(cursor_at=now - timedelta(days=1), last_sync=False, last_count=0)
        if current:
            current.write(new_values)
            return current
        return self.create(new_values)

    def _sync(self):
        self.ensure_one()
        company, owner = self.company_id, self.connected_by
        if not owner.active or company not in owner.company_ids or not owner.has_group("sales_team.group_sale_manager"):
            raise AccessError(_("The CRM manager who connected this Page no longer has access."))
        Lead = self.env["crm.lead"].with_user(owner).with_context(allowed_company_ids=[company.id])
        Lead.check_access("create")
        try:
            auth = json.loads(_cipher().decrypt(self.credentials.encode()))
        except InvalidToken:
            raise UserError(_("The Meta credentials could not be decrypted. Reconnect the Page.")) from None

        now = fields.Datetime.now()
        start = self.cursor_at - timedelta(minutes=10)
        timestamp = int(start.replace(tzinfo=timezone.utc).timestamp())
        filters = json.dumps([{"field": "time_created", "operator": "GREATER_THAN", "value": timestamp}])
        graph = MetaGraph(auth["token"], auth["proof"])
        imported = 0
        kind = "lead" if owner.has_group("crm.group_use_lead") else "opportunity"
        for form in graph.records(f"{self.page_id}/leadgen_forms", fields="id,name"):
            form_id = _number(form.get("id"))
            for item in graph.records(f"{form_id}/leads", fields="id,created_time,field_data", filtering=filters):
                lead_id = _number(item.get("id"))
                try:
                    parsed = datetime.fromisoformat(item["created_time"])
                    if parsed.tzinfo is None:
                        raise ValueError("Missing timezone")
                    created_at = parsed.astimezone(timezone.utc).replace(tzinfo=None)
                except (KeyError, ValueError, TypeError):
                    raise MetaError("invalid_response") from None
                if not start <= created_at <= now or Lead.with_context(active_test=False).search_count([
                    ("company_id", "=", company.id), ("meta_lead_id", "=", lead_id),
                ], limit=1):
                    continue
                contact = _contact_values(item.get("field_data"))
                Lead.create({
                    **contact,
                    "name": contact["contact_name"] or _safe_text(form.get("name"), 180) or _("Meta Lead Ads"),
                    "meta_lead_id": lead_id, "company_id": company.id, "type": kind, "user_id": False,
                })
                imported += 1
        self.write({
            "cursor_at": now, "last_sync": now, "last_count": imported,
            "next_sync": now + timedelta(minutes=5), "status": "ready",
        })

    @api.model
    def _cron_sync(self):
        self = self.sudo()
        domain = [("next_sync", "<=", fields.Datetime.now())]
        cron = self.env["ir.cron"]
        pending = self.search(domain, order="next_sync, id", limit=5)
        cron._commit_progress(remaining=len(pending))
        for connection in pending:
            if connection.try_lock_for_update().filtered_domain(domain):
                try:
                    with self.env.cr.savepoint():
                        connection._sync()
                except (MetaError, UserError) as error:
                    permission = isinstance(error, AccessError) or isinstance(error, MetaError) and str(error) == "permission"
                    connection.write({
                        "status": "permission" if permission else "retry",
                        "next_sync": fields.Datetime.now() + timedelta(minutes=15),
                    })
            if not cron._commit_progress(1):
                break
