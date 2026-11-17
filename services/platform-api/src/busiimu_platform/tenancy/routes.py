from datetime import timedelta
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import Field
from sqlalchemy import text

from busiimu_platform.audit import service as audit
from busiimu_platform.authorization.service import PERMISSIONS, check, may_manage
from busiimu_platform.identity.routes import Body, Proof, protected, services, verified
from busiimu_platform.identity.service import active_user
from busiimu_platform.notifications.service import enqueue
from busiimu_platform.security import Principal, actor, digest, email, now, require, tenant, token
from busiimu_platform.services import Services
from busiimu_platform.tenancy import service

router = APIRouter(prefix="/api/v1", tags=["organizations"])
Svc = Annotated[Services, Depends(services)]
User = Annotated[Principal, Depends(verified)]
Writer = Annotated[Principal, Depends(protected)]
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]


class OrganizationBody(Body):
    display_name: str = Field(min_length=1, max_length=120)


class SettingsBody(Body):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    timezone: str | None = Field(default=None, min_length=1, max_length=100)
    locale: str | None = Field(default=None, pattern=r"^[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{2,8})*$")


class RoleBody(Body):
    role: Literal["admin", "member"]


class InvitationBody(RoleBody):
    email: str = Field(max_length=320)


class TransferBody(Body):
    membership_id: UUID


@router.get("/organizations")
async def list_organizations(
    svc: Svc, user: User, limit: int = 25, offset: int = 0
) -> dict[str, Any]:
    require(1 <= limit <= 100 and offset >= 0, 422, "Invalid pagination")
    async with svc.tenancy.begin() as connection:
        rows = await service.organizations(connection, user)
    rows.sort(key=lambda row: (row["display_name"].casefold(), str(row["id"])))
    return {
        "items": rows[offset : offset + limit],
        "limit": limit,
        "offset": offset,
        "total": len(rows),
    }


@router.post("/organizations", status_code=201)
async def create_organization(
    body: OrganizationBody, request: Request, svc: Svc, user: Writer, key: Key
) -> dict[str, Any]:
    require(user.status == "active", 403, "Verify your email before continuing")
    name = body.display_name.strip()
    require(name, 422, "Organization name is required")
    await svc.rate("organization-create", str(user.user_id), 10, 86400)
    async with svc.tenancy.begin() as connection:
        await actor(connection, user.user_id)
        result = (
            (
                await connection.execute(
                    text("""SELECT * FROM tenancy.create_organization_with_owner
         (:actor,:id,:member,:name,:key,:hash)"""),
                    {
                        "actor": user.user_id,
                        "id": uuid4(),
                        "member": uuid4(),
                        "name": name,
                        "key": key,
                        "hash": digest(name),
                    },
                )
            )
            .mappings()
            .one()
        )
        await tenant(connection, result["id"])
        if result["created"]:
            await audit.append(
                connection,
                user,
                request.state.request_id,
                "platform.organization.created",
                result["id"],
                result["id"],
            )
        return {"id": str(result["id"]), "display_name": name}


@router.get("/organizations/{organization_id}")
@router.get("/organizations/{organization_id}/settings")
async def get_settings(
    organization_id: UUID, svc: Svc, user: User, response: Response
) -> dict[str, Any]:
    async with service.scope(svc, user, organization_id) as scope:
        result = await service.settings(scope)
        response.headers["ETag"] = f'"{result["version"]}"'
        result["permissions"] = sorted(PERMISSIONS[scope.role])
        return result


