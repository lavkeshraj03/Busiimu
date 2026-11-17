"""Restore only the explicitly disposable integration database and compare persisted state."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def main():
    if os.environ.get("POSTGRES_DB") != "busiimu_test":
        raise SystemExit("Backup rehearsal is restricted to busiimu_test")
    container = os.environ.get("PG_CONTAINER")
    pg_bin = Path(shutil.which("pg_dump") or "/opt/homebrew/opt/postgresql@18/bin/pg_dump").parent
    prefix = ["docker", "exec", container] if container else []

    def command(name, *args, capture=False):
        executable = name if container else str(pg_bin / name)
        return subprocess.run([*prefix, executable, "-U", "busiimu_migrator", *args],
            check=True, text=True, capture_output=capture)

    query = "SELECT (SELECT count(*) FROM platform.foundation), (SELECT count(*) FROM identity.users), (SELECT count(*) FROM tenancy.organizations), (SELECT count(*) FROM tenancy.memberships), (SELECT count(*) FROM audit.events)"
    with tempfile.TemporaryDirectory(prefix="busiimu-restore-") as directory:
        dump = "/tmp/busiimu-test-backup.dump" if container else str(Path(directory) / "backup.dump")
        if not container:Path(dump).touch(mode=0o600)
        command("pg_dump", "--format=custom", "--file", dump, "busiimu_test")
        command("createdb", "busiimu_restored")
        try:
            command("pg_restore", "--exit-on-error", "--dbname", "busiimu_restored", dump)
            before=command("psql","--dbname","busiimu_test","-Atc",query,capture=True).stdout
            after=command("psql","--dbname","busiimu_restored","-Atc",query,capture=True).stdout
            assert before==after, "Restored domain/audit row counts differ"
            checks="SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='tenancy' AND c.relkind='r' AND c.relrowsecurity AND c.relforcerowsecurity"
            assert command("psql","--dbname","busiimu_restored","-Atc",checks,capture=True).stdout.strip()=="5"
            print("PASS: disposable backup restored foundation, identities, organizations, memberships, audit and FORCE RLS.")
        finally:
            command("dropdb", "busiimu_restored")
            if container:subprocess.run(["docker","exec",container,"rm","-f",dump],check=True)


if __name__ == "__main__":main()
