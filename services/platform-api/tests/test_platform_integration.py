"""Exercise actual roles, Redis, HTTP cookies and SMTP on disposable infrastructure."""

import os
import re
import secrets
import socket
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from email import policy
from email.parser import BytesParser
from uuid import uuid4

import pytest
from aiosmtpd.controller import Controller
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from busiimu_platform.config import PlatformSettings
from busiimu_platform.main import create_app
from busiimu_platform.notifications.worker import MailSettings, deliver_one

pytestmark = pytest.mark.integration
PASSWORD = "A careful test password 2026"
ORIGIN = "http://localhost:3000"


class Capture:
    def __init__(self):
        self.messages = []

    async def handle_DATA(self, server, session, envelope):
        self.messages.append(BytesParser(policy=policy.default).parsebytes(envelope.content))
        return "250 Captured for isolated test"


@pytest.fixture
def platform():
    if not os.getenv("RUN_INTEGRATION"):
        pytest.skip("Disposable PostgreSQL and Redis required")
    settings = PlatformSettings(rate_key=secrets.token_hex(32))
    with socket.socket() as stream:
        stream.bind(("127.0.0.1", 0))
        port = stream.getsockname()[1]
    capture = Capture()
    smtp = Controller(capture, hostname="127.0.0.1", port=port)
    smtp.start()
    mail = MailSettings(smtp_host="127.0.0.1", smtp_port=port, smtp_security="plain")
    engine = create_engine(mail.mail_database_url.get_secret_value(), hide_parameters=True)
    admin = create_engine(os.environ["MIGRATION_DATABASE_URL"], hide_parameters=True)
    # An isolated test database is mandatory; never erase a developer/customer database.
    assert admin.url.database == "busiimu_test"
    with admin.begin() as conn:
        conn.execute(
            text("TRUNCATE identity.users, audit.events, notifications.delivery_outbox CASCADE")
        )
    with ExitStack() as stack:
        clients = []

        def client():
            result = stack.enter_context(TestClient(create_app(settings)))
            clients.append(result)
            return result

        def delivery(address, subject):
            for _ in range(30):
                if not deliver_one(mail, engine):
                    break
            messages = [
                m for m in capture.messages if m["To"] == address and subject in m["Subject"]
            ]
            assert messages, "Expected controlled SMTP message"
            body = messages[-1].get_body(preferencelist=("plain",)).get_content()
            return re.search(r"#token=([A-Za-z0-9_-]+)", body).group(1)

        yield client, delivery, admin, settings, mail, engine, capture
    engine.dispose()
    admin.dispose()
    smtp.stop()


def mutate(client, path, body=None, method="POST", **headers):
    challenge = client.get("/api/v1/auth/csrf")
    assert challenge.status_code == 200, challenge.text
    headers = {"Origin": ORIGIN, "X-CSRF-Token": challenge.json()["csrf_token"], **headers}
    return client.request(method, "/api/v1/" + path, json=body, headers=headers)