@router.patch("/organizations/{organization_id}/settings")
async def update_settings(
    organization_id: UUID,
    body: SettingsBody,
    request: Request,
    svc: Svc,
    user: Writer,
    version: Annotated[str, Header(alias="If-Match", pattern=r'^"?[1-9][0-9]*"?$')],
) -> dict[str, Any]:
    if body.timezone:
        try:
            ZoneInfo(body.timezone)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise HTTPException(422, "Unknown timezone") from error
    async with service.scope(svc, user, organization_id, True) as scope:
        check(scope.role, "platform.organization.update")
        old = await service.settings(scope)
        require(
            old["version"] == int(version.strip('"')), 409, "Settings changed; reload and retry"
        )
        name = (body.display_name if body.display_name is not None else old["display_name"]).strip()
        require(name, 422, "Organization name is required")
        await scope.connection.execute(
            text("UPDATE tenancy.organizations SET display_name=:name WHERE id=:id"),
            {"name": name, "id": organization_id},
        )
        await scope.connection.execute(
            text("""UPDATE tenancy.organization_settings SET timezone=:timezone,
          locale=:locale,version=version+1 WHERE tenant_id=:id"""),
            {
                "timezone": body.timezone or old["timezone"],
                "locale": body.locale or old["locale"],
                "id": organization_id,
            },
        )
        await audit.append(
            scope.connection,
            user,
            request.state.request_id,
            "platform.organization.updated",
            organization_id,
            organization_id,
        )
        return await service.settings(scope)


@router.get("/organizations/{organization_id}/memberships/me")
async def own_membership(organization_id: UUID, svc: Svc, user: User) -> dict[str, Any]:
    async with service.scope(svc, user, organization_id) as scope:
        return {"id": str(scope.membership_id), "role": scope.role, "user_id": str(user.user_id)}


@router.get("/organizations/{organization_id}/memberships")
async def memberships(
    organization_id: UUID, svc: Svc, user: User, limit: int = 25, offset: int = 0
) -> dict[str, Any]:
    require(1 <= limit <= 100 and offset >= 0, 422, "Invalid pagination")
    async with service.scope(svc, user, organization_id) as scope:
        check(scope.role, "platform.membership.read")
        rows = [
            dict(r)
            for r in (
                await scope.connection.execute(
                    text("""SELECT id,user_id,role,status FROM tenancy.memberships
          WHERE tenant_id=:tenant ORDER BY created_at,id LIMIT :limit OFFSET :offset"""),
                    {"tenant": organization_id, "limit": limit, "offset": offset},
                )
            ).mappings()
        ]
        total: int = (
            await scope.connection.execute(
                text("SELECT count(*) FROM tenancy.memberships WHERE tenant_id=:id"),
                {"id": organization_id},
            )
        ).scalar_one()
    # Compose through Identity's public facade, not its private tables in Tenancy.
    from busiimu_platform.identity.directory import summaries

    identities = await summaries(svc, [r["user_id"] for r in rows])
    return {
        "items": [{**r, "email": identities.get(r["user_id"], "Unavailable")} for r in rows],
        "limit": limit,
        "offset": offset,
        "total": total,
    }


async def change_member(
    organization_id: UUID,
    membership_id: UUID,
    request: Request,
    svc: Services,
    user: Principal,
    role: str | None,
) -> None:
    async with service.scope(svc, user, organization_id, True) as scope:
        check(scope.role, "platform.membership.manage")
        target = (
            (
                await scope.connection.execute(
                    text(
                        (
                            "SELECT * FROM tenancy.memberships WHERE tenant_id=:tenant AND "
                            "id=:id FOR UPDATE"
                        )
                    ),
                    {"tenant": organization_id, "id": membership_id},
                )
            )
            .mappings()
            .first()
        )
        require(target, 404, "Resource not found")
        assert target is not None
        may_manage(scope.role, target["role"], role)
        require(membership_id != scope.membership_id, 409, "Use membership departure to leave")
        if role:
            require(target["status"] == "active", 409, "Membership is not active")
            await scope.connection.execute(
                text(
                    "UPDATE tenancy.memberships SET role=:role WHERE id=:id AND tenant_id=:tenant"
                ),
                {"id": membership_id, "role": role, "tenant": organization_id},
            )
        else:
            await scope.connection.execute(
                text(
                    "UPDATE tenancy.memberships SET status='removed' WHERE id=:id AND "
                    "tenant_id=:tenant"
                ),
                {"id": membership_id, "tenant": organization_id},
            )
        await audit.append(
            scope.connection,
            user,
            request.state.request_id,
            "platform.membership.changed" if role else "platform.membership.removed",
            membership_id,
            organization_id,
        )


