"""Permission-checked reports and approved draft operations for Nila."""

import hashlib
import re
from datetime import datetime, time, timedelta
from uuid import uuid4

import pytz

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import SQL
from odoo.tools.misc import format_amount


# Model names, sort keys, and domains come from code, never from a command.
REPORTS = {
    "sales": ("sale.order", "date_order", [("state", "=", "sale")], "Confirmed sales orders"),
    "quotations": ("sale.order", "date_order", [("state", "in", ["draft", "sent"])], "Quotations"),
    "crm": ("crm.lead", "create_date", [], "CRM leads and opportunities"),
    "invoices": ("account.move", "invoice_date", [("move_type", "=", "out_invoice"), ("state", "=", "posted")], "Posted customer invoices"),
    "bills": ("account.move", "invoice_date", [("move_type", "=", "in_invoice"), ("state", "=", "posted")], "Posted vendor bills"),
    "shipments": ("stock.picking", "date_done", [("picking_type_code", "=", "outgoing"), ("state", "=", "done")], "Completed shipments"),
    "purchases": ("purchase.order", "date_order", [("state", "in", ["purchase", "done"])], "Confirmed purchase orders"),
}
DRAFTS = {"crm": ("crm.lead", "CRM lead"), "quotation": ("sale.order", "Draft quotation")}
MONETARY_REPORTS = {"sales", "quotations", "invoices", "bills", "purchases"}

_REPORT_ALIASES = {
    "sales": r"\bsales?\b|\borders?\s+sold\b",
    "quotations": r"\bquot(?:e|es|ations?)\b",
    "crm": r"\b(?:crm|leads?|opportunit(?:y|ies)|pipeline)\b",
    "invoices": r"\b(?:invoices?|invoicing|receivables)\b",
    "bills": r"\b(?:bills?|payables)\b",
    "shipments": r"\b(?:shipments?|deliveries|inventory|stock)\b",
    "purchases": r"\b(?:purchases?|procurement)\b",
}
_LEAD = re.compile(r"(?:create|add|draft)\s+(?:a\s+)?(?:crm\s+)?lead\s+(?:named|called|for)\s+(.+)", re.I)
_QUOTE = re.compile(r"(?:create|add|draft)\s+(?:a\s+)?(?:sales?\s+)?(?:quotation|quote)\s+for\s+(.+)", re.I)
_WRITE = re.compile(r"\b(?:create|add|draft|delete|remove|send|post|confirm|cancel|update|change|approve|pay)\b", re.I)


def _period(command, today):
    if re.search(r"\btoday\b", command):
        return today, today
    if re.search(r"\blast week\b", command):
        previous_sunday = today - timedelta(days=today.weekday() + 1)
        return previous_sunday - timedelta(days=6), previous_sunday
    if re.search(r"\bthis month\b", command):
        return today.replace(day=1), today
    if re.search(r"\blast month\b", command):
        last_day = today.replace(day=1) - timedelta(days=1)
        return last_day.replace(day=1), last_day
    days = re.search(r"\blast (\d+) days?\b", command)
    if days and not 1 <= int(days[1]) <= 90:
        raise UserError(_("Choose a date range between 1 and 90 days."))
    return today - timedelta(days=int(days[1]) - 1 if days else 29), today


def _public_record(record):
    return {"id": record.id, "name": record.display_name, "model": record._name}


