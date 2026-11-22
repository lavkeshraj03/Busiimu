"""Read-only, explicitly enabled Ask Busiimu demo endpoints."""

import os
from datetime import date, datetime, timedelta, timezone

from odoo import api, http
from odoo.http import request
from odoo.service import security

from .. import gemini
from ..models.analyst import QUESTIONS


def utc_today():
    return datetime.now(timezone.utc).date()


def sample_report(start, end):
    """Generate reproducible example counts without looking up any ERP records."""
    rows = []
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        ordinal = day.toordinal()
        rows.append({
            "day": day.isoformat(),
            "orders_shipped": (ordinal * 7 + ordinal // 7) % 13 if day.weekday() < 5 else 0,
            "invoices_posted": (ordinal * 3 + ordinal // 7) % 10 if day.weekday() < 5 else 0,
        })
    metrics = ("orders_shipped", "invoices_posted")
    return {
        "source": "synthetic_commercial_activity",
        "from_date": start.isoformat(),
        "to_date": end.isoformat(),
        "timezone": "UTC",
        "totals": {metric: sum(row[metric] for row in rows) for metric in metrics},
        "items": rows,
    }


def _enabled(env):
    return os.getenv("BUSIIMU_AI_DEMO_DB") == env.cr.dbname


def _allowed(env):
    user = env.user.exists()
    return bool(user and user.active and user.has_group("base.group_system"))


def _reply(data, status=200):
    return request.make_json_response(data, status=status, headers={"Cache-Control": "no-store"})


class BusiimuAnalyst(http.Controller):
    @http.route("/busiimu/analyst/status", type="http", auth="user", methods=["GET"])
    def status(self):
        if not _allowed(request.env):
            return _reply({"error": "forbidden"}, 403)
        today = utc_today()
        enabled = _enabled(request.env)
        return _reply({
            "enabled": enabled,
            "gemini_available": enabled and bool(os.getenv("GEMINI_API_KEY", "").strip()),
            "from_date": (today - timedelta(days=6)).isoformat(),
            "to_date": today.isoformat(),
        })

    @http.route("/busiimu/analyst/report", type="http", auth="user", methods=["POST"], csrf=True)
    def report(self, question=None, from_date=None, to_date=None, **other):
        env = request.env
        if not _allowed(env):
            return _reply({"error": "forbidden"}, 403)
        if not _enabled(env):
            return _reply({"error": "demo_disabled"}, 404)
        if other or question not in QUESTIONS:
            return _reply({"error": "invalid_question"}, 400)
        try:
            start, end = date.fromisoformat(from_date), date.fromisoformat(to_date)
        except (TypeError, ValueError):
            return _reply({"error": "invalid_date_range"}, 400)
        if start.isoformat() != from_date or end.isoformat() != to_date:
            return _reply({"error": "invalid_date_range"}, 400)
        if not 0 <= (end - start).days < 90 or end > utc_today():
            return _reply({"error": "invalid_date_range"}, 400)

        report = sample_report(start, end)
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            return _reply({"report": report, "answer": None, "mode": "source_only"})

        runs = env["busiimu.analyst.run"]
        run_id = runs._reserve(question, start, end)
        if run_id is None:
            return _reply({"report": report, "error": "rate_limited"}, 429)
        outcome, failure = "answered", None
        try:
            answer = gemini.generate(api_key, QUESTIONS[question], report)
        except gemini.GeminiQuotaExceeded:
            outcome, failure = "quota", ("rate_limited", 429)
        except gemini.GeminiUnavailable:
            outcome, failure = "unavailable", ("provider_unavailable", 503)

        registry = env.registry.check_signaling()
        session = http.root.session_store.get(request.session.sid)
        with registry.cursor() as cr:
            current = api.Environment(cr, env.uid, {})
            allowed = session.uid == env.uid and _allowed(current) and security.check_session(session, current)
        if not allowed:
            runs._finish(run_id, "forbidden")
            return _reply({"error": "forbidden"}, 403)
        runs._finish(run_id, outcome)
        if failure:
            error, status = failure
            return _reply({"report": report, "error": error}, status)
        return _reply({
            "report": report, "answer": answer, "mode": "gemini",
            "model": gemini.MODEL, "run_id": run_id,
        })