@router.patch("/organizations/{organization_id}/memberships/{membership_id}", status_code=204)
async def role_change(
    organization_id: UUID,
    membership_id: UUID,
    body: RoleBody,
    request: Request,
    svc: Svc,
    user: Writer,
) -> None:
    await change_member(organization_id, membership_id, request, svc, user, body.role)


@router.delete("/organizations/{organization_id}/memberships/{membership_id}", status_code=204)
async def remove_member(
    organization_id: UUID, membership_id: UUID, request: Request, svc: Svc, user: Writer
) -> None:
    await change_member(organization_id, membership_id, request, svc, user, None)


@router.post("/organizations/{organization_id}/membership-departures", status_code=204)
async def leave(organization_id: UUID, request: Request, svc: Svc, user: Writer) -> None:
    async with service.scope(svc, user, organization_id, True) as scope:
        require(scope.role != "owner", 409, "Transfer ownership before leaving")
        await scope.connection.execute(
            text(
                "UPDATE tenancy.memberships SET status='removed' WHERE id=:id AND tenant_id=:tenant"
            ),
            {"id": scope.membership_id, "tenant": organization_id},
        )
        await audit.append(
            scope.connection,
            user,
            request.state.request_id,
            "platform.membership.departed",
            scope.membership_id,
            organization_id,
        )


@router.post("/organizations/{organization_id}/ownership-transfers", status_code=204)
async def transfer(
    organization_id: UUID, body: TransferBody, request: Request, svc: Svc, user: Writer, key: Key
) -> None:
    require(user.recent, 403, "Recent authentication required")
    async with service.scope(svc, user, organization_id, True) as scope:
        payload = {"membership_id": str(body.membership_id)}
        if await service.receipt(scope, "ownership-transfer", key, payload) is not None:
            return
        check(scope.role, "platform.owner.transfer")
        target = (
            (
                await scope.connection.execute(
                    text(
                        """
SELECT * FROM tenancy.memberships WHERE id=:id AND tenant_id=:tenant AND status='active'
FOR UPDATE
"""
                    ),
                    {"id": body.membership_id, "tenant": organization_id},
                )
            )
            .mappings()
            .first()
        )
        require(
            target and body.membership_id != scope.membership_id,
            409,
            "Choose another active member",
        )
        assert target is not None
        require(await active_user(svc, target["user_id"]), 409, "Target account is not active")
        await scope.connection.execute(
            text("UPDATE tenancy.memberships SET role='admin' WHERE id=:id AND tenant_id=:tenant"),
            {"id": scope.membership_id, "tenant": organization_id},
        )
        await scope.connection.execute(
            text("UPDATE tenancy.memberships SET role='owner' WHERE id=:id AND tenant_id=:tenant"),
            {"id": body.membership_id, "tenant": organization_id},
        )
        await audit.append(
            scope.connection,
            user,
            request.state.request_id,
            "platform.owner.transferred",
            body.membership_id,
            organization_id,
        )
        await service.save_receipt(scope, "ownership-transfer", key, payload, {"completed": True})