class CopilotApproval(models.Model):
    _name = "busiimu.copilot.approval"
    _description = "Nila Draft Approval"

    token = fields.Char(required=True, index=True)
    actor_id = fields.Many2one("res.users", ondelete="set null", index=True)
    session_digest = fields.Char(required=True)
    company_id = fields.Many2one("res.company", required=True)
    expires_at = fields.Datetime(required=True)
    kind = fields.Selection([("crm", "CRM lead"), ("quotation", "Draft quotation")], required=True)
    name = fields.Char(required=True)
    partner_id = fields.Many2one("res.partner", ondelete="set null")
    result_id = fields.Integer()

    _unique_token = models.Constraint("UNIQUE(token)", "Approval tokens must be unique.")

    @api.autovacuum
    def _gc_expired_previews(self):
        self.sudo().search([
            ("result_id", "=", 0),
            ("expires_at", "<", fields.Datetime.now()),
        ]).unlink()

    @api.model
    def _command(self, command, session_id):
        if not isinstance(command, str) or not 1 <= len(command.strip()) <= 280:
            raise UserError(_("Enter a command of up to 280 characters."))
        command = command.strip()
        if match := _LEAD.fullmatch(command):
            return self._preview("crm", match[1], session_id)
        if match := _QUOTE.fullmatch(command):
            return self._preview("quotation", match[1], session_id)
        normalized = command.lower()
        if _WRITE.search(command):
            raise UserError(_("Nila can create CRM leads and draft quotations. Try “Create a CRM lead named Website inquiry”."))
        requested = [key for key, pattern in _REPORT_ALIASES.items() if re.search(pattern, normalized)]
        if not requested and any(word in normalized for word in ("overview", "activity", "dashboard")):
            requested = ["sales", "crm", "shipments", "invoices"]
        if not requested:
            raise UserError(_("Try sales, quotations, CRM, shipments, invoices, bills, or purchases."))
        start, end = _period(normalized, fields.Date.context_today(self))
        reports = []
        for key in requested:
            try:
                reports.append(self._report(key, start, end))
            except AccessError:
                continue
        if not reports:
            raise AccessError(_("You do not have access to the requested reports."))
        return {"kind": "report", "from_date": start.isoformat(), "to_date": end.isoformat(),
                "company": self.env.company.display_name, "reports": reports,
                "restricted": len(reports) != len(requested)}

    @api.model
    def _report(self, key, start, end):
        model, date_field, filters, title = REPORTS[key]
        records = self.env[model]
        records.check_access("read")
        stop = end + timedelta(days=1)
        if records._fields[date_field].type == "datetime":
            # Convert the user's local reporting window into UTC for ORM domains.
            zone = pytz.timezone(self.env.user.tz or "UTC")
            start = zone.localize(datetime.combine(start, time.min)).astimezone(pytz.UTC).replace(tzinfo=None)
            stop = zone.localize(datetime.combine(stop, time.min)).astimezone(pytz.UTC).replace(tzinfo=None)
        domain = [("company_id", "=", self.env.company.id), (date_field, ">=", start),
                  (date_field, "<", stop), *filters]
        recent = records.search(domain, order=f"{date_field} desc, id desc", limit=6)
        totals = []
        if key in MONETARY_REPORTS:
            for currency, amount in records._read_group(domain, ["currency_id"], ["amount_total:sum"]):
                if currency:
                    totals.append({"currency": currency.name, "amount": format_amount(self.env, amount, currency)})
        return {"title": title, "count": records.search_count(domain),
                "totals": totals, "records": [_public_record(record) for record in recent]}

    @api.model
    def _preview(self, kind, name, session_id):
        name = name.strip().strip('"“”').strip()
        if not 1 <= len(name) <= 160 or any(ord(char) < 32 for char in name):
            raise UserError(_("Enter a name of up to 160 characters."))
        model, title = DRAFTS[kind]
        self.env[model].check_access("create")
        partner = self.env["res.partner"]
        if kind == "quotation":
            partner = partner.search([
                ("name", "=", name), ("company_id", "in", [False, self.env.company.id]),
            ], limit=2)
            if len(partner) != 1:
                raise UserError(_("Enter the exact name of one accessible customer to draft a quotation."))
        approval = self.sudo().create({
            "token": uuid4().hex, "actor_id": self.env.uid, "company_id": self.env.company.id,
            "session_digest": hashlib.sha256(session_id.encode()).hexdigest(),
            "expires_at": fields.Datetime.now() + timedelta(minutes=10),
            "kind": kind, "name": name, "partner_id": partner.id,
        })
        return {"kind": "approval", "token": approval.token, "title": title, "name": name,
                "company": self.env.company.display_name}

    @api.model
    def _confirm(self, token, session_id):
        if not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{32}", token):
            raise AccessError(_("This approval is unavailable."))
        query = SQL("""
            SELECT id FROM busiimu_copilot_approval
            WHERE token = %s AND actor_id = %s AND company_id = %s AND session_digest = %s
            FOR UPDATE
        """, token, self.env.uid, self.env.company.id, hashlib.sha256(session_id.encode()).hexdigest())
        self.env.cr.execute(query)
        row = self.env.cr.fetchone()
        if not row:
            raise AccessError(_("This approval is unavailable."))
        approval = self.sudo().browse(row[0])
        model, _title = DRAFTS[approval.kind]
        records = self.env[model]
        if approval.result_id:
            record = records.browse(approval.result_id).exists()
            if not record:
                raise UserError(_("The previously created record has been removed."))
            record.check_access("read")
            return {"kind": "created", "record": _public_record(record)}
        if approval.expires_at < fields.Datetime.now():
            raise UserError(_("This preview expired. Run the command again."))
        values = {"company_id": self.env.company.id}
        if approval.kind == "crm":
            values.update(name=approval.name, type="lead")
        else:
            partner = self.env["res.partner"].browse(approval.partner_id.id).exists()
            partner.check_access("read")
            if not partner or partner.name != approval.name or (partner.company_id and partner.company_id != self.env.company):
                raise UserError(_("The customer changed. Run the command again."))
            values["partner_id"] = partner.id
        record = records.create(values)
        approval.result_id = record.id
        return {"kind": "created", "record": _public_record(record)}
