from __future__ import annotations

import os
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from app.rag.models import RetrieveRequest
from app.rag.retrieve import retrieve
from app.rag.schema import migrate
from evaluation.f05.qa.continuation_record import EVIDENCE
from evaluation.f05.qa.real_fixture import DOCUMENTS, prepare
from evaluation.f05.qa.support import ROOT, python_command, save_json


class CurrentSourceQA(unittest.TestCase):
    def test_multidirectory_ingest_updates_rag_lexical_and_removes_deselected_sources(self) -> None:
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        directory = Path(tempfile.mkdtemp(prefix="current-sources-", dir=EVIDENCE)) / "fixture"
        fixture = prepare(directory)
        database = Path(fixture["database"])
        environment = {**os.environ, "DB_PATH": str(database), "RAW_DIR": fixture["raw"],
                       "RAW_DIRS_FILE": fixture["directories_file"], "PYTHONDONTWRITEBYTECODE": "1",
                       "RAG_EMBEDDING_MANIFEST": "", "RAG_RERANKER_MANIFEST": ""}

        def ingest(label: str) -> subprocess.CompletedProcess[str]:
            result = subprocess.run(python_command("-m", "app.ingest"), cwd=ROOT, env=environment,
                                    capture_output=True, text=True, encoding="utf-8", timeout=40, check=False)
            (directory / f"{label}.stdout.txt").write_text(result.stdout, encoding="utf-8")
            (directory / f"{label}.stderr.txt").write_text(result.stderr, encoding="utf-8")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result

        ingest("initial")
        expected_paths = {str((directory / document.relative_path).resolve()) for document in DOCUMENTS}
        with closing(sqlite3.connect(database)) as conn:
            actual_paths = {row[0] for row in conn.execute("SELECT path FROM documents")}
            self.assertEqual(actual_paths, expected_paths)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0], len(DOCUMENTS))
            initial_ids = dict(conn.execute("SELECT path,id FROM documents"))
        migrate(database)
        original = retrieve(database, RetrieveRequest(query="P5-35", mode="lexical"))
        self.assertEqual(Path(original.items[0].source_path).name, "p535.txt")
        (directory / "raw/product/p535.txt").write_text("本轮替换内容：ZX-77 是制动回路检查编号，检查端子压紧与接地。", encoding="utf-8")
        Path(fixture["directories_file"]).write_text("product\n", encoding="utf-8")

        ingest("updated")

        expected_remaining = {str((directory / document.relative_path).resolve()) for document in DOCUMENTS
                              if document.relative_path.startswith("raw/")}
        with closing(sqlite3.connect(database)) as conn:
            self.assertEqual({row[0] for row in conn.execute("SELECT path FROM documents")}, expected_remaining)
            self.assertEqual(dict(conn.execute("SELECT path,id FROM documents")),
                             {path: identity for path, identity in initial_ids.items() if path in expected_remaining})
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0], 3)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM chunks_fts").fetchone()[0], 3)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM rag_lexical").fetchone()[0], 3)
            generation = conn.execute("SELECT source_generation FROM rag_state").fetchone()[0]
        replacement = retrieve(database, RetrieveRequest(query="ZX-77", mode="lexical"))
        self.assertEqual([Path(item.source_path).name for item in replacement.items], ["p535.txt"])
        self.assertEqual(retrieve(database, RetrieveRequest(query="编码器", mode="lexical")).items, ())
        self.assertFalse(any(item.chunk_id == original.items[0].chunk_id for item in
                             retrieve(database, RetrieveRequest(query="P5-35", mode="lexical")).items))
        self.assertTrue((directory / "external/service/encoder.txt").is_file())
        save_json(directory / "current-source-evidence.json", {"database": str(database),
                  "initial_paths": sorted(expected_paths), "remaining_paths": sorted(expected_remaining),
                  "generation_after_update": generation, "replacement_chunk_ids": [item.chunk_id for item in replacement.items]})