@router.post("/organizations/{organization_id}/invitations", status_code=201)
async def invite(
    organization_id: UUID, body: InvitationBody, request: Request, svc: Svc, user: Writer, key: Key
) -> dict[str, Any]:
    address, canonical = email(body.email)
    await svc.rate("invite", str(organization_id), 30, 3600)
    async with service.scope(svc, user, organization_id, True) as scope:
        check(scope.role, "platform.invitation.manage")
        may_manage(scope.role, "member", body.role)
        payload = {"email": canonical, "role": body.role}
        existing = await service.receipt(scope, "invitation", key, payload)
        if existing is not None:
            return existing
        await scope.connection.execute(
            text("""UPDATE tenancy.invitations SET revoked_at=now()
          WHERE tenant_id=:tenant AND canonical_email=:email AND accepted_at IS NULL AND
revoked_at IS NULL"""),
            {"tenant": organization_id, "email": canonical},
        )
        identifier, raw = uuid4(), token()
        expires = now() + timedelta(hours=72)
        await scope.connection.execute(
            text("""INSERT INTO tenancy.invitations
         (id,tenant_id,email,canonical_email,role,issuer_id,digest,expires_at)
         VALUES(:id,:tenant,:email,:canonical,:role,:issuer,:digest,:expires)"""),
            {
                "id": identifier,
                "tenant": organization_id,
                "email": address,
                "canonical": canonical,
                "role": body.role,
                "issuer": scope.membership_id,
                "digest": digest(raw),
                "expires": expires,
            },
        )
        await enqueue(
            scope.connection,
            svc.settings.outbox_keys.get_secret_value(),
            address,
            "Join an organization on Busiimu",
            f"{svc.settings.web_origin}/invitations/accept#token={raw}",
            "invitation",
            identifier,
            expires,
            organization_id,
        )
        await audit.append(
            scope.connection,
            user,
            request.state.request_id,
            "platform.invitation.created",
            identifier,
            organization_id,
        )
        result = {"id": str(identifier), "status": "pending"}
        await service.save_receipt(scope, "invitation", key, payload, result)
        return result


@router.get("/organizations/{organization_id}/invitations")
async def invitations(
    organization_id: UUID, svc: Svc, user: User, limit: int = 25, offset: int = 0
) -> dict[str, Any]:
    require(1 <= limit <= 100 and offset >= 0, 422, "Invalid pagination")
    async with service.scope(svc, user, organization_id) as scope:
        check(scope.role, "platform.invitation.manage")
        rows = [
            dict(r)
            for r in (
                await scope.connection.execute(
                    text("""SELECT id,email,role,expires_at,revoked_at,accepted_at
         FROM tenancy.invitations WHERE tenant_id=:id ORDER BY created_at,id LIMIT :limit
OFFSET :offset"""),
                    {"id": organization_id, "limit": limit, "offset": offset},
                )
            ).mappings()
        ]
        total: int = (
            await scope.connection.execute(
                text("SELECT count(*) FROM tenancy.invitations WHERE tenant_id=:id"),
                {"id": organization_id},
            )
        ).scalar_one()
        return {"items": rows, "limit": limit, "offset": offset, "total": total}


@router.delete("/organizations/{organization_id}/invitations/{invitation_id}", status_code=204)
async def revoke_invitation(
    organization_id: UUID, invitation_id: UUID, request: Request, svc: Svc, user: Writer
) -> None:
    async with service.scope(svc, user, organization_id, True) as scope:
        check(scope.role, "platform.invitation.manage")
        row = (
            (
                await scope.connection.execute(
                    text("SELECT role FROM tenancy.invitations WHERE tenant_id=:tenant AND id=:id"),
                    {"tenant": organization_id, "id": invitation_id},
                )
            )
            .mappings()
            .first()
        )
        require(row, 404, "Resource not found")
        assert row is not None
        may_manage(scope.role, "member", row["role"])
        await scope.connection.execute(
            text(
                "UPDATE tenancy.invitations SET revoked_at=now() WHERE tenant_id=:tenant AND id=:id"
            ),
            {"tenant": organization_id, "id": invitation_id},
        )
        await audit.append(
            scope.connection,
            user,
            request.state.request_id,
            "platform.invitation.revoked",
            invitation_id,
            organization_id,
        )


