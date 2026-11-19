"""Official 0.1.0 tenant DML; business HTTP adapters arrive in Phase 3C."""

from importlib.resources import files
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text

from busiimu_platform.module_engine.manifest import canonical
from busiimu_platform.module_engine.registry import CompiledHandler, Registration
from busiimu_platform.security import require
from busiimu_platform.tenancy.service import Scope


async def setup(scope: Scope, installation_id: UUID, configuration: dict[str, Any]) -> None:
    await scope.connection.execute(
        text("""INSERT INTO workspace_notes.workspaces
        (id,tenant_id,installation_id,created_by) VALUES(:id,:tenant,:installation,:actor)
        ON CONFLICT(tenant_id) DO NOTHING"""),
        {
            "id": uuid4(),
            "tenant": scope.tenant_id,
            "installation": installation_id,
            "actor": scope.principal.user_id,
        },
    )
    actual: UUID = (
        await scope.connection.execute(
            text("SELECT installation_id FROM workspace_notes.workspaces WHERE tenant_id=:tenant"),
            {"tenant": scope.tenant_id},
        )
    ).scalar_one()
    require(actual == installation_id, 409, "Workspace installation mismatch")


async def activation(scope: Scope, installation_id: UUID, configuration: dict[str, Any]) -> bool:
    return bool(
        (
            await scope.connection.execute(
                text(
                    "SELECT 1 FROM workspace_notes.workspaces "
                    "WHERE tenant_id=:tenant AND installation_id=:id"
                ),
                {"tenant": scope.tenant_id, "id": installation_id},
            )
        ).scalar()
    )


async def access(scope: Scope, write: bool, entitlement: bool) -> dict[str, Any]:
    require(entitlement, 404, "Resource not found")
    row = (
        (
            await scope.connection.execute(
                text("""SELECT * FROM module_engine.installations
        WHERE tenant_id=:tenant AND module_name='workspace_notes' AND state='ACTIVE'"""),
                {"tenant": scope.tenant_id},
            )
        )
        .mappings()
        .first()
    )
    require(row, 404, "Resource not found")
    assert row is not None
    # This version has no dependencies. Bind data access to this exact deployed adapter.
    from busiimu_platform.module_engine.release import release_registry

    package = release_registry(frozenset({"0003_module_engine", "0004_workspace_notes"})).get(
        "workspace_notes", "0.1.0"
    )
    require(
        row["version"] == "0.1.0"
        and row["package_digest"] == package.digest
        and row["manifest_digest"] == package.manifest.digest,
        404,
        "Resource not found",
    )
    require(not write or scope.role in {"owner", "admin"})
    package.manifest.validate_configuration(row["configuration"])
    return dict(row["configuration"])


async def list_notes(scope: Scope, entitlement: bool) -> list[dict[str, Any]]:
    await access(scope, False, entitlement)
    return [
        dict(row)
        for row in (
            await scope.connection.execute(
                text("""SELECT id,title,body,created_at FROM workspace_notes.notes
        WHERE tenant_id=:tenant ORDER BY created_at DESC,id DESC LIMIT 100"""),
                {"tenant": scope.tenant_id},
            )
        ).mappings()
    ]


async def create_note(scope: Scope, entitlement: bool, title: str, body: str) -> UUID:
    configuration = await access(scope, True, entitlement)
    require(
        1 <= len(title) <= 120 and len(body) <= configuration["maximum_body_length"],
        422,
        "Invalid note",
    )
    identifier = uuid4()
    await scope.connection.execute(
        text("""INSERT INTO workspace_notes.notes
        (id,tenant_id,workspace_id,title,body,created_by)
        SELECT :id,:tenant,id,:title,:body,:actor FROM workspace_notes.workspaces
        WHERE tenant_id=:tenant"""),
        {
            "id": identifier,
            "tenant": scope.tenant_id,
            "title": title,
            "body": body,
            "actor": scope.principal.user_id,
        },
    )
    return identifier


def registration() -> Registration:
    package = files("busiimu_platform.workspace_notes")
    manifest = package.joinpath("manifest.json").read_bytes()
    return Registration(
        manifest=manifest,
        package_artifact=canonical(
            {"manifest": manifest.decode(), "handlers": package.joinpath("package.py").read_text()}
        ),
        capabilities=(
            CompiledHandler("workspace_notes.notes.list", list_notes),
            CompiledHandler("workspace_notes.notes.create", create_note),
        ),
        tenant_steps=(CompiledHandler("workspace_notes.setup.v1", setup),),
        activation=CompiledHandler("workspace_notes.activation.check", activation),
        routes=frozenset(),
    )
