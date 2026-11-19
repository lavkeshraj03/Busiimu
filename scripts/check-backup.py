"""Restore only the explicitly disposable integration database and compare persisted state."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def seed_module_witness():
    """Nonsecret SQL fixtures make the disposable restore exercise data, not empty tables."""
    import json
    from uuid import uuid4
    import psycopg
    from busiimu_platform.module_engine.release import release_registry

    registry = release_registry(
        frozenset({"0003_module_engine", "0004_workspace_notes"})
    )
    package = registry.get("workspace_notes", "0.1.0")
    actor, tenant, installation, operation, workspace, session = (
        uuid4() for _ in range(6)
    )
    url = os.environ["MIGRATION_DATABASE_URL"].replace(
        "postgresql+psycopg:", "postgresql:", 1
    )
    with psycopg.connect(url) as connection:
        assert connection.info.dbname == "busiimu_test"
        connection.execute(
            "INSERT INTO identity.users(id,canonical_email,email,password_hash,status) VALUES(%s,%s,%s,'disabled-backup-fixture','disabled')",
            (actor, f"{actor}@example.test", f"{actor}@example.test"),
        )
        connection.execute(
            "INSERT INTO tenancy.organizations(id,display_name,created_by,request_key,request_hash) VALUES(%s,'Disposable backup witness',%s,%s,'test-only')",
            (tenant, actor, str(uuid4())),
        )
        connection.execute(
            "INSERT INTO tenancy.memberships(id,tenant_id,user_id,role) VALUES(%s,%s,%s,'owner')",
            (uuid4(), tenant, actor),
        )
        connection.execute(
            "INSERT INTO module_engine.operations(id,tenant_id,actor_id,session_id,action,target,key,payload_hash,plan_hash,release_fingerprint,plan,status,http_status,result,completed_at) VALUES(%s,%s,%s,%s,'install','workspace_notes',%s,'test-only','test-only',%s,'{}','SUCCEEDED',201,'{}',now())",
            (operation, tenant, actor, session, str(uuid4()), registry.fingerprint),
        )
        connection.execute(
            "INSERT INTO module_engine.installations(id,tenant_id,module_name,version,manifest_digest,package_digest,state,configuration_version,configuration,revision) VALUES(%s,%s,'workspace_notes','0.1.0',%s,%s,'INSTALLED',1,%s,2)",
            (
                installation,
                tenant,
                package.manifest.digest,
                package.digest,
                json.dumps(package.manifest.defaults()),
            ),
        )
        connection.execute(
            "INSERT INTO module_engine.operation_items(tenant_id,operation_id,installation_id,position,desired,intent_revision) VALUES(%s,%s,%s,0,'{}',1)",
            (tenant, operation, installation),
        )
        connection.execute(
            "INSERT INTO module_engine.applied_steps(tenant_id,installation_id,step_id,version,checksum) VALUES(%s,%s,'workspace_notes.setup.v1','0.1.0',%s)",
            (tenant, installation, package.tenant_steps[0].digest()),
        )
        connection.execute(
            "INSERT INTO workspace_notes.workspaces(id,tenant_id,installation_id,created_by) VALUES(%s,%s,%s,%s)",
            (workspace, tenant, installation, actor),
        )
        connection.execute(
            "INSERT INTO workspace_notes.notes(id,tenant_id,workspace_id,title,body,created_by) VALUES(%s,%s,%s,'Backup witness','Disposable nonsecret test data',%s)",
            (uuid4(), tenant, workspace, actor),
        )
        connection.execute(
            "INSERT INTO audit.events(id,tenant_id,actor_id,request_id,action,resource_id,outcome) VALUES(%s,%s,%s,'backup-witness','test.backup.witness',%s,'success')",
            (uuid4(), tenant, actor, str(operation)),
        )


def main():
    if os.environ.get("POSTGRES_DB") != "busiimu_test":
        raise SystemExit("Backup rehearsal is restricted to busiimu_test")
    seed_module_witness()
    container = os.environ.get("PG_CONTAINER")
    pg_bin = Path(
        shutil.which("pg_dump") or "/opt/homebrew/opt/postgresql@18/bin/pg_dump"
    ).parent
    prefix = ["docker", "exec", container] if container else []

    def command(name, *args, capture=False):
        executable = name if container else str(pg_bin / name)
        return subprocess.run(
            [*prefix, executable, "-U", "busiimu_migrator", *args],
            check=True,
            text=True,
            capture_output=capture,
        )

    query = "SELECT (SELECT count(*) FROM platform.foundation), (SELECT count(*) FROM identity.users), (SELECT count(*) FROM tenancy.organizations), (SELECT count(*) FROM tenancy.memberships), (SELECT count(*) FROM audit.events), (SELECT count(*) FROM module_engine.installations), (SELECT count(*) FROM module_engine.operations), (SELECT count(*) FROM module_engine.operation_items), (SELECT count(*) FROM module_engine.applied_steps), (SELECT count(*) FROM workspace_notes.workspaces), (SELECT count(*) FROM workspace_notes.notes), (SELECT count(*) FROM module_engine.dependency_locks)"
    with tempfile.TemporaryDirectory(prefix="busiimu-restore-") as directory:
        dump = (
            "/tmp/busiimu-test-backup.dump"
            if container
            else str(Path(directory) / "backup.dump")
        )
        if not container:
            Path(dump).touch(mode=0o600)
        command("pg_dump", "--format=custom", "--file", dump, "busiimu_test")
        command("createdb", "busiimu_restored")
        try:
            command(
                "pg_restore", "--exit-on-error", "--dbname", "busiimu_restored", dump
            )
            before = command(
                "psql", "--dbname", "busiimu_test", "-Atc", query, capture=True
            ).stdout
            after = command(
                "psql", "--dbname", "busiimu_restored", "-Atc", query, capture=True
            ).stdout
            assert all(int(value) > 0 for value in before.strip().split("|")[:-1]), (
                "Backup witness is missing"
            )
            assert before == after, "Restored domain/audit row counts differ"
            checks = "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname IN ('tenancy','module_engine','workspace_notes') AND c.relkind='r' AND c.relrowsecurity AND c.relforcerowsecurity"
            assert (
                command(
                    "psql", "--dbname", "busiimu_restored", "-Atc", checks, capture=True
                ).stdout.strip()
                == "12"
            )
            print(
                "PASS: disposable backup restored foundation, identities, organizations, memberships, audit, nonempty module/notes witnesses and all 12 FORCE RLS tables."
            )
        finally:
            command("dropdb", "busiimu_restored")
            if container:
                subprocess.run(
                    ["docker", "exec", container, "rm", "-f", dump], check=True
                )


if __name__ == "__main__":
    main()