@router.post("/invitation-acceptances")
async def accept_invitation(
    body: Proof, request: Request, svc: Svc, user: Writer
) -> dict[str, str]:
    require(user.status == "active", 403, "Verify your email before continuing")
    await svc.rate("accept-invitation", str(user.user_id), 20, 300)
    _, canonical = email(user.email)
    hashed = digest(body.token.get_secret_value())
    async with svc.tenancy.begin() as connection:
        await actor(connection, user.user_id)
        found = (
            (
                await connection.execute(
                    text("SELECT * FROM tenancy.lookup_invitation(:actor,:email,:digest)"),
                    {"actor": user.user_id, "email": canonical, "digest": hashed},
                )
            )
            .mappings()
            .first()
        )
        require(found, 400, "Invalid or expired invitation")
        assert found is not None
        organization_id = found["tenant_id"]
        await tenant(connection, organization_id)
        await connection.execute(
            text("SELECT id FROM tenancy.organizations WHERE id=:id FOR UPDATE"),
            {"id": organization_id},
        )
        invitation = (
            (
                await connection.execute(
                    text("""
SELECT i.* FROM tenancy.invitations i JOIN tenancy.organizations o ON o.id=i.tenant_id
         WHERE i.id=:id AND i.tenant_id=:tenant AND i.digest=:digest AND
i.canonical_email=:email
         AND i.expires_at>now() AND i.revoked_at IS NULL AND i.accepted_at IS NULL AND
o.status='active' FOR UPDATE OF i
"""),
                    {
                        "id": found["id"],
                        "tenant": organization_id,
                        "digest": hashed,
                        "email": canonical,
                    },
                )
            )
            .mappings()
            .first()
        )
        require(invitation, 400, "Invalid or expired invitation")
        assert invitation is not None
        issuer = (
            (
                await connection.execute(
                    text(
                        (
                            "SELECT role FROM tenancy.memberships WHERE id=:id AND "
                            "tenant_id=:tenant AND status='active'"
                        )
                    ),
                    {"id": invitation["issuer_id"], "tenant": organization_id},
                )
            )
            .mappings()
            .first()
        )
        require(
            issuer
            and (
                issuer["role"] == "owner"
                or (issuer["role"] == "admin" and invitation["role"] == "member")
            ),
            400,
            "Invalid or expired invitation",
        )
        present = (
            await connection.execute(
                text(
                    "SELECT id FROM tenancy.memberships WHERE tenant_id=:tenant AND user_id=:user"
                ),
                {"tenant": organization_id, "user": user.user_id},
            )
        ).scalar()
        require(not present, 409, "Membership already exists; contact an administrator")
        member_id = uuid4()
        await connection.execute(
            text(
                "INSERT INTO tenancy.memberships(id,tenant_id,user_id,role) "
                "VALUES(:id,:tenant,:user,:role)"
            ),
            {
                "id": member_id,
                "tenant": organization_id,
                "user": user.user_id,
                "role": invitation["role"],
            },
        )
        await connection.execute(
            text(
                "UPDATE tenancy.invitations SET accepted_at=now() WHERE id=:id "
                "AND tenant_id=:tenant"
            ),
            {"id": invitation["id"], "tenant": organization_id},
        )
        await audit.append(
            connection,
            user,
            request.state.request_id,
            "platform.invitation.accepted",
            member_id,
            organization_id,
        )
        return {"organization_id": str(organization_id)}


@router.get("/organizations/{organization_id}/audit-events")
async def audit_events(
    organization_id: UUID, svc: Svc, user: User, limit: int = 25, offset: int = 0
) -> dict[str, Any]:
    require(1 <= limit <= 100 and offset >= 0, 422, "Invalid pagination")
    async with service.scope(svc, user, organization_id) as scope:
        check(scope.role, "platform.audit.read")
        from busiimu_platform.audit.directory import list_events

        return await list_events(scope.connection, organization_id, limit, offset)