def registered(platform, address=None):
    factory, delivery, *_ = platform
    client = factory()
    address = address or f"test-{uuid4().hex}@example.com"
    response = mutate(client, "auth/register", {"email": address, "password": PASSWORD})
    assert response.status_code == 202, response.text
    proof = delivery(address, "Verify")
    response = mutate(client, "auth/email-verifications", {"token": proof})
    assert response.status_code == 204, response.text
    response = mutate(client, "auth/login", {"email": address, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return client, address


def organization(client, name="Test organization"):
    result = mutate(
        client, "organizations", {"display_name": name}, **{"Idempotency-Key": uuid4().hex}
    )
    assert result.status_code == 201, result.text
    return result.json()["id"]


def invited(platform, owner, tenant, recipient, role="member"):
    response = mutate(
        owner,
        f"organizations/{tenant}/invitations",
        {"email": recipient, "role": role},
        **{"Idempotency-Key": uuid4().hex},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"], platform[1](recipient, "Join")


def test_controlled_smtp_identity_and_reset(platform):
    factory, delivery, admin, *_ = platform
    client = factory()
    address = f"identity-{uuid4().hex}@example.com"
    assert (
        client.post(
            "/api/v1/auth/register", json={"email": address, "password": PASSWORD}
        ).status_code
        == 403
    )
    pre = client.get("/api/v1/auth/csrf")
    pre_cookie = client.cookies.get("busiimu_preauth")
    assert "HttpOnly" in pre.headers["set-cookie"] and "SameSite=lax" in pre.headers["set-cookie"]
    for origin in ["null", "https://attacker.example"]:
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"email": address, "password": PASSWORD},
                headers={"Origin": origin, "X-CSRF-Token": pre.json()["csrf_token"]},
            ).status_code
            == 403
        )
    body = {"email": address, "password": PASSWORD}
    first = mutate(client, "auth/register", body)
    duplicate = mutate(client, "auth/register", body)
    assert first.status_code == duplicate.status_code == 202 and first.json() == duplicate.json()
    assert mutate(client, "auth/login", body).status_code == 200
    assert client.cookies.get("busiimu_session") != pre_cookie
    assert client.cookies.get("busiimu_preauth") is None
    assert (
        mutate(
            client, "organizations", {"display_name": "Blocked"}, **{"Idempotency-Key": uuid4().hex}
        ).status_code
        == 403
    )
    proof = delivery(address, "Verify")
    assert client.get("/api/v1/auth/email-verifications").status_code == 405
    assert (
        mutate(client, "auth/password-resets", {"token": proof, "password": PASSWORD}).status_code
        == 400
    )
    anonymous = factory()
    # Compete on the proof with independent pre-sessions. A signed-in contender
    # may correctly lose its session before CSRF validation when the other wins.
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda c: mutate(c, "auth/email-verifications", {"token": proof}).status_code,
                [factory(), anonymous],
            )
        )
    assert sorted(results) == [204, 400]
    assert client.get("/api/v1/auth/session").status_code == 401
    assert mutate(client, "auth/email-verifications", {"token": proof}).status_code == 400
    assert mutate(client, "auth/login", body).status_code == 200
    other = factory()
    assert mutate(other, "auth/login", body).status_code == 200
    session = other.cookies.get("busiimu_session")
    assert mutate(client, "auth/password-reset-requests", {"email": address}).status_code == 202
    proof = delivery(address, "Reset")
    new_password = "A completely different password"
    assert (
        mutate(
            client, "auth/password-resets", {"token": proof, "password": new_password}
        ).status_code
        == 204
    )
    assert other.get("/api/v1/auth/session").status_code == 401
    assert (
        mutate(
            client, "auth/password-resets", {"token": proof, "password": new_password}
        ).status_code
        == 400
    )
    assert (
        mutate(client, "auth/login", {"email": address, "password": new_password}).status_code
        == 200
    )
    with admin.connect() as conn:
        hashes = conn.execute(text("SELECT digest FROM identity.sessions")).scalars().all()
        assert session not in hashes
        assert (
            conn.execute(
                text(
                    "SELECT count(*) FROM notifications.delivery_outbox "
                    "WHERE state='sent' AND payload IS NOT NULL"
                )
            ).scalar()
            == 0
        )


