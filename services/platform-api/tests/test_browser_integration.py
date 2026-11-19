"""Run the production web build through real API, database, Redis and controlled SMTP."""

import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from email import policy
from email.parser import BytesParser
from pathlib import Path

import pytest
from aiosmtpd.controller import Controller

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[3]
WEB = Path(os.environ.get("BUSIIMU_TEST_WEB", str(ROOT / "apps/web")))
API_PYTHON = (
    Path(os.environ.get("BUSIIMU_TEST_VENV", str(ROOT / "services/platform-api/.venv")))
    / "bin/python"
)


def free_port():
    with socket.socket() as stream:
        stream.bind(("127.0.0.1", 0))
        return stream.getsockname()[1]


class Capture:
    def __init__(self, path):
        self.path = path

    async def handle_DATA(self, server, session, envelope):
        message = BytesParser(policy=policy.default).parsebytes(envelope.content)
        with self.path.open("a") as stream:
            stream.write(
                json.dumps(
                    {
                        "to": message["To"],
                        "subject": message["Subject"],
                        "body": message.get_body(preferencelist=("plain",)).get_content(),
                    }
                )
                + "\n"
            )
        return "250 Captured locally"


def wait_for(url, process):
    for _ in range(900):
        assert process.poll() is None, "Test server stopped; see temporary server log"
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except (OSError, urllib.error.URLError):
            time.sleep(0.1)
    raise AssertionError("Test server readiness timed out")


def test_browser_journey():
    if not os.getenv("RUN_INTEGRATION") or not os.getenv("RUN_BROWSER"):
        pytest.skip("Set RUN_BROWSER=1 after building apps/web and installing a browser")
    assert os.environ["POSTGRES_DB"] == "busiimu_test"
    api_port, web_port, smtp_port = free_port(), free_port(), free_port()
    with tempfile.TemporaryDirectory(prefix="busiimu-browser-") as temporary:
        work = Path(temporary)
        capture_file = work / "mail.jsonl"
        capture_file.touch(mode=0o600)
        smtp = Controller(Capture(capture_file), hostname="127.0.0.1", port=smtp_port)
        smtp.start()
        env = {
            **os.environ,
            "WEB_ORIGIN": f"http://localhost:{web_port}",
            "PLATFORM_API_ORIGIN": f"http://127.0.0.1:{api_port}",
            "SMTP_HOST": "127.0.0.1",
            "SMTP_PORT": str(smtp_port),
            "SMTP_SECURITY": "plain",
            "SMTP_FROM": "Busiimu <noreply@example.com>",
            "BROWSER_BASE_URL": f"http://localhost:{web_port}",
            "TEST_MAIL_FILE": str(capture_file),
            "NEXT_TELEMETRY_DISABLED": "1",
            "MODULE_ENTITLEMENT_POLICY": "development",
        }
        processes = []
        try:
            with (work / "servers.log").open("w") as logs:
                commands = [
                    (
                        [
                            str(API_PYTHON),
                            "-m",
                            "uvicorn",
                            "busiimu_platform.main:create_app",
                            "--factory",
                            "--host",
                            "127.0.0.1",
                            "--port",
                            str(api_port),
                            "--no-access-log",
                        ],
                        ROOT / "services/platform-api",
                    ),
                    (
                        [
                            str(API_PYTHON),
                            "-m",
                            "busiimu_platform.notifications.worker",
                        ],
                        ROOT / "services/platform-api",
                    ),
                    (
                        [
                            shutil.which("node"),
                            "node_modules/next/dist/bin/next",
                            "start",
                            "--hostname",
                            "127.0.0.1",
                            "--port",
                            str(web_port),
                        ],
                        WEB,
                    ),
                ]
                for command, cwd in commands:
                    processes.append(
                        subprocess.Popen(command, cwd=cwd, env=env, stdout=logs, stderr=logs)
                    )
                wait_for(f"http://127.0.0.1:{api_port}/health/ready", processes[0])
                wait_for(f"http://127.0.0.1:{web_port}/login", processes[2])
                result = subprocess.run(
                    [shutil.which("node"), "node_modules/@playwright/test/cli.js", "test"],
                    cwd=WEB,
                    env=env,
                )
                assert result.returncode == 0, "Browser journey failed"
        except BaseException:
            # Application logs omit secrets. Never print private captured email.
            print((work / "servers.log").read_text()[-10000:])
            raise
        finally:
            for process in reversed(processes):
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            smtp.stop()
