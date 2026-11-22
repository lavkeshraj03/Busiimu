"""Run inside the ERP shell against a disposable database. Uses only fake Meta data."""

import json
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

from odoo import Command
from odoo.exceptions import AccessError, UserError

from odoo.addons.busiimu_brand.meta_graph import MetaError


def verify(env):
    lead_id = str(uuid4().int)[:22]
    previous_lead = str(uuid4().int)[:22]
    fake_page = str(uuid4().int)[:22]
    fake_form = str(uuid4().int)[:22]
    app_id, app_secret, token = "1234", "a" * 32, "fake_page_access_token"
    now = datetime.now(timezone.utc)
    actor = env.ref("base.user_admin")
    company = actor.company_id
    store = env["busiimu.meta.lead.connection"]
    assert not store.search_count([("company_id", "=", company.id)])

    class GraphStub:
        allow = True

        def __init__(self, bearer, proof=None):
            self.bearer = bearer
            self.proof = proof

        def get(self, endpoint, **params):
            if endpoint == "debug_token":
                assert self.bearer == f"{app_id}|{app_secret}" and params["input_token"] == token
                return {"data": {
                    "is_valid": self.allow, "app_id": app_id, "type": "PAGE",
                    "scopes": ["leads_retrieval"], "profile_id": fake_page,
                }}
            assert self.bearer == token and len(self.proof) == 64
            if endpoint == "me":
                return {"id": fake_page, "name": "Fictional Retail Page"}
            if endpoint == f"{fake_page}/leadgen_forms":
                return {"data": [{"id": fake_form}]}
            assert endpoint == f"{fake_form}/leads"
            return {"data": []}

        def records(self, endpoint, **params):
            if endpoint == f"{fake_page}/leadgen_forms":
                yield {"id": fake_form, "name": "Job inquiry"}
                return
            assert endpoint == f"{fake_form}/leads"
            assert json.loads(params["filtering"])[0]["field"] == "time_created"
            yield {"id": previous_lead, "created_time": (now - timedelta(days=3)).isoformat(), "field_data": []}
            yield {
                "id": lead_id, "created_time": (now - timedelta(minutes=3)).isoformat(),
                "field_data": [
                    {"name": "full_name", "values": ["Synthetic Lead"]},
                    {"name": "email", "values": ["synthetic@example.com"]},
                    {"name": "phone_number", "values": ["5550100"]},
                    {"name": "comment", "values": ["<script>placeholder</script>"]},
                ],
            }

    with patch("odoo.addons.busiimu_brand.models.meta_leads.MetaGraph", GraphStub):
        connection = store._connect_page(company, actor, app_id, app_secret, token)
        assert connection.page_name == "Fictional Retail Page"
        assert token not in connection.credentials and app_secret not in connection.credentials
        connection._sync()
        assert connection.last_count == 1 and connection.status == "ready"
        leads = env["crm.lead"].with_context(active_test=False).search([("meta_lead_id", "=", lead_id)])
        assert len(leads) == 1 and leads.company_id == company
        assert leads.contact_name == "Synthetic Lead" and leads.email_from == "synthetic@example.com"
        assert leads.phone == "5550100" and "<script>" not in leads.description
        assert not env["crm.lead"].search_count([("meta_lead_id", "=", previous_lead)])
        leads.active = False
        connection._sync()
        assert connection.last_count == 0

        GraphStub.allow = False
        saved = connection.credentials
        try:
            store._connect_page(company, actor, app_id, app_secret, token)
        except MetaError:
            pass
        else:
            raise AssertionError("Invalid Meta authorization was accepted")
        assert connection.credentials == saved
        GraphStub.allow = True

        other = env["res.company"].create({"name": "Disposable Meta Company"})
        try:
            store._connect_page(other, actor, app_id, app_secret, token)
        except UserError:
            pass
        else:
            raise AssertionError("Same Page could be routed to two companies")
        try:
            connection.with_user(actor).read(["credentials"])
        except AccessError:
            pass
        else:
            raise AssertionError("Connector storage was exposed through normal model access")

        limited = env["res.users"].with_context(no_reset_password=True).create({
            "name": "Disposable Meta Worker", "login": str(uuid4()), "company_id": company.id,
            "company_ids": [Command.set(company.ids)], "group_ids": [Command.set([env.ref("base.group_user").id])],
        })
        connection.connected_by = limited
        try:
            connection._sync()
        except AccessError:
            pass
        else:
            raise AssertionError("Connector retained access after the CRM role was removed")

    print("Meta identity checks, encrypted storage, lead mapping, company isolation and repeat sync passed.")


try:
    verify(env)
finally:
    env.cr.rollback()