def test_two_tenants_permissions_invites_and_stale_membership(platform):
    owner, _ = registered(platform)
    member, address = registered(platform)
    outsider, _ = registered(platform)
    a, b = organization(owner, "Organization A"), organization(outsider, "Organization B")
    invitation, proof = invited(platform, owner, a, address)
    assert mutate(outsider, "invitation-acceptances", {"token": proof}).status_code == 400
    assert mutate(member, "invitation-acceptances", {"token": proof}).status_code == 200
    assert mutate(member, "invitation-acceptances", {"token": proof}).status_code == 400
    own = member.get(f"/api/v1/organizations/{a}/memberships/me").json()["id"]
    for path in ["settings", "memberships", "invitations", "audit-events"]:
        assert member.get(f"/api/v1/organizations/{b}/{path}").status_code == 404
    assert member.get(f"/api/v1/organizations/{a}/memberships").status_code == 403
    assert (
        mutate(
            member,
            f"organizations/{a}/settings",
            {"display_name": "Denied"},
            method="PATCH",
            **{"If-Match": '"1"'},
        ).status_code
        == 403
    )
    assert (
        mutate(
            owner, f"organizations/{a}/memberships/{own}", {"role": "admin"}, method="PATCH"
        ).status_code
        == 204
    )
    assert (
        mutate(
            member,
            f"organizations/{a}/invitations",
            {"email": "another@example.com", "role": "admin"},
            **{"Idempotency-Key": uuid4().hex},
        ).status_code
        == 403
    )
    assert (
        mutate(
            member, f"organizations/{a}/memberships/{own}", {"role": "owner"}, method="PATCH"
        ).status_code
        == 422
    )
    assert (
        mutate(
            member,
            f"organizations/{a}/settings",
            {"display_name": "Renamed"},
            method="PATCH",
            **{"If-Match": '"1"'},
        ).status_code
        == 200
    )
    assert (
        mutate(
            owner,
            f"organizations/{a}/settings",
            {"display_name": "Stale"},
            method="PATCH",
            **{"If-Match": '"1"'},
        ).status_code
        == 409
    )
    for invalid_timezone in ["/etc/passwd", "../etc", "Unknown/Zone", ""]:
        response = mutate(
            owner,
            f"organizations/{a}/settings",
            {"timezone": invalid_timezone},
            method="PATCH",
            **{"If-Match": '"2"'},
        )
        assert response.status_code == 422
    assert mutate(owner, f"organizations/{a}/membership-departures").status_code == 409
    assert mutate(owner, f"organizations/{a}/memberships/{own}", method="DELETE").status_code == 204
    assert member.get(f"/api/v1/organizations/{a}/settings").status_code == 404
    assert len(member.get("/api/v1/organizations").json()["items"]) == 0
    _, new_proof = invited(platform, owner, a, address)
    assert mutate(member, "invitation-acceptances", {"token": new_proof}).status_code == 409
    audit = owner.get(f"/api/v1/organizations/{a}/audit-events").json()
    assert any(e["action"] == "platform.membership.removed" for e in audit["items"])
    assert invitation not in outsider.get(f"/api/v1/organizations/{b}/invitations").text


def test_real_runtime_rls_pool_and_grants(platform):
    owner, _ = registered(platform)
    a, b = organization(owner, "A"), organization(owner, "B")
    first = owner.get("/api/v1/organizations?limit=1&offset=0").json()
    second = owner.get("/api/v1/organizations?limit=1&offset=1").json()
    assert first["total"] == second["total"] == 2
    assert first["items"][0]["id"] == a and second["items"][0]["id"] == b
    assert owner.get("/api/v1/organizations?limit=0").status_code == 422
    user = owner.get("/api/v1/auth/session").json()["user_id"]
    engine = create_engine(platform[3].database_url.get_secret_value(), pool_size=1, max_overflow=0)
    try:
        for current in [a, b]:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "SELECT set_config('app.actor_id',:actor,true),"
                        "set_config('app.tenant_id',:tenant,true)"
                    ),
                    {"actor": user, "tenant": current},
                )
                assert [
                    str(x)
                    for x in conn.execute(text("SELECT id FROM tenancy.organizations")).scalars()
                ] == [current]
                assert (
                    conn.execute(
                        text(
                            "UPDATE tenancy.organization_settings SET locale='fr' "
                            "WHERE tenant_id=:id"
                        ),
                        {"id": b if current == a else a},
                    ).rowcount
                    == 0
                )
            with engine.connect() as conn:
                assert not conn.execute(text("SELECT id FROM tenancy.organizations")).all()
        with pytest.raises(RuntimeError), engine.begin() as conn:
            conn.execute(text("SELECT set_config('app.tenant_id',:id,true)"), {"id": a})
            raise RuntimeError("Force rollback")
        with engine.connect() as conn:
            assert not conn.execute(text("SELECT id FROM tenancy.organizations")).all()
            assert not conn.execute(
                text("SELECT * FROM tenancy.list_my_organizations(:actor)"), {"actor": user}
            ).all()
        for sql in [
            "SELECT * FROM identity.users",
            "UPDATE audit.events SET action='erased'",
            "DELETE FROM audit.events",
            "TRUNCATE audit.events",
            "SET ROLE busiimu_tenant_bootstrap",
            "CREATE TEMP TABLE shadow(id int)",
            "CREATE TABLE tenancy.forbidden(id int)",
        ]:
            with engine.connect() as conn, pytest.raises(DBAPIError):
                conn.execute(text(sql))
    finally:
        engine.dispose()


