"""The destructive fixture helper must reject unselected or real database names before connecting."""

import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class FixtureResetGuardTests(unittest.TestCase):
    def test_refuses_without_explicit_disposable_selection(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/reset-integration-data.py")],
            env={"PATH": os.environ.get("PATH", "")},
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("requires RUN_INTEGRATION", result.stderr)

    def test_refuses_real_database_url_even_with_test_flags(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/reset-integration-data.py")],
            env={
                "PATH": os.environ.get("PATH", ""),
                "RUN_INTEGRATION": "1",
                "POSTGRES_DB": "busiimu_test",
                "MIGRATION_DATABASE_URL": "postgresql+psycopg://localhost/busiimu",
            },
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("requires the disposable migration database", result.stderr)
