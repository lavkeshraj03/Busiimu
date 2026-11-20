"""Verify migrations and real dependency clients using disposable local processes.

Requires PostgreSQL 18 and Redis binaries on PATH. Never touches existing data.
"""

import os
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = ROOT / "services/platform-api"
VENV = Path(os.environ.get("BUSIIMU_TEST_VENV", str(API / ".venv")))


def free_port():
    with socket.socket() as stream:
        stream.bind(("127.0.0.1", 0))
        return stream.getsockname()[1]


def run(args, *, env=None):
    subprocess.run(args, cwd=API, env=env, check=True)


def main():
    pg_bin = Path(
        shutil.which("initdb") or "/opt/homebrew/opt/postgresql@18/bin/initdb"
    ).resolve().parent
    redis = shutil.which("redis-server") or "/opt/homebrew/opt/redis/bin/redis-server"
    if not (pg_bin / "initdb").exists() or not Path(redis).exists():
        raise SystemExit(
            "Install PostgreSQL/Redis or use the Docker/CI integration procedure."
        )
    pg_port, redis_port = free_port(), free_port()
    with tempfile.TemporaryDirectory(prefix="busiimu-integration-") as temporary:
        work = Path(temporary)
        data = work / "postgres"
        env = {
            **os.environ,
            "APP_ENV": "test",
            "PGHOST": "127.0.0.1",
            "PGPORT": str(pg_port),
            "POSTGRES_DB": "busiimu_test",
            "POSTGRES_USER": "busiimu_migrator",
            "RUNTIME_DATABASE_PASSWORD": "disposable-test-only",
            "DATABASE_URL": f"postgresql+psycopg://busiimu_runtime@127.0.0.1:{pg_port}/busiimu_test",
            "MIGRATION_DATABASE_URL": f"postgresql+psycopg://busiimu_migrator@127.0.0.1:{pg_port}/busiimu_test",
            "REDIS_URL": f"redis://127.0.0.1:{redis_port}/0",
            "RUN_INTEGRATION": "1",
            "IDENTITY_DATABASE_PASSWORD": "disposable-identity-only",
            "MAIL_DATABASE_PASSWORD": "disposable-mail-only",
            "EVENT_DATABASE_PASSWORD": "disposable-event-only",
            "EVENT_DATABASE_URL": f"postgresql+psycopg://busiimu_event_runtime@127.0.0.1:{pg_port}/busiimu_test",
            "IDENTITY_DATABASE_URL": f"postgresql+psycopg://busiimu_identity_runtime@127.0.0.1:{pg_port}/busiimu_test",
            "MAIL_DATABASE_URL": f"postgresql+psycopg://busiimu_mail_runtime@127.0.0.1:{pg_port}/busiimu_test",
            "OUTBOX_KEYS": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
            "RATE_KEY": "disposable-test-only-rate-key-32-bytes",

        }
        run(
            [
                str(pg_bin / "initdb"),
                "-D",
                str(data),
                "--auth=trust",
                "--username=busiimu_migrator",
                "--no-locale",
                "--encoding=UTF8",
            ]
        )
        pg_options = f"-h 127.0.0.1 -p {pg_port} -k {temporary} -c shared_buffers=16MB"
        cache = None
        started = False
        try:
            run(
                [
                    str(pg_bin / "pg_ctl"),
                    "-D",
                    str(data),
                    "-l",
                    str(work / "postgres.log"),
                    "-o",
                    pg_options,
                    "-w",
                    "start",
                ]
            )
            started = True
            cache = subprocess.Popen(
                [
                    redis,
                    "--bind",
                    "127.0.0.1",
                    "--port",
                    str(redis_port),
                    "--save",
                    "",
                    "--appendonly",
                    "no",
                    "--dir",
                    temporary,
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            for _ in range(100):
                try:
                    with socket.create_connection(
                        ("127.0.0.1", redis_port), timeout=0.1
                    ):
                        break
                except OSError:
                    time.sleep(0.05)
            else:
                raise RuntimeError("Temporary Redis did not start")
            run(
                [str(pg_bin / "createdb"), "-U", "busiimu_migrator", "busiimu_test"],
                env=env,
            )
            env["PATH"] = str(pg_bin) + os.pathsep + env["PATH"]
            run(
                ["sh", str(ROOT / "infrastructure/postgres/01-runtime-role.sh")],
                env=env,
            )
            alembic = str(VENV / "bin/alembic")
            pytest = str(VENV / "bin/pytest")
            run([alembic, "upgrade", "head"], env=env)
            run([str(VENV / "bin/python"), "-m", "busiimu_platform.provision"], env=env)
            run([alembic, "upgrade", "head"], env=env)
            run([str(VENV / "bin/python"), "-m", "busiimu_platform.provision"], env=env)
            run([pytest, "-m", "integration", "-q"], env=env)
            run([str(VENV / "bin/python"),str(ROOT / "scripts/check-backup.py")],env=env)
            env.pop("RUN_BROWSER", None)
            run(
                [str(pg_bin / "pg_ctl"), "-D", str(data), "-m", "fast", "-w", "restart"]
            )
            run([pytest, "-m", "integration", "-q"], env=env)
            run([str(VENV / "bin/python"), str(ROOT / "scripts/reset-integration-data.py")], env=env)
            run([alembic, "downgrade", "base"], env=env)
            run([alembic, "upgrade", "head"], env=env)
            run([str(VENV / "bin/python"), "-m", "busiimu_platform.provision"], env=env)
            run([pytest, "-m", "integration", "-q"], env=env)
            print(
                "PASS: clean/repeated upgrade, least privilege, real dependency failures, restart persistence and baseline recovery."
            )
        finally:
            if cache is not None:
                cache.terminate()
                cache.wait(timeout=10)
            if started:
                run(
                    [
                        str(pg_bin / "pg_ctl"),
                        "-D",
                        str(data),
                        "-m",
                        "fast",
                        "-w",
                        "stop",
                    ]
                )


if __name__ == "__main__":
    main()
