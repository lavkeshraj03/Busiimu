from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException, Request, Response
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from busiimu_platform.audit import service as audit
from busiimu_platform.notifications.service import enqueue
from busiimu_platform.security import Principal, digest, equal, now, require, token
from busiimu_platform.services import Services


def cookie_name(services: Services, pre: bool = False) -> str:
    return ("__Host-" if services.settings.secure_cookie else "") + (
        "busiimu_preauth" if pre else "busiimu_session"
    )


def set_cookie(services: Services, response: Response, value: str, pre: bool = False) -> None:
    response.set_cookie(
        cookie_name(services, pre),
        value,
        httponly=True,
        secure=services.settings.secure_cookie,
        samesite="lax",
        path="/",
        max_age=services.settings.pre_session_seconds
        if pre
        else services.settings.session_absolute_seconds,
    )


def clear_cookie(services: Services, response: Response, pre: bool = False) -> None:
    response.delete_cookie(
        cookie_name(services, pre),
        path="/",
        httponly=True,
        secure=services.settings.secure_cookie,
        samesite="lax",
    )


async def current(services: Services, request: Request, optional: bool = False) -> Principal | None:
    raw = request.cookies.get(cookie_name(services), "")
    result = None
    if raw and len(raw) <= 256:
        async with services.identity.begin() as connection:
            row = (
                (
                    await connection.execute(
                        text("""SELECT s.*,u.email,u.status,
                (s.reauthenticated_at > now()-:recent * interval '1 second') AS recent
                FROM identity.sessions s JOIN identity.users u ON u.id=s.user_id
                WHERE s.digest=:digest AND s.revoked_at IS NULL AND s.expires_at>now()
                AND s.last_seen_at>now()-:idle * interval '1 second' AND u.status<>'disabled'
                FOR UPDATE OF s"""),
                        {
                            "digest": digest(raw),
                            "recent": services.settings.reauth_seconds,
                            "idle": services.settings.session_idle_seconds,
                        },
                    )
                )
                .mappings()
                .first()
            )
            if row:
                await connection.execute(
                    text(
                        """
UPDATE identity.sessions SET last_seen_at=now() WHERE id=:id AND
last_seen_at<now()-interval '30 seconds'
"""
                    ),
                    {"id": row["id"]},
                )
                result = Principal(
                    row["user_id"],
                    row["id"],
                    row["email"],
                    row["csrf"],
                    row["status"],
                    bool(row["recent"]),
                    row["expires_at"],
                )
    if result is None and not optional:
        raise HTTPException(401, "Authentication required")
    return result


async def csrf(services: Services, request: Request, response: Response) -> dict[str, str]:
    principal = await current(services, request, optional=True)
    if principal:
        return {"csrf_token": principal.csrf}
    await services.rate(
        "pre-session", request.client.host if request.client else "unknown", 60, 300
    )
    raw = request.cookies.get(cookie_name(services, True), "")
    try:
        existing = await services.redis.get("security:pre:" + digest(raw)) if raw else None
        if existing:
            return {"csrf_token": str(existing)}
        raw, value = token(), token()
        await services.redis.set(
            "security:pre:" + digest(raw), value, ex=services.settings.pre_session_seconds
        )
    except RedisError as error:
        raise HTTPException(503, "Security checks unavailable") from error
    set_cookie(services, response, raw, True)
    return {"csrf_token": value}


async def mutation(services: Services, request: Request, principal: Principal | None) -> None:
    require(
        request.headers.get("origin") == services.settings.web_origin, 403, "Invalid request origin"
    )
    if request.headers.get("content-length", "0") != "0":
        require(
            request.headers.get("content-type", "").split(";")[0] == "application/json",
            415,
            "JSON required",
        )
    supplied = request.headers.get("x-csrf-token", "")
    expected = principal.csrf if principal else None
    if principal is None:
        raw = request.cookies.get(cookie_name(services, True), "")
        try:
            expected = await services.redis.get("security:pre:" + digest(raw)) if raw else None
        except RedisError as error:
            raise HTTPException(503, "Security checks unavailable") from error
    require(expected and supplied and equal(str(expected), supplied), 403, "Invalid CSRF token")


