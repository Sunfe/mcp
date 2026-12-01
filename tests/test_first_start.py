from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class FirstStartTests(unittest.TestCase):
    def test_first_run_creates_local_token_and_preserves_configuration_on_restart(self) -> None:
        project = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            scripts = root / "scripts"
            scripts.mkdir()
            shutil.copyfile(project / "scripts/init_env.py", scripts / "init_env.py")
            shutil.copyfile(project / ".env.example", root / ".env.example")
            command = [sys.executable, str(scripts / "init_env.py")]

            result = subprocess.run(command, cwd=temporary, capture_output=True, text=True, timeout=10)

            self.assertEqual(result.returncode, 0, result.stderr)
            configuration = root / ".env"
            content = configuration.read_text(encoding="utf-8")
            token = next(line.removeprefix("API_TOKEN=") for line in content.splitlines()
                         if line.startswith("API_TOKEN="))
            self.assertGreaterEqual(len(token), 40)
            self.assertNotIn("replace_with_a_random_token", content)
            self.assertNotIn(token, result.stdout + result.stderr)
            saved = configuration.read_bytes() + b"\nRAW_DIR=custom documents\n"
            configuration.write_bytes(saved)
            (root / ".env.example").unlink()

            restart = subprocess.run(command, cwd=temporary, capture_output=True, text=True, timeout=10)

            self.assertEqual(restart.returncode, 0, restart.stderr)
            self.assertEqual(configuration.read_bytes(), saved)
            self.assertEqual(restart.stdout, "")
