from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Sequence
from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from app.config import settings
from app.rag.bootstrap import prepare
from app.rag.models import ModelSpec, RagError, RetrieveRequest
from app.rag.retrieve import retrieve


class FixtureModel:
    def __init__(self, spec: ModelSpec) -> None:
        self.spec = spec

    def embed(self, texts: Sequence[str], *, query: bool = False) -> tuple[tuple[float, ...], ...]:
        return tuple((1.0, 0.0) if "servo" in text else (0.0, 1.0) for text in texts)

    def close(self) -> None:
        pass


class BootstrapTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="rag-startup-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.root = self.base / "documents"
        self.external = self.base / "external docs"
        self.root.mkdir()
        self.external.mkdir()
        self.primary = self.root / "manual.txt"
        self.secondary = self.external / "manual.txt"
        self.primary.write_text("servo motion", encoding="utf-8")
        self.secondary.write_text("camera calibration", encoding="utf-8")
        self.selection = self.base / "directories.txt"
        self.selection.write_text(f"{self.root}\n{self.external}\n", encoding="utf-8")
        self.database = self.base / "knowledge.db"
        self.environment = {
            **os.environ, "RAW_DIR": str(self.root), "RAW_DIRS_FILE": str(self.selection),
            "DB_PATH": str(self.database), "PYTHONUTF8": "1",
            "RAG_EMBEDDING_MANIFEST": "", "RAG_RERANKER_MANIFEST": "",
            "RAG_ENABLED": "0",
        }

    def run_cli(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "app.rag.bootstrap"],
            cwd=Path(__file__).resolve().parents[1], env=self.environment,
            capture_output=True, text=True, encoding="utf-8", timeout=30,
        )

    def test_legacy_cli_preserves_external_directory_selection(self) -> None:
        self.environment["RAG_EMBEDDING_MANIFEST"] = str(self.base / "missing.json")
        result = self.run_cli()

        self.assertEqual(result.returncode, 0, result.stderr)
        with closing(sqlite3.connect(self.database)) as connection:
            self.assertEqual(
                {row[0] for row in connection.execute("SELECT path FROM documents")},
                {str(self.primary), str(self.secondary)},
            )

    def test_invalid_embedding_configuration_stops_before_document_update(self) -> None:
        initial = self.run_cli()
        self.assertEqual(initial.returncode, 0, initial.stderr)
        before = self.database.read_bytes()
        self.primary.write_text("replacement servo maintenance instructions", encoding="utf-8")
        self.environment["RAG_EMBEDDING_MANIFEST"] = str(self.base / "missing.json")
        self.environment["RAG_ENABLED"] = "1"

        result = self.run_cli()

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("rag_embedding_manifest_missing", result.stderr)
        self.assertEqual(self.database.read_bytes(), before)

    def test_missing_default_manifest_stops_before_document_update(self) -> None:
        with patch.dict(os.environ, self.environment), \
             patch("app.config.BASE_DIR", self.base), \
             patch.object(settings, "db_path", str(self.database)), \
             patch.object(settings, "raw_dir", str(self.root)), \
             patch.object(settings, "raw_dirs_file", str(self.selection)), \
             patch.object(settings, "rag_enabled", True):
            with self.assertRaisesRegex(RagError, "rag_embedding_manifest_missing"):
                prepare()
        self.assertFalse(self.database.exists())

    def test_blank_manifest_builds_and_searches_with_bundled_model(self) -> None:
        self.assert_model_builds_and_searches(512)

    @unittest.skipUnless(
        (Path(__file__).resolve().parents[1] / "data/models/bge-base-zh-v1.5.manifest.json").is_file(),
        "Download the base model and generate its local manifest first",
    )
    def test_explicit_manifest_builds_and_searches_with_downloaded_base(self) -> None:
        self.environment["RAG_EMBEDDING_MANIFEST"] = "data/models/bge-base-zh-v1.5.manifest.json"
        self.assert_model_builds_and_searches(768)

    def assert_model_builds_and_searches(self, dimension: int) -> None:
        self.environment["RAG_ENABLED"] = "1"

        result = self.run_cli()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        search = subprocess.run(
            [sys.executable, "-m", "app.rag", "search", "servo motion",
             "--database", str(self.database), "--mode", "vector"],
            cwd=Path(__file__).resolve().parents[1], env=self.environment,
            capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        self.assertEqual(search.returncode, 0, search.stdout + search.stderr)
        response = json.loads(search.stdout)
        self.assertEqual(response["metadata"]["effective_mode"], "vector")
        self.assertEqual(response["metadata"]["reasons"], [])
        self.assertEqual(response["metadata"]["covered_chunks"], 2)
        self.assertEqual(response["items"][0]["source_path"], str(self.primary))
        with closing(sqlite3.connect(self.database)) as connection:
            active_key, spec_json = connection.execute(
                "SELECT model_key, spec_json FROM rag_models "
                "JOIN rag_state ON active_model_key = model_key"
            ).fetchone()
            self.assertEqual(json.loads(spec_json)["dimension"], dimension)
            self.assertEqual(response["metadata"]["model_key"], active_key)
            self.assertEqual(
                connection.execute("SELECT DISTINCT length(vector) FROM rag_vectors").fetchall(),
                [(dimension * 4,)],
            )

    def test_refresh_publishes_new_vectors_and_reuses_unchanged_vectors(self) -> None:
        spec = ModelSpec(name="fixture", revision="fixture", library_version="fixture",
                         directory="", files=(), dimension=2, chunk_signature="fixture")
        manifest = self.base / "embedding.json"
        manifest.write_text(spec.model_dump_json(), encoding="utf-8")
        self.environment["RAG_EMBEDDING_MANIFEST"] = str(manifest)
        model = FixtureModel(spec)
        with patch.dict(os.environ, self.environment), \
             patch.object(settings, "raw_dir", str(self.root)), \
             patch.object(settings, "raw_dirs_file", str(self.selection)), \
             patch.object(settings, "db_path", str(self.database)), \
             patch.object(settings, "rag_enabled", True), \
             patch("app.rag.bootstrap.LocalModel", return_value=model), \
             redirect_stdout(StringIO()):
            first = prepare()
            self.assertIsNotNone(first)
            unchanged = prepare()
            self.assertIsNotNone(unchanged)
            if first is None or unchanged is None:
                self.fail("configured embedding must produce an index")
            self.assertEqual((first.written, unchanged.written), (2, 0))
            self.primary.write_text("servo replacement procedures", encoding="utf-8")
            self.selection.write_text(str(self.root), encoding="utf-8")

            updated = prepare()
            result = retrieve(self.database, RetrieveRequest(query="servo", mode="hybrid"), embedder=model)

        self.assertIsNotNone(updated)
        self.assertEqual(result.metadata.reasons, ())
        self.assertEqual(result.metadata.effective_mode, "hybrid")
        self.assertEqual((result.metadata.total_chunks, result.metadata.covered_chunks), (1, 1))
        self.assertEqual([item.content for item in result.items], ["servo replacement procedures"])
        self.assertEqual(self.secondary.read_text(encoding="utf-8"), "camera calibration")


if __name__ == "__main__":
    unittest.main()
