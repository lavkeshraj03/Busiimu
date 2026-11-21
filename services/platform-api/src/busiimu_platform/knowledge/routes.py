"""Authorized document ingestion, deletion and evidence access."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request, Response

from busiimu_platform.audit import service as audit
from busiimu_platform.config import PlatformSettings
from busiimu_platform.identity import service as identity
from busiimu_platform.identity.routes import Body
from busiimu_platform.knowledge.storage import Storage, StorageUnavailable, UnsafeDocument
from busiimu_platform.knowledge.text import Upload
from busiimu_platform.security import Principal, require
from busiimu_platform.services import Services
from busiimu_platform.tenancy.service import Scope
from busiimu_platform.tenant_http import Key, Limit, Offset, Page, Reader, Svc, Writer
from busiimu_platform.workflow import Row, authorized, execute, fetch, first, one

router = APIRouter(prefix="/api/v1/organizations/{organization_id}/knowledge", tags=["knowledge"])


class Document(Body):
    id: UUID
    filename: str
    created_at: datetime
    state: Literal["pending", "ready", "deleting"]
    pipeline_version: int


class Evidence(Body):
    document_id: UUID
    filename: str
    ordinal: int
    first_line: int
    line_count: int
    body: str


DOCUMENT_FIELDS = "id,filename,created_at,state,pipeline_version"
EVIDENCE_FIELDS = "c.document_id,d.filename,c.ordinal,c.first_line,c.line_count,c.body"
READY_CHUNKS = """FROM knowledge.chunks c JOIN knowledge.documents d
 ON d.tenant_id=c.tenant_id AND d.id=c.document_id
 WHERE c.tenant_id=:tenant AND d.state='ready'"""


def storage(settings: PlatformSettings) -> Storage:
    try:
        return Storage(
            settings.document_storage_endpoint,
            settings.document_storage_bucket,
            settings.document_storage_region,
            settings.document_storage_access_key,
            settings.document_storage_secret_key,
            settings.document_scanner_host,
            settings.document_scanner_port,
            local=settings.app_env in {"local", "test"},
        )
    except (StorageUnavailable, ValueError):
        raise HTTPException(503, "Document storage is unavailable") from None


async def recheck(svc: Services, request: Request, user: Principal) -> Principal:
    latest = await identity.current(svc, request)
    require(latest is not None and latest.session_id == user.session_id, 401, "Session revoked")
    assert latest is not None
    return latest


@router.get("/documents")
async def documents(
    organization_id: UUID, svc: Svc, user: Reader, limit: Limit = 25, offset: Offset = 0
) -> Page[Document]:
    async with authorized(svc, user, organization_id, "knowledge.read") as current:
        summary = await one(
            current,
            """SELECT count(*) AS total FROM knowledge.documents
                            WHERE tenant_id=:tenant AND state<>'deleted'""",
        )
        items = await fetch(
            current,
            f"""SELECT {DOCUMENT_FIELDS} FROM knowledge.documents
            WHERE tenant_id=:tenant AND state<>'deleted'
            ORDER BY created_at DESC,id LIMIT :limit OFFSET :offset""",
            limit=limit,
            offset=offset,
        )
        return Page[Document].model_validate(
            {**summary, "items": items, "limit": limit, "offset": offset}
        )


@router.post("/documents", status_code=201)
async def ingest(
    organization_id: UUID, request: Request, body: Upload, svc: Svc, user: Writer, key: Key
) -> Document:
    args = {"actor": user.user_id, "key": key}
    lookup = f"""SELECT {DOCUMENT_FIELDS}, content_hash FROM knowledge.documents
        WHERE tenant_id=:tenant AND created_by=:actor AND request_key=:key"""
    fingerprint = body.fingerprint
    async with authorized(svc, user, organization_id, "knowledge.write") as current:
        existing = await first(current, lookup, **args)
        if existing is not None:
            replay = replay_or_pending(existing, fingerprint)
            if replay is not None:
                return replay
        client = storage(svc.settings)
        await svc.rate("knowledge.upload", str(organization_id), 20, 60)

    data = body.text.encode("utf-8")
    try:
        await client.scan(data)
    except UnsafeDocument:
        raise HTTPException(422, "The document did not pass malware scanning") from None
    except StorageUnavailable:
        raise HTTPException(503, "Document scanner is unavailable") from None

    latest = await recheck(svc, request, user)
    async with authorized(svc, latest, organization_id, "knowledge.write", write=True) as current:
        existing = await first(current, lookup, **args)
        if existing is None:
            identifier = uuid4()
            await execute(
                current,
                """INSERT INTO knowledge.documents
                (tenant_id,id,created_by,request_key,content_hash,filename)
                VALUES(:tenant,:id,:actor,:key,:hash,:filename)""",
                id=identifier,
                hash=fingerprint,
                filename=body.filename,
                **args,
            )
            await audit.append(
                current.connection,
                latest,
                request.state.request_id,
                "knowledge.document.reserved",
                identifier,
                organization_id,
            )
        else:
            replay = replay_or_pending(existing, fingerprint)
            if replay is not None:
                return replay
            identifier = existing["id"]

    latest = await recheck(svc, request, user)
    async with authorized(svc, latest, organization_id, "knowledge.write", write=True) as current:
        record = await one(current, lookup, **args)
        replay = replay_or_pending(record, fingerprint)
        if replay is not None:
            return replay
        try:
            await client.put(organization_id, identifier, data)
        except StorageUnavailable:
            raise HTTPException(
                503, "Document storage is unavailable. Retry the same upload."
            ) from None
        for ordinal, chunk in enumerate(body.chunks(), start=1):
            await execute(
                current,
                """INSERT INTO knowledge.chunks
                (tenant_id,document_id,ordinal,first_line,line_count,body)
                VALUES(:tenant,:id,:ordinal,:first_line,:line_count,:body)""",
                id=identifier,
                ordinal=ordinal,
                first_line=chunk.first_line,
                line_count=chunk.line_count,
                body=chunk.body,
            )
        await execute(
            current,
            """UPDATE knowledge.documents SET state='ready'
                      WHERE tenant_id=:tenant AND id=:id""",
            id=identifier,
        )
        await audit.append(
            current.connection,
            latest,
            request.state.request_id,
            "knowledge.document.indexed",
            identifier,
            organization_id,
        )
        return document({**record, "state": "ready"})


def document(row: Row) -> Document:
    return Document.model_validate({field: row[field] for field in Document.model_fields})


def replay_or_pending(row: Row, fingerprint: str) -> Document | None:
    require(row["content_hash"] == fingerprint, 409, "Idempotency key payload conflict")
    require(row["state"] in {"pending", "ready"}, 409, "Document was removed")
    return document(row) if row["state"] == "ready" else None


@router.delete("/documents/{document_id}", status_code=204)
async def remove(
    organization_id: UUID, document_id: UUID, request: Request, svc: Svc, user: Writer
) -> Response:
    lookup = "SELECT state FROM knowledge.documents WHERE tenant_id=:tenant AND id=:id"
    async with authorized(svc, user, organization_id, "knowledge.write", write=True) as current:
        row = await one(current, lookup, id=document_id)
        if row["state"] == "deleted":
            return Response(status_code=204)
        require(row["state"] != "pending", 409, "Finish the pending upload before deleting it")
        client = storage(svc.settings)
        if row["state"] == "ready":
            await execute(
                current,
                """UPDATE knowledge.documents SET state='deleting'
                          WHERE tenant_id=:tenant AND id=:id""",
                id=document_id,
            )
            await execute(
                current,
                """DELETE FROM knowledge.chunks
                          WHERE tenant_id=:tenant AND document_id=:id""",
                id=document_id,
            )
            await audit.append(
                current.connection,
                user,
                request.state.request_id,
                "knowledge.document.deletion_started",
                document_id,
                organization_id,
            )

    latest = await recheck(svc, request, user)
    async with authorized(svc, latest, organization_id, "knowledge.write", write=True) as current:
        row = await one(current, lookup, id=document_id)
        if row["state"] == "deleted":
            return Response(status_code=204)
        try:
            await client.delete(organization_id, document_id)
        except StorageUnavailable:
            raise HTTPException(503, "Document storage is unavailable. Retry deletion.") from None
        await execute(
            current,
            """UPDATE knowledge.documents SET state='deleted',filename=NULL
                      WHERE tenant_id=:tenant AND id=:id""",
            id=document_id,
        )
        await audit.append(
            current.connection,
            latest,
            request.state.request_id,
            "knowledge.document.deleted",
            document_id,
            organization_id,
        )
    return Response(status_code=204)


@router.get("/search")
async def search(
    organization_id: UUID,
    svc: Svc,
    user: Reader,
    q: Annotated[str, Query(min_length=1, max_length=200)],
    limit: Annotated[int, Query(ge=1, le=20)] = 10,
) -> list[Evidence]:
    async with authorized(svc, user, organization_id, "knowledge.read") as current:
        return await find_evidence(current, q, limit)


async def find_evidence(current: Scope, query: str, limit: int) -> list[Evidence]:
    require(
        bool(query.strip()) and all(char.isprintable() for char in query),
        422,
        "Enter a search query",
    )
    rows = await fetch(
        current,
        f"""SELECT {EVIDENCE_FIELDS} {READY_CHUNKS}
         AND c.keywords @@ plainto_tsquery('simple',:q)
         ORDER BY ts_rank(c.keywords,plainto_tsquery('simple',:q)) DESC,
           c.document_id,c.ordinal LIMIT :limit""",
        q=query,
        limit=limit,
    )
    return [Evidence.model_validate(row) for row in rows]


async def read_evidence(current: Scope, document_id: UUID, ordinal: int) -> Evidence | None:
    row = await first(
        current,
        f"""SELECT {EVIDENCE_FIELDS} {READY_CHUNKS}
        AND c.document_id=:id AND c.ordinal=:ordinal""",
        id=document_id,
        ordinal=ordinal,
    )
    return Evidence.model_validate(row) if row is not None else None


@router.get("/documents/{document_id}/chunks/{ordinal}")
async def citation(
    organization_id: UUID, document_id: UUID, ordinal: int, svc: Svc, user: Reader
) -> Evidence:
    async with authorized(svc, user, organization_id, "knowledge.read") as current:
        evidence = await read_evidence(current, document_id, ordinal)
        require(evidence is not None, 404, "Resource not found")
        assert evidence is not None
        return evidence