def test_concurrent_acceptance_and_atomic_owner_transfer(platform):
    owner, _ = registered(platform)
    member, address = registered(platform)
    a = organization(owner)
    _, proof = invited(platform, owner, a, address)
    with ThreadPoolExecutor(max_workers=2) as pool:
        # Different sessions/processes race on the same invitation; only one can consume it.
        other = platform[0]()
        assert (
            mutate(other, "auth/login", {"email": address, "password": PASSWORD}).status_code == 200
        )
        results = list(
            pool.map(
                lambda c: mutate(c, "invitation-acceptances", {"token": proof}).status_code,
                [member, other],
            )
        )
    assert sorted(results) == [200, 400]
    target = member.get(f"/api/v1/organizations/{a}/memberships/me").json()["id"]
    key = uuid4().hex
    assert (
        mutate(
            owner,
            f"organizations/{a}/ownership-transfers",
            {"membership_id": target},
            **{"Idempotency-Key": key},
        ).status_code
        == 204
    )
    assert (
        mutate(
            owner,
            f"organizations/{a}/ownership-transfers",
            {"membership_id": target},
            **{"Idempotency-Key": key},
        ).status_code
        == 204
    )
    assert member.get(f"/api/v1/organizations/{a}/memberships/me").json()["role"] == "owner"
    assert mutate(member, f"organizations/{a}/membership-departures").status_code == 409
    assert (
        mutate(
            owner,
            f"organizations/{a}/ownership-transfers",
            {"membership_id": target},
            **{"Idempotency-Key": uuid4().hex},
        ).status_code
        == 403
    )


def test_delivery_outage_and_wrong_key_keep_encrypted_queue(platform):
    factory, delivery, admin, settings, mail, engine, capture = platform
    client = factory()
    address = f"mail-{uuid4().hex}@example.com"
    assert (
        mutate(client, "auth/register", {"email": address, "password": PASSWORD}).status_code == 202
    )
    unavailable = mail.model_copy(update={"smtp_port": 1})
    assert deliver_one(unavailable, engine)
    with admin.begin() as conn:
        row = conn.execute(
            text("SELECT payload,state,last_error FROM notifications.delivery_outbox")
        ).one()
        assert row.state == "pending" and row.last_error == "delivery_unavailable"
        assert address not in row.payload and "#token=" not in row.payload
        conn.execute(text("UPDATE notifications.delivery_outbox SET available_at=now()"))
    wrong = mail.model_copy(
        update={
            "outbox_keys": type(mail.outbox_keys)("AQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQE=")
        }
    )
    assert deliver_one(wrong, engine)
    with admin.begin() as conn:
        assert (
            conn.execute(text("SELECT last_error FROM notifications.delivery_outbox")).scalar()
            == "encryption_key_unavailable"
        )
        conn.execute(text("UPDATE notifications.delivery_outbox SET available_at=now()"))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: deliver_one(mail, engine), range(2)))
    assert sorted(results) == [False, True]
    assert delivery(address, "Verify")
    assert len(capture.messages) == 1


@pytest.mark.parametrize("kind", ["idle", "absolute", "disabled", "revoked"])
def test_authoritative_session_invalidations(platform, kind):
    client, _ = registered(platform)
    user = client.get("/api/v1/auth/session").json()["user_id"]
    queries = {
        "idle": "UPDATE identity.sessions SET last_seen_at=now()-interval '31 minutes' "
        "WHERE user_id=:id",
        "absolute": "UPDATE identity.sessions SET expires_at=now()-interval '1 second' "
        "WHERE user_id=:id",
        "disabled": "UPDATE identity.users SET status='disabled' WHERE id=:id",
        "revoked": "UPDATE identity.sessions SET revoked_at=now() WHERE user_id=:id",
    }
    with platform[2].begin() as conn:
        conn.execute(text(queries[kind]), {"id": user})
    assert client.get("/api/v1/auth/session").status_code == 401
    assert client.get("/api/v1/organizations").status_code == 401