async def issue_session(
    services: Services,
    connection: AsyncConnection,
    user_id: UUID,
    response: Response,
    recent: bool = False,
) -> UUID:
    raw, csrf_value, identifier = token(), token(), uuid4()
    await connection.execute(
        text("""INSERT INTO identity.sessions
      (id,user_id,digest,csrf,expires_at,reauthenticated_at)
      VALUES(:id,:user,:digest,:csrf,:expires,:recent)"""),
        {
            "id": identifier,
            "user": user_id,
            "digest": digest(raw),
            "csrf": csrf_value,
            "expires": now() + timedelta(seconds=services.settings.session_absolute_seconds),
            "recent": now() if recent else None,
        },
    )
    set_cookie(services, response, raw)
    return identifier


async def challenge(
    services: Services, connection: AsyncConnection, user_id: UUID, address: str, purpose: str
) -> None:
    await connection.execute(
        text(
            """
UPDATE identity.challenge_tokens SET consumed_at=now() WHERE user_id=:user AND
purpose=:purpose AND consumed_at IS NULL
"""
        ),
        {"user": user_id, "purpose": purpose},
    )
    identifier, raw = uuid4(), token()
    expires = (
        now() + timedelta(hours=24) if purpose == "verification" else now() + timedelta(minutes=30)
    )
    await connection.execute(
        text("""INSERT INTO identity.challenge_tokens(id,user_id,digest,purpose,expires_at)
     VALUES(:id,:user,:digest,:purpose,:expires)"""),
        {
            "id": identifier,
            "user": user_id,
            "digest": digest(raw),
            "purpose": purpose,
            "expires": expires,
        },
    )
    page = "verify-email" if purpose == "verification" else "reset-password"
    await enqueue(
        connection,
        services.settings.outbox_keys.get_secret_value(),
        address,
        "Verify your Busiimu email" if purpose == "verification" else "Reset your Busiimu password",
        f"{services.settings.web_origin}/{page}#token={raw}",
        purpose,
        identifier,
        expires,
    )


async def active_user(services: Services, user_id: UUID) -> bool:
    async with services.identity.connect() as connection:
        return bool(
            (
                await connection.execute(
                    text("SELECT 1 FROM identity.users WHERE id=:id AND status='active'"),
                    {"id": user_id},
                )
            ).scalar()
        )


async def reauthenticate(
    services: Services,
    principal: Principal,
    value: str,
    response: Response,
    request_id: str,
    change_to: str | None = None,
) -> None:
    async with services.identity.begin() as connection:
        user = (
            (
                await connection.execute(
                    text("SELECT * FROM identity.users WHERE id=:id FOR UPDATE"),
                    {"id": principal.user_id},
                )
            )
            .mappings()
            .one()
        )
        valid, upgraded = await services.passwords.verify(value, user["password_hash"])
        require(valid, 401, "Invalid credentials")
        if change_to is not None:
            upgraded = await services.passwords.hash(change_to)
        if upgraded:
            await connection.execute(
                text("UPDATE identity.users SET password_hash=:hash WHERE id=:id"),
                {"hash": upgraded, "id": principal.user_id},
            )
        await connection.execute(
            text(
                (
                    "UPDATE identity.sessions SET revoked_at=now() WHERE "
                    "user_id=:user AND revoked_at IS NULL"
                )
                + ("" if change_to is not None else " AND id=:id")
            ),
            {"user": principal.user_id, "id": principal.session_id},
        )
        await issue_session(services, connection, principal.user_id, response, recent=True)
        await audit.append(
            connection,
            principal,
            request_id,
            "identity.password.changed" if change_to else "identity.reauthenticated",
        )
