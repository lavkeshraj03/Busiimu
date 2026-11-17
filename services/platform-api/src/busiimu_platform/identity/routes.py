from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import text

from busiimu_platform.audit import service as audit
from busiimu_platform.identity import service
from busiimu_platform.security import Principal, digest, email, require
from busiimu_platform.services import Services

router = APIRouter(prefix="/api/v1/auth", tags=["identity"])


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Credentials(Body):
    email: str = Field(max_length=320)
    password: SecretStr = Field(min_length=1, max_length=128)


class Registration(Credentials):
    password: SecretStr = Field(min_length=15, max_length=128)


class EmailBody(Body):
    email: str = Field(max_length=320)


class Proof(Body):
    token: SecretStr = Field(min_length=32, max_length=256)


class Reset(Proof):
    password: SecretStr = Field(min_length=15, max_length=128)


class PasswordBody(Body):
    password: SecretStr = Field(min_length=1, max_length=128)


class ChangePassword(PasswordBody):
    new_password: SecretStr = Field(min_length=15, max_length=128)


def services(request: Request) -> Services:
    return request.app.state.services  # type: ignore[no-any-return]


async def principal(request: Request, svc: Annotated[Services, Depends(services)]) -> Principal:
    value = await service.current(svc, request)
    assert value is not None
    return value


async def verified(user: Annotated[Principal, Depends(principal)]) -> Principal:
    require(user.status == "active", 403, "Verify your email before continuing")
    return user


async def protected(
    request: Request,
    svc: Annotated[Services, Depends(services)],
    user: Annotated[Principal, Depends(principal)],
) -> Principal:
    await service.mutation(svc, request, user)
    return user


async def anonymous_guard(request: Request, svc: Services) -> None:
    # A signed-in browser uses its authenticated CSRF value; anonymous flows use pre-sessions.
    user = await service.current(svc, request, optional=True)
    await service.mutation(svc, request, user)


@router.get("/csrf")
async def csrf(
    request: Request, response: Response, svc: Annotated[Services, Depends(services)]
) -> dict[str, str]:
    return await service.csrf(svc, request, response)


@router.post("/register", status_code=202)
async def register(
    body: Registration, request: Request, svc: Annotated[Services, Depends(services)]
) -> dict[str, str]:
    await anonymous_guard(request, svc)
    await svc.rate("register", request.client.host if request.client else "unknown", 5, 3600)
    address, canonical = email(body.email)
    hashed = await svc.passwords.hash(body.password.get_secret_value())
    async with svc.identity.begin() as connection:
        identifier = uuid4()
        created = (
            await connection.execute(
                text("""INSERT INTO identity.users(id,email,canonical_email,password_hash)
         VALUES(:id,:email,:canonical,:hash) ON CONFLICT(canonical_email) DO NOTHING RETURNING
id"""),
                {"id": identifier, "email": address, "canonical": canonical, "hash": hashed},
            )
        ).scalar()
        if created:
            await service.challenge(svc, connection, identifier, address, "verification")
            await audit.append(
                connection,
                None,
                request.state.request_id,
                "identity.registered",
                identifier,
                actor_id=identifier,
            )
    return {"message": "If eligible, a verification message has been queued."}


@router.post("/login")
async def login(
    body: Credentials,
    request: Request,
    response: Response,
    svc: Annotated[Services, Depends(services)],
) -> dict[str, str]:
    await anonymous_guard(request, svc)
    _, canonical = email(body.email)
    await svc.rate("login-account", canonical, 5, 300)
    await svc.rate("login-ip", request.client.host if request.client else "unknown", 30, 300)
    success = False
    async with svc.identity.begin() as connection:
        row = (
            (
                await connection.execute(
                    text("SELECT * FROM identity.users WHERE canonical_email=:email FOR UPDATE"),
                    {"email": canonical},
                )
            )
            .mappings()
            .first()
        )
        valid, upgraded = await svc.passwords.verify(
            body.password.get_secret_value(), row["password_hash"] if row else None
        )
        if valid and row and row["status"] != "disabled":
            if upgraded:
                await connection.execute(
                    text("UPDATE identity.users SET password_hash=:hash WHERE id=:id"),
                    {"hash": upgraded, "id": row["id"]},
                )
            await service.issue_session(svc, connection, row["id"], response, recent=True)
            await audit.append(
                connection,
                None,
                request.state.request_id,
                "identity.login",
                row["id"],
                actor_id=row["id"],
            )
            status = row["status"]
            success = True
        else:
            await audit.append(
                connection, None, request.state.request_id, "identity.login", outcome="denied"
            )
    if not success:
        raise HTTPException(401, "Invalid credentials")
    raw = request.cookies.get(service.cookie_name(svc, True), "")
    if raw:
        await svc.redis.delete("security:pre:" + digest(raw))
    service.clear_cookie(svc, response, True)
    return {"status": status}


@router.get("/session")
async def session(
    request: Request, user: Annotated[Principal, Depends(principal)]
) -> dict[str, object]:
    return {
        "user_id": str(user.user_id),
        "email": user.email,
        "status": user.status,
        "expires_at": user.expires_at,
        "email_delivery_configured": services(request).settings.mail_delivery_enabled,
    }


@router.post("/logout", status_code=204)
async def logout(
    request: Request, response: Response, svc: Annotated[Services, Depends(services)]
) -> None:
    user = await service.current(svc, request, optional=True)
    await service.mutation(svc, request, user)
    if user:
        async with svc.identity.begin() as connection:
            await connection.execute(
                text("UPDATE identity.sessions SET revoked_at=now() WHERE id=:id"),
                {"id": user.session_id},
            )
            await audit.append(connection, user, request.state.request_id, "identity.logout")
    service.clear_cookie(svc, response)


