from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path


class StartupArgumentTests(unittest.TestCase):
    def test_help_and_invalid_modes_exit_before_creating_database(self) -> None:
        project = Path(__file__).resolve().parents[1]
        bash = os.environ.get("OMO_CODEX_GIT_BASH_PATH", "C:/Program Files/Git/bin/bash.exe" if os.name == "nt" else "/bin/bash")
        with tempfile.TemporaryDirectory() as temporary:
            database = Path(temporary) / "must-not-exist.db"
            environment = {**os.environ, "DB_PATH": str(database)}
            for script in ("start.sh", "scripts/reindex.sh"):
                for arguments, expected in ((("--help",), 0), (("wrong-mode",), 2), (("rag", "extra"), 2)):
                    with self.subTest(script=script, arguments=arguments):
                        result = subprocess.run([bash, str(project / script), *arguments], cwd=temporary,
                                                env=environment, capture_output=True, text=True, timeout=30)
                        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                        self.assertNotIn("[SETUP]", result.stdout)
                        self.assertFalse(database.exists())