def test_csrf_rotation_payload_bounds_and_rate_limit(platform):
    client, address = registered(platform)
    old_csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    old_cookie = client.cookies.get("busiimu_session")
    assert mutate(client, "auth/reauthentication", {"password": PASSWORD}).status_code == 204
    assert old_cookie != client.cookies.get("busiimu_session")
    assert (
        client.post(
            "/api/v1/auth/logout", headers={"Origin": ORIGIN, "X-CSRF-Token": old_csrf}
        ).status_code
        == 403
    )
    response = client.post(
        "/api/v1/auth/login",
        content="x" * 16385,
        headers={"Content-Type": "application/json", "Content-Length": "1"},
    )
    assert response.status_code == 413 and response.headers["X-Request-ID"]
    assert (
        client.post(
            "/api/v1/auth/login",
            data={"email": address, "password": PASSWORD},
            headers={
                "Origin": ORIGIN,
                "X-CSRF-Token": client.get("/api/v1/auth/csrf").json()["csrf_token"],
            },
        ).status_code
        == 415
    )
    # Initial successful login consumed one account attempt; four wrong ones exhaust the window.
    for _ in range(4):
        assert (
            mutate(
                client, "auth/login", {"email": address, "password": "Wrong password value"}
            ).status_code
            == 401
        )
    assert mutate(client, "auth/login", {"email": address, "password": PASSWORD}).status_code == 429


def test_security_redis_outage_fails_closed(platform):
    settings = platform[3].model_copy(
        update={"redis_url": type(platform[3].redis_url)("redis://127.0.0.1:1/0")}
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/v1/auth/csrf").status_code == 503


def test_helper_actor_forgery_and_search_path(platform):
    owner, _ = registered(platform)
    foreign, _ = registered(platform)
    a = organization(owner)
    actor_id = owner.get("/api/v1/auth/session").json()["user_id"]
    other_id = foreign.get("/api/v1/auth/session").json()["user_id"]
    engine = create_engine(platform[3].database_url.get_secret_value())
    try:
        with engine.begin() as conn:
            conn.execute(text("SELECT set_config('app.actor_id',:actor,true)"), {"actor": actor_id})
            # Runtime cannot create shadows. Helpers also ignore an untrusted search path.
            conn.execute(text("SET LOCAL search_path=pg_temp,public"))
            assert [
                str(r[0])
                for r in conn.execute(
                    text("SELECT id FROM tenancy.list_my_organizations(:actor)"),
                    {"actor": actor_id},
                )
            ] == [a]
            assert not conn.execute(
                text("SELECT id FROM tenancy.list_my_organizations(:actor)"), {"actor": other_id}
            ).all()
        with engine.begin() as conn, pytest.raises(DBAPIError):
            conn.execute(text("SELECT set_config('app.actor_id',:actor,true)"), {"actor": actor_id})
            conn.execute(
                text(
                    "SELECT * FROM tenancy.create_organization_with_owner"
                    "(:other,:id,:member,'Forged','key','hash')"
                ),
                {"other": other_id, "id": uuid4(), "member": uuid4()},
            )
    finally:
        engine.dispose()


def test_mutation_audit_failure_rolls_back_bootstrap(platform):
    client, _ = registered(platform)
    admin = platform[2]
    with admin.begin() as conn:
        conn.execute(text("REVOKE INSERT ON audit.events FROM busiimu_runtime"))
    try:
        response = mutate(
            client,
            "organizations",
            {"display_name": "Must roll back"},
            **{"Idempotency-Key": uuid4().hex},
        )
        assert response.status_code == 500
        assert client.get("/api/v1/organizations").json()["items"] == []
    finally:
        with admin.begin() as conn:
            conn.execute(text("GRANT INSERT ON audit.events TO busiimu_runtime"))


@pytest.mark.parametrize("invalid", ["expired", "revoked", "reissued", "issuer_removed"])
def test_invitation_invalidations(platform, invalid):
    owner, _ = registered(platform)
    issuer, issuer_email = registered(platform)
    recipient, recipient_email = registered(platform)
    tenant_id = organization(owner)
    _, issuer_proof = invited(platform, owner, tenant_id, issuer_email, "admin")
    assert mutate(issuer, "invitation-acceptances", {"token": issuer_proof}).status_code == 200
    invitation_id, proof = invited(platform, issuer, tenant_id, recipient_email)
    if invalid == "expired":
        with platform[2].begin() as conn:
            conn.execute(
                text(
                    "UPDATE tenancy.invitations SET expires_at=now()-interval '1 "
                    "second' WHERE id=:id"
                ),
                {"id": invitation_id},
            )
    elif invalid == "revoked":
        assert (
            mutate(
                owner, f"organizations/{tenant_id}/invitations/{invitation_id}", method="DELETE"
            ).status_code
            == 204
        )
    elif invalid == "reissued":
        invited(platform, owner, tenant_id, recipient_email)
    else:
        member_id = issuer.get(f"/api/v1/organizations/{tenant_id}/memberships/me").json()["id"]
        assert (
            mutate(
                owner, f"organizations/{tenant_id}/memberships/{member_id}", method="DELETE"
            ).status_code
            == 204
        )
    assert mutate(recipient, "invitation-acceptances", {"token": proof}).status_code == 400


def test_concurrent_owner_transfers_leave_exactly_one_owner(platform):
    owner, _ = registered(platform)
    first, first_email = registered(platform)
    second, second_email = registered(platform)
    tenant_id = organization(owner)
    targets = []
    for client, address in [(first, first_email), (second, second_email)]:
        _, proof = invited(platform, owner, tenant_id, address)
        assert mutate(client, "invitation-acceptances", {"token": proof}).status_code == 200
        targets.append(client.get(f"/api/v1/organizations/{tenant_id}/memberships/me").json()["id"])
    # Independent HTTP sessions for the same owner avoid sharing a mutable cookie jar.
    owner_email = owner.get("/api/v1/auth/session").json()["email"]
    other = platform[0]()
    assert (
        mutate(other, "auth/login", {"email": owner_email, "password": PASSWORD}).status_code == 200
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda pair: (
                    mutate(
                        pair[0],
                        f"organizations/{tenant_id}/ownership-transfers",
                        {"membership_id": pair[1]},
                        **{"Idempotency-Key": uuid4().hex},
                    ).status_code
                ),
                [(owner, targets[0]), (other, targets[1])],
            )
        )
    assert sorted(results) == [204, 403]
    with platform[2].connect() as conn:
        assert (
            conn.execute(
                text(
                    "SELECT count(*) FROM tenancy.memberships WHERE tenant_id=:id AND "
                    "role='owner' AND status='active'"
                ),
                {"id": tenant_id},
            ).scalar()
            == 1
        )


