import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from app.config import settings
from app.ingest import run_ingest


class DirectorySelectionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(
            prefix="mcp-ingest-test-", dir=Path(__file__).resolve().parents[1]
        )
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root = self.base / "hub_docs"
        self.manifest = self.base / "directories.txt"
        self.database = self.base / "knowledge.db"
        self.selection = str(self.manifest)
        self.documents = {
            self.root / "a" / "manual.txt": "alpha servo settings",
            self.root / "a" / "nested" / "deep.TXT": "nested calibration",
            self.root / "b" / "manual.txt": "beta maintenance",
            self.root / "private" / "secret.txt": "private material",
            self.base / "other docs" / "external.txt": "external reference",
        }
        for path, content in self.documents.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")

    def run_cli(self, full: bool = False) -> subprocess.CompletedProcess[str]:
        command = [sys.executable, "-m", "app.ingest"]
        if full:
            command = [sys.executable, "-c", "from app.ingest import run_ingest; run_ingest(full=True)"]
        return subprocess.run(
            command,
            cwd=Path(__file__).resolve().parents[1],
            env={**os.environ, "RAW_DIR": str(self.root), "RAW_DIRS_FILE": self.selection,
                 "DB_PATH": str(self.database), "PYTHONUTF8": "1"},
            capture_output=True, text=True, encoding="utf-8", timeout=30,
        )

    def indexed_paths(self) -> set[str]:
        with closing(sqlite3.connect(self.database)) as conn:
            return {row[0] for row in conn.execute("SELECT path FROM documents")}

    def test_cli_indexes_only_selected_directories_without_copying(self):
        external = self.base / "other docs"
        self.selection = os.path.relpath(self.manifest, Path(__file__).resolve().parents[1])
        self.manifest.write_text(
            f"\ufeff# selected folders\n\n a \na/nested\na\nb\n{external}\n", encoding="utf-8"
        )

        result = self.run_cli()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        expected = {str(path) for path in self.documents if path.parent.name != "private"}
        self.assertEqual(self.indexed_paths(), expected)
        self.assertIn("ingested=4 unchanged=0", result.stdout)
        self.assertEqual(
            {path: path.read_text(encoding="utf-8") for path in self.base.rglob("*")
             if path.suffix.lower() == ".txt" and path != self.manifest}, self.documents
        )
        with closing(sqlite3.connect(self.database)) as conn:
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM chunks_fts WHERE chunks_fts MATCH 'beta'"
            ).fetchone()[0], 1)
            self.assertEqual(conn.execute(
                "SELECT category FROM documents WHERE path = ?",
                (str(self.root / "a" / "nested" / "deep.TXT"),),
            ).fetchone()[0], "a")

    def test_reindex_updates_content_and_removes_deselected_documents(self):
        self.manifest.write_text("a\nb\n", encoding="utf-8")
        initial = self.run_cli()
        self.assertEqual(initial.returncode, 0, initial.stderr)
        self.manifest.write_text("a\n", encoding="utf-8")
        (self.root / "a" / "manual.txt").write_text("replacement troubleshooting guide", encoding="utf-8")
        (self.root / "a" / "nested" / "deep.TXT").unlink()

        result = self.run_cli()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.indexed_paths(), {str(self.root / "a" / "manual.txt")})
        with closing(sqlite3.connect(self.database)) as conn:
            self.assertEqual(conn.execute("SELECT content FROM chunks").fetchall(),
                             [("replacement troubleshooting guide",)])
            self.assertEqual(conn.execute("SELECT content FROM chunks_fts").fetchall(),
                             [("replacement troubleshooting guide",)])
        self.assertTrue((self.root / "b" / "manual.txt").is_file())

    def test_repeated_ingestion_preserves_document_ids(self):
        self.manifest.write_text("a\nb\n", encoding="utf-8")
        initial = self.run_cli()
        self.assertEqual(initial.returncode, 0, initial.stderr)
        with closing(sqlite3.connect(self.database)) as conn:
            before = conn.execute("SELECT id, path FROM documents ORDER BY id").fetchall()

        result = self.run_cli()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ingested=0 unchanged=3", result.stdout)
        with closing(sqlite3.connect(self.database)) as conn:
            self.assertEqual(conn.execute("SELECT id, path FROM documents ORDER BY id").fetchall(), before)

    def test_unset_manifest_keeps_legacy_recursive_indexing(self):
        self.selection = ""

        result = self.run_cli()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.indexed_paths(),
                         {str(path) for path in self.documents if path.is_relative_to(self.root)})

    def test_invalid_selection_preserves_database_even_for_full_reindex(self):
        self.manifest.write_text("a\nb\n", encoding="utf-8")
        initial = self.run_cli()
        self.assertEqual(initial.returncode, 0, initial.stderr)
        before = self.database.read_bytes()
        cases = (b"", b"# no folders\n", b"a\nmissing\n", b"a/manual.txt\n", b"\xff", None)
        for content in cases:
            for full in (False, True):
                with self.subTest(content=content, full=full):
                    if content is None:
                        self.manifest.unlink(missing_ok=True)
                    else:
                        self.manifest.write_bytes(content)

                    result = self.run_cli(full=full)

                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(self.database.read_bytes(), before)

    def test_scan_permission_failure_preserves_existing_index(self):
        self.manifest.write_text("a\nb\n", encoding="utf-8")
        initial = self.run_cli()
        self.assertEqual(initial.returncode, 0, initial.stderr)
        before = self.database.read_bytes()
        scan_directory = os.scandir
        blocked = self.root / "b"

        def scan_with_denied_directory(path: Path):
            if path == blocked:
                raise PermissionError(13, "Permission denied", str(path))
            return scan_directory(path)

        with patch.object(settings, "raw_dir", str(self.root)), \
             patch.object(settings, "raw_dirs_file", str(self.manifest)), \
             patch.object(settings, "db_path", str(self.database)), \
             patch("app.sources.os.scandir", side_effect=scan_with_denied_directory):
            with self.assertRaises(PermissionError):
                run_ingest(full=True)

        self.assertEqual(self.database.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
