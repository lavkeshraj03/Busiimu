"""Exercise the guard with real Git pushes to a disposable bare repository."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class PushGuardTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="busiimu-hook-test-")
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.local = root / "local"
        self.remote = root / "remote.git"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_TERMINAL_PROMPT="0",
        )
        self.command("init", "--bare", str(self.remote), cwd=root)
        self.command("init", "-b", "main", str(self.local), cwd=root)
        self.command("config", "user.name", "Busiimu test")
        self.command("config", "user.email", "test@example.invalid")
        self.command("config", "commit.gpgsign", "false")
        self.command("remote", "add", "origin", str(self.remote))
        self.commit("baseline")
        self.command("push", "origin", "main")
        self.baseline = self.command("rev-parse", "HEAD").stdout.strip()
        self.command("config", "core.hooksPath", str(ROOT / ".githooks"))

    def command(self, *args, cwd=None, check=True):
        return subprocess.run(
            ["git", *args],
            cwd=cwd or self.local,
            env=self.env,
            capture_output=True,
            text=True,
            check=check,
        )

    def commit(self, value):
        (self.local / "example.txt").write_text(value + "\n")
        self.command("add", "example.txt")
        self.command("commit", "-m", value)

    def assert_main_unchanged(self):
        value = self.command(
            "--git-dir=" + str(self.remote), "rev-parse", "refs/heads/main"
        )
        self.assertEqual(value.stdout.strip(), self.baseline)

    def test_feature_branch_push_succeeds(self):
        self.command("switch", "-c", "feature/example")
        self.commit("feature")
        self.command("push", "origin", "feature/example")
        self.assert_main_unchanged()

    def test_direct_main_push_is_rejected(self):
        self.commit("direct")
        result = self.command("push", "origin", "main", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("direct updates", result.stderr)
        self.assert_main_unchanged()

    def test_forced_main_push_is_rejected(self):
        self.commit("forced")
        result = self.command("push", "--force", "origin", "main", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("direct updates", result.stderr)
        self.assert_main_unchanged()

    def test_main_deletion_is_rejected(self):
        result = self.command("push", "origin", ":main", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("direct updates", result.stderr)
        self.assert_main_unchanged()

    def test_up_to_date_push_is_allowed(self):
        self.command("push", "origin", "main")
        self.assert_main_unchanged()

    def test_installer_is_local_and_idempotent(self):
        self.command("config", "--unset", "core.hooksPath")
        hooks = self.local / ".githooks"
        hooks.mkdir()
        shutil.copy2(ROOT / ".githooks/pre-push", hooks / "pre-push")
        for _ in range(2):
            subprocess.run(
                ["sh", str(ROOT / "scripts/install-git-hooks.sh")],
                cwd=self.local,
                env=self.env,
                check=True,
                capture_output=True,
            )
        self.assertEqual(
            self.command("config", "--local", "--get", "core.hooksPath").stdout.strip(),
            ".githooks",
        )

    def test_installer_preserves_existing_custom_configuration(self):
        self.command("config", "core.hooksPath", ".custom-hooks")
        result = subprocess.run(
            ["sh", str(ROOT / "scripts/install-git-hooks.sh")],
            cwd=self.local,
            env=self.env,
            capture_output=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(
            self.command("config", "--get", "core.hooksPath").stdout.strip(),
            ".custom-hooks",
        )


if __name__ == "__main__":
    unittest.main()