def test_timeout_and_cancellation_release_tenant_context(platform):
    import asyncio

    from sqlalchemy.ext.asyncio import create_async_engine

    client, _ = registered(platform)
    tenant_id = organization(client)
    user_id = client.get("/api/v1/auth/session").json()["user_id"]

    async def exercise():
        engine = create_async_engine(
            platform[3].database_url.get_secret_value(), pool_size=1, max_overflow=0
        )
        try:
            with pytest.raises(TimeoutError):
                async with asyncio.timeout(0.05), engine.begin() as conn:
                    await conn.execute(
                        text(
                            "SELECT "
                            "set_config('app.actor_id',:actor,true),set_config('app.tenant_id',:tenant,true)"
                        ),
                        {"actor": user_id, "tenant": tenant_id},
                    )
                    await conn.execute(text("SELECT pg_sleep(2)"))
            async with engine.connect() as conn:
                assert not (await conn.execute(text("SELECT id FROM tenancy.organizations"))).all()
        finally:
            await engine.dispose()

    asyncio.run(exercise())


def test_role_provisioning_rejects_unexpected_elevation(platform):
    from busiimu_platform.provision import main

    with platform[2].begin() as conn:
        conn.execute(text("ALTER ROLE busiimu_identity_runtime CREATEDB"))
    try:
        with pytest.raises(ValueError, match="Unexpected privileges"):
            main()
    finally:
        with platform[2].begin() as conn:
            conn.execute(text("ALTER ROLE busiimu_identity_runtime NOCREATEDB"))
