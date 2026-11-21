"""Verify the branded frontend and the real Odoo ORM in a disposable ERP deployment."""

import http.cookiejar
import json
import os
import re
import urllib.request
from uuid import uuid4


def main():
    origin = os.environ.get("BUSIIMU_ERP_TEST_ORIGIN", "http://127.0.0.1:8069")
    password = os.environ["BUSIIMU_ERP_INITIAL_PASSWORD"]
    client = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
    )

    def read(path):
        with client.open(origin + path, timeout=120) as response:
            return response.read()

    def rpc(path, params):
        body = json.dumps({"jsonrpc": "2.0", "method": "call", "params": params, "id": 1}).encode()
        request = urllib.request.Request(
            origin + path, data=body, headers={"Content-Type": "application/json"}
        )
        with client.open(request, timeout=120) as response:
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
    assert 'alt="Busiimu"' in login
    assert 'name="csrf_token"' in login
    assert read("/busiimu_brand/static/img/wordmark.png").startswith(b"\x89PNG")
    frontend_styles = re.findall(r'href="(/web/assets/[^"]+web.assets_frontend[^"]*\.css)"', login)
    assert any(b".busiimu-login" in read(path) for path in frontend_styles), "Missing login styles"

    session = rpc(
        "/web/session/authenticate", {"db": "busiimu", "login": "admin", "password": password}
    )
    assert session["uid"] and session["server_version_info"][0] == 19
    backend = read("/odoo").decode()
    assert "<title>Busiimu</title>" in backend
    scripts = re.findall(r'src="(/web/assets/[^"]+\.js)"', backend)
    assert any(b"busiimu_brand" in read(path) for path in scripts), "Missing backend brand assets"

    installed = model(
        "ir.module.module", "search_read", [["state", "=", "installed"]], fields=["name"]
    )
    assert {
        "busiimu_brand", "contacts", "crm", "sale_management", "sale_stock", "purchase_stock", "stock", "account"
    } <= {row["name"] for row in installed}
    name = f"Disposable Busiimu smoke {uuid4().hex}"
    identifier = model("res.partner", "create", {"name": name})
    try:
        assert model("res.partner", "read", [identifier], fields=["name"])[0]["name"] == name
    finally:
        model("res.partner", "unlink", [identifier])
    print("Busiimu branding, session, Community applications and real ORM writes passed.")


if __name__ == "__main__":
    main()
