"""Explicit HTTP adapters around the immutable 0.1.0 module package."""

import asyncio
import inspect
from typing import Any, cast
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import Field
from sqlalchemy import text

from busiimu_platform.audit import service as audit
from busiimu_platform.identity.routes import Body
from busiimu_platform.module_engine import access
from busiimu_platform.module_engine.lifecycle import fresh
from busiimu_platform.module_engine.routes import Key, Limit, Offset, Reader, Service, Writer
from busiimu_platform.security import require
from busiimu_platform.tenancy import service as tenancy

router = APIRouter(
    prefix="/api/v1/organizations/{tenant_id}/workspace-notes", tags=["workspace notes"]
)


class NoteBody(Body):
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(max_length=2000)


@router.get("")
async def list_notes(
    tenant_id: UUID,
    request: Request,
    svc: Service,
    principal: Reader,
    limit: Limit = 25,
    offset: Offset = 0,
) -> dict[str, Any]:
    async with (
        asyncio.timeout(5),
        tenancy.scope(svc, principal, tenant_id, read_lock=True, bounded=True) as s,
    ):
        await fresh(svc, request, principal)
        await access.capability(svc, s, "workspace_notes", "workspace_notes.notes.list")
        # Pagination is an HTTP representation adapter owned by Workspace Notes.
        # The published 0.1.0 package/tenant handlers remain byte-for-byte unchanged.
        total: int = (
            await s.connection.execute(
                text("""SELECT count(*) FROM workspace_notes.notes
            WHERE tenant_id=:tenant"""),
                {"tenant": tenant_id},
            )
        ).scalar_one()
        result = [
            dict(row)
            for row in (
                await s.connection.execute(
                    text("""SELECT id,title,body,category,
            created_at FROM workspace_notes.notes WHERE tenant_id=:tenant
            ORDER BY created_at DESC,id DESC LIMIT :limit OFFSET :offset"""),
                    {"tenant": tenant_id, "limit": limit, "offset": offset},
                )
            ).mappings()
        ]
        return {"items": result, "total": total, "limit": limit, "offset": offset}


@router.post("", status_code=201)
async def create_note(
    tenant_id: UUID, body: NoteBody, request: Request, svc: Service, principal: Writer, key: Key
) -> dict[str, Any]:
    await svc.rate("workspace-notes-create", str(principal.user_id), 60, 60)
    async with (
        asyncio.timeout(5),
        tenancy.scope(svc, principal, tenant_id, write=True, bounded=True) as s,
    ):
        await fresh(svc, request, principal)
        handler = await access.capability(svc, s, "workspace_notes", "workspace_notes.notes.create")
        payload = body.model_dump()
        previous = await tenancy.receipt(s, "workspace_notes.note.create", key, payload)
        if previous is not None:
            return previous
        invocation = handler.function(s, True, body.title, body.body)
        require(inspect.isawaitable(invocation), 409, "Compiled capability unavailable")
        identifier = await cast(Any, invocation)
        result = {"id": str(identifier)}
        await audit.append(
            s.connection,
            principal,
            request.state.request_id,
            "workspace_notes.note.created",
            identifier,
            tenant_id,
        )
        await tenancy.save_receipt(s, "workspace_notes.note.create", key, payload, result)
        return result
