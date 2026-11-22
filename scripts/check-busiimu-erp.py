"""Verify the branded frontend and the backend ORM in a disposable ERP deployment."""

import http.cookiejar
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from uuid import uuid4
from xml.etree import ElementTree


def main():
    origin = os.environ.get("BUSIIMU_ERP_TEST_ORIGIN", "http://127.0.0.1:8069")
    password = os.environ["BUSIIMU_ERP_INITIAL_PASSWORD"]
    client = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
    )

    def read(path, browser=client):
        with browser.open(origin + path, timeout=120) as response:
            return response.read()

    def rpc(path, params, browser=client):
        body = json.dumps({"jsonrpc": "2.0", "method": "call", "params": params, "id": 1}).encode()
        request = urllib.request.Request(
            origin + path, data=body, headers={"Content-Type": "application/json"}
        )
        with browser.open(request, timeout=120) as response:
            result = json.load(response)
        assert "error" not in result, result.get("error", {}).get("message")
        return result["result"]

    def model(name, method, *args, **kwargs):
        return rpc(
            f"/web/dataset/call_kw/{name}/{method}",
            {"model": name, "method": method, "args": args, "kwargs": kwargs},
        )

    login = read("/web/login").decode()
    assert "<title>Busiimu</title>" in login
    assert "busiimu-login-frame" in login
    assert "Powered by Odoo" not in login
    offline = read("/busiimu/offline").decode()
    assert "<title>Busiimu is offline</title>" in offline
    assert "Odoo logo" not in offline
    manifest = json.loads(read("/web/manifest.webmanifest"))
    assert manifest["name"] == "Busiimu"
    assert manifest["start_url"] == manifest["scope"] == "/busiimu"
    assert manifest["theme_color"] == "#081e3a"
    for size, icon in zip((192, 512), manifest["icons"], strict=True):
        assert icon["sizes"] == f"{size}x{size}"
        assert read(icon["src"]).startswith(b"\x89PNG")
    assert 'alt="Busiimu"' in login
    assert 'name="csrf_token"' in login
    assert read("/busiimu_brand/static/img/wordmark.png").startswith(b"\x89PNG")
    frontend_styles = re.findall(r'href="(/web/assets/[^"]+web.assets_frontend[^"]*\.css)"', login)
    assert any(b".busiimu-login" in read(path) for path in frontend_styles), "Missing login styles"

    session = rpc(
        "/web/session/authenticate", {"db": "busiimu", "login": "admin", "password": password}
    )
    assert session["uid"] and session["server_version_info"][0] == 19
    backend = read("/busiimu").decode()
    assert "<title>Busiimu</title>" in backend
    assert 'rel="apple-touch-icon" href="/busiimu_brand/static/img/app-192.png"' in backend
    scripts = re.findall(r'src="(/web/assets/[^"]+\.js)"', backend)
    assert any(b"busiimu_brand" in read(path) for path in scripts), "Missing backend brand assets"

    settings = ElementTree.fromstring(model("res.config.settings", "get_view", view_type="form")["arch"])
    assert settings.find(".//*[@id='iap_portal']") is None
    assert settings.find(".//setting[@id='ringover-voip']") is None
    users_help = settings.find(".//widget[@name='documentation_link'][@icon='fa-question-circle']")
    assert users_help.attrib["path"] == "https://www.busiimu.com/documentation/19.0/applications/general/users.html"
    documentation = [node.attrib["documentation"] for node in settings.findall(".//setting[@documentation]")]
    links = [node.attrib["href"] for node in settings.findall(".//a[@href]")]
    assert any(url.startswith("https://www.busiimu.com/documentation/19.0/") and url.endswith("#assign-leads")
               for url in documentation)
    assert any(url.startswith("https://www.busiimu.com/documentation/latest/") and url.endswith("third_party_shipper.html")
               for url in links)
    assert "https://www.barcodelookup.com/api-documentation" in documentation
    assert not any(urllib.parse.urlsplit(url).hostname in {"odoo.com", "www.odoo.com"} for url in documentation + links)

    status = json.loads(read("/busiimu/analyst/status"))
    assert isinstance(status["enabled"], bool)
    token = re.search(r'csrf_token:\s*"([^"]+)"', backend)[1]

    def analyst_post(params, expected, csrf=True):
        body = urllib.parse.urlencode(
            {**params, **({"csrf_token": token} if csrf else {})}
        ).encode()
        try:
            with client.open(origin + "/busiimu/analyst/report", data=body, timeout=30) as response:
                assert response.status == expected
                return json.load(response)
        except urllib.error.HTTPError as error:
            assert error.code == expected, error.code
            return json.load(error) if csrf else None

    request_fields = {
        "from_date": status["from_date"], "to_date": status["to_date"], "question": "overview"
    }
    analyst_post(request_fields, 400, csrf=False)
    if status["enabled"] and not status["gemini_available"]:
        assert analyst_post({**request_fields, "question": "other"}, 400)["error"] == "invalid_question"
        assert analyst_post({**request_fields, "from_date": "bad"}, 400)["error"] == "invalid_date_range"
        result = analyst_post(request_fields, 200)
        assert result["mode"] == "source_only" and result["answer"] is None
        report = result["report"]
        assert report["source"] == "synthetic_commercial_activity"
        assert len(report["items"]) == 7
        for key, total in report["totals"].items():
            assert total == sum(item[key] for item in report["items"])
    elif not status["enabled"]:
        assert analyst_post(request_fields, 404)["error"] == "demo_disabled"

    def nila_post(path, params, expected=200, browser=client, csrf=token):
        body = urllib.parse.urlencode({**params, "csrf_token": csrf}).encode()
        request = urllib.request.Request(origin + "/busiimu/nila/" + path, data=body)
        try:
            with browser.open(request, timeout=30) as response:
                assert response.status == expected
                assert "no-store" in response.headers["Cache-Control"]
                return json.load(response)
        except urllib.error.HTTPError as error:
            assert error.code == expected, error.code
            return json.load(error) if expected == 403 else None

    assert nila_post("command", {"command": "Show sales this month"})["reports"][0]["title"] == "Confirmed sales orders"
    nila_post("command", {"command": "Delete all sales orders"}, expected=400)
    nila_post("command", {"command": "Show sales"}, csrf="invalid", expected=400)

    [internal_group] = model(
        "ir.model.data", "search_read",
        [["module", "=", "base"], ["name", "=", "group_user"]], fields=["res_id"],
    )
    staff_login, staff_password = f"nila-smoke-{uuid4().hex}", uuid4().hex
    staff_id = model("res.users", "create", {
        "name": "Disposable Nila staff",
        "login": staff_login,
        "password": staff_password,
        "group_ids": [[6, 0, [internal_group["res_id"]]]],
    }, context={"no_reset_password": True})
    try:
        staff = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        rpc("/web/session/authenticate", {
            "db": "busiimu", "login": staff_login, "password": staff_password,
        }, browser=staff)
        staff_csrf = re.search(r'csrf_token:\s*"([^"]+)"', read("/busiimu", browser=staff).decode())[1]
        try:
            read("/busiimu/meta-leads/status", browser=staff)
        except urllib.error.HTTPError as error:
            assert error.code == 403
        else:
            raise AssertionError("A user without CRM manager access read the Meta connection status")
        nila_post("command", {"command": "Show posted invoices"}, 403, staff, staff_csrf)
        nila_post("command", {"command": "Create a CRM lead named Restricted"}, 403, staff, staff_csrf)
    finally:
        model("res.users", "unlink", [staff_id])

    invite_id = model(
        "ir.model.data", "search_read",
        [["module", "=", "auth_signup"], ["name", "=", "set_password_email"]],
        fields=["res_id"],
    )[0]["res_id"]
    invite = model("mail.template", "read", [invite_id], fields=["subject", "body_html"])[0]
    assert "sign in to Busiimu" in invite["subject"]
    assert not re.search(r"\bOdoo(?:Bot)?\b", invite["body_html"])
    installed = model(
        "ir.module.module", "search_read", [["state", "=", "installed"]], fields=["name"]
    )
    assert {
        "busiimu_brand", "contacts", "crm", "sale_management", "sale_stock", "purchase_stock", "stock", "account"
    } <= {row["name"] for row in installed}
    name = f"Disposable Busiimu smoke {uuid4().hex}"
    identifier = model("res.partner", "create", {"name": name})
    lead = None
    try:
        assert model("res.partner", "read", [identifier], fields=["name"])[0]["name"] == name
        lead_domain = [["name", "=", name]]
        approval = nila_post("command", {"command": f"Create a CRM lead named {name}"})
        assert approval["kind"] == "approval"
        assert model("crm.lead", "search_count", lead_domain) == 0
        confirmation = {"token": approval["token"]}
        other = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        rpc("/web/session/authenticate", {"db": "busiimu", "login": "admin", "password": password}, browser=other)
        other_token = re.search(r'csrf_token:\s*"([^"]+)"', read("/busiimu", browser=other).decode())[1]
        nila_post("confirm", confirmation, expected=403, browser=other, csrf=other_token)
        created = nila_post("confirm", confirmation)
        lead = created["record"]["id"]
        assert model("crm.lead", "search_count", lead_domain) == 1
        assert nila_post("confirm", confirmation) == created
        [sales_dashboard] = model(
            "ir.model.data", "search_read",
            [["module", "=", "spreadsheet_dashboard_sale"], ["name", "=", "spreadsheet_dashboard_sales"]],
            fields=["res_id"],
        )
        dashboard_url = f"/spreadsheet/dashboard/data/{sales_dashboard['res_id']}"
        approval = nila_post("command", {"command": f"Draft a quotation for {name}"})
        assert approval["kind"] == "approval"
        order = nila_post("confirm", {"token": approval["token"]})["record"]["id"]
        try:
            quotation = model("sale.order", "read", [order], fields=["partner_id", "state"])[0]
            assert quotation["partner_id"][0] == identifier and quotation["state"] == "draft"
            report = nila_post("command", {"command": "Show quotations"})["reports"][0]
            assert report["count"] and report["totals"]
            dashboard = json.loads(read(dashboard_url))
            assert not dashboard.get("is_sample"), "A real record should enable the live report"
            snapshot = dashboard["snapshot"]
            assert snapshot["globalFilters"], "Dashboard filters were lost"
            figures = snapshot["sheets"][0]["figures"]
            assert figures[0]["data"]["background"] == "#eef7f4"
            line_chart = next(figure["data"] for figure in figures if figure["data"].get("type") == "odoo_line")
            assert line_chart["dataSets"][0]["backgroundColor"] == "#08745a"
            assert line_chart["metaData"]["resModel"] == "sale.report"
        finally:
            model("sale.order", "unlink", [order])
    finally:
        if lead:
            model("crm.lead", "unlink", [lead])
        model("res.partner", "unlink", [identifier])
    print("Busiimu branding, session, installed applications and real ORM writes passed.")


if __name__ == "__main__":
    main()
