"""Internal audit records and quotas for synthetic analyst requests."""

from datetime import datetime, timedelta, timezone

from odoo import SUPERUSER_ID, api, fields, models


QUESTIONS = {
    "overview": "Summarize activity in this date range.",
    "shipments": "Summarize completed shipments in this date range.",
    "invoices": "Summarize posted invoices in this date range.",
}


class AnalystRun(models.Model):
    _name = "busiimu.analyst.run"
    _description = "Busiimu Analyst Audit"
    _order = "id desc"

    actor_id = fields.Many2one("res.users", index=True, ondelete="set null")
    question = fields.Selection([(key, label) for key, label in QUESTIONS.items()], required=True)
    date_from = fields.Date(required=True)
    date_to = fields.Date(required=True)
    outcome = fields.Selection([
        ("requested", "Requested"),
        ("answered", "Answered"),
        ("unavailable", "Provider unavailable"),
        ("quota", "Provider quota"),
        ("forbidden", "Access denied"),
    ], default="requested", required=True)

    @api.model
    def _reserve(self, question, date_from, date_to):
        actor = self.env.uid
        with self.env.registry.cursor() as cr:
            # Reserve quota and commit before contacting the provider. A worker crash
            # still leaves the attempt in the audit trail and counts toward the limits.
            cr.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
            cr.execute("SELECT pg_try_advisory_xact_lock(hashtext(%s))", ["busiimu.analyst.quota"])
            if not cr.fetchone()[0]:
                return None
            runs = api.Environment(cr, SUPERUSER_ID, {})[self._name]
            now = datetime.now(timezone.utc).replace(tzinfo=None)
            recent = [("create_date", ">=", now - timedelta(minutes=1))]
            day = [("create_date", ">=", datetime.combine(now.date(), datetime.min.time()))]
            if (
                runs.search_count([*recent, ("actor_id", "=", actor)], limit=3) >= 3
                or runs.search_count(recent, limit=5) >= 5
                or runs.search_count(day, limit=25) >= 25
            ):
                return None
            return runs.create({
                "actor_id": actor, "question": question, "date_from": date_from, "date_to": date_to,
            }).id

    @api.model
    def _finish(self, run_id, outcome):
        with self.env.registry.cursor() as cr:
            runs = api.Environment(cr, SUPERUSER_ID, {})[self._name]
            runs.browse(run_id).write({"outcome": outcome})