@router.post("/session-revocations", status_code=204)
async def revoke(
    request: Request,
    response: Response,
    svc: Annotated[Services, Depends(services)],
    user: Annotated[Principal, Depends(protected)],
) -> None:
    require(user.recent, 403, "Recent authentication required")
    async with svc.identity.begin() as connection:
        await connection.execute(
            text(
                "UPDATE identity.sessions SET revoked_at=now() WHERE "
                "user_id=:user AND revoked_at IS NULL"
            ),
            {"user": user.user_id},
        )
        await audit.append(connection, user, request.state.request_id, "identity.sessions.revoked")
    service.clear_cookie(svc, response)


async def request_proof(
    body: EmailBody, request: Request, svc: Services, purpose: Literal["verification", "reset"]
) -> dict[str, str]:
    await anonymous_guard(request, svc)
    _, canonical = email(body.email)
    await svc.rate(purpose + "-account", canonical, 3, 3600)
    await svc.rate(purpose + "-ip", request.client.host if request.client else "unknown", 10, 3600)
    async with svc.identity.begin() as connection:
        row = (
            (
                await connection.execute(
                    text("SELECT * FROM identity.users WHERE canonical_email=:email FOR UPDATE"),
                    {"email": canonical},
                )
            )
            .mappings()
            .first()
        )
        if row and (
            (purpose == "verification" and row["status"] == "pending_verification")
            or (purpose == "reset" and row["status"] == "active")
        ):
            await service.challenge(svc, connection, row["id"], row["email"], purpose)
            await audit.append(
                connection,
                None,
                request.state.request_id,
                "identity." + purpose + ".requested",
                actor_id=row["id"],
            )
    return {"message": "If eligible, a message has been queued."}


@router.post("/email-verification-requests", status_code=202)
async def verification_request(
    body: EmailBody, request: Request, svc: Annotated[Services, Depends(services)]
) -> dict[str, str]:
    return await request_proof(body, request, svc, "verification")


@router.post("/password-reset-requests", status_code=202)
async def reset_request(
    body: EmailBody, request: Request, svc: Annotated[Services, Depends(services)]
) -> dict[str, str]:
    return await request_proof(body, request, svc, "reset")


async def consume(
    body: Proof,
    request: Request,
    response: Response,
    svc: Services,
    purpose: str,
    new_password: str | None = None,
) -> None:
    await anonymous_guard(request, svc)
    await svc.rate(
        "consume-" + purpose, request.client.host if request.client else "unknown", 30, 300
    )
    new_hash = await svc.passwords.hash(new_password) if new_password is not None else None
    async with svc.identity.begin() as connection:
        # Lock user first everywhere (issue/login/consume) to avoid token issuance races/deadlocks.
        user = (
            (
                await connection.execute(
                    text("""
SELECT u.* FROM identity.users u JOIN identity.challenge_tokens t ON t.user_id=u.id
          WHERE t.digest=:digest AND t.purpose=:purpose FOR UPDATE OF u
"""),
                    {"digest": digest(body.token.get_secret_value()), "purpose": purpose},
                )
            )
            .mappings()
            .first()
        )
        require(user and user["status"] != "disabled", 400, "Invalid or expired proof")
        assert user is not None
        challenge = (
            await connection.execute(
                text("""UPDATE identity.challenge_tokens SET consumed_at=now()
          WHERE digest=:digest AND purpose=:purpose AND consumed_at IS NULL AND
expires_at>now() RETURNING id"""),
                {"digest": digest(body.token.get_secret_value()), "purpose": purpose},
            )
        ).scalar()
        require(challenge, 400, "Invalid or expired proof")
        if new_hash:
            await connection.execute(
                text(
                    "UPDATE identity.users SET password_hash=:hash WHERE id=:id AND status='active'"
                ),
                {"hash": new_hash, "id": user["id"]},
            )
        else:
            await connection.execute(
                text(
                    "UPDATE identity.users SET status='active' WHERE id=:id AND "
                    "status='pending_verification'"
                ),
                {"id": user["id"]},
            )
        await connection.execute(
            text(
                "UPDATE identity.sessions SET revoked_at=now() WHERE user_id=:id "
                "AND revoked_at IS NULL"
            ),
            {"id": user["id"]},
        )
        await audit.append(
            connection,
            None,
            request.state.request_id,
            "identity." + purpose + ".completed",
            user["id"],
            actor_id=user["id"],
        )
    service.clear_cookie(svc, response)


@router.post("/email-verifications", status_code=204)
async def verify(
    body: Proof, request: Request, response: Response, svc: Annotated[Services, Depends(services)]
) -> None:
    await consume(body, request, response, svc, "verification")


@router.post("/password-resets", status_code=204)
async def reset(
    body: Reset, request: Request, response: Response, svc: Annotated[Services, Depends(services)]
) -> None:
    await consume(body, request, response, svc, "reset", body.password.get_secret_value())


@router.post("/reauthentication", status_code=204)
async def reauth(
    body: PasswordBody,
    request: Request,
    response: Response,
    svc: Annotated[Services, Depends(services)],
    user: Annotated[Principal, Depends(protected)],
) -> None:
    await svc.rate("reauth", str(user.user_id), 5, 300)
    await service.reauthenticate(
        svc, user, body.password.get_secret_value(), response, request.state.request_id
    )


@router.put("/password", status_code=204)
async def change_password(
    body: ChangePassword,
    request: Request,
    response: Response,
    svc: Annotated[Services, Depends(services)],
    user: Annotated[Principal, Depends(protected)],
) -> None:
    await svc.rate("reauth", str(user.user_id), 5, 300)
    await service.reauthenticate(
        svc,
        user,
        body.password.get_secret_value(),
        response,
        request.state.request_id,
        body.new_password.get_secret_value(),
    )
