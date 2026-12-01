from __future__ import annotations

import sqlite3
import tempfile
import unittest
from collections.abc import Sequence
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from app.config import settings
from app.rag.candidates import fuse, protect_parameters
from app.rag.index import activate, build
from app.rag.locking import writer_lock
from app.rag.models import Hit, ModelSpec, RagError, RetrieveRequest, digest
from app.rag.retrieve import retrieve
from app.rag.runtime import search
from app.rag.schema import migrate, verify_schema
from app.rag.vectors import decode, encode


class Oracle:
    def __init__(self, spec: ModelSpec, database: Path | None = None) -> None:
        self.spec = spec
        self.database = database
        self.fail = False
        self.change = False

    def embed(self, texts: Sequence[str], *, query: bool = False) -> tuple[tuple[float, ...], ...]:
        if self.fail:
            raise RagError("oracle_failure")
        if self.change and self.database is not None:
            self.change = False
            with closing(sqlite3.connect(self.database)) as conn, conn:
                conn.execute("UPDATE chunks SET content='changed' WHERE id=1")
        return tuple((1.0, 0.0) if "P5-35" in text or query else (0.0, 1.0) for text in texts)


class RagTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="f05-development-")
        self.addCleanup(temporary.cleanup)
        self.database = Path(temporary.name) / "test.db"
        self.spec = ModelSpec(name="synthetic-oracle", revision="test-only", library_version="none",
                              directory="", files=(), dimension=2, chunk_signature="test-chunks")
        self.oracle = Oracle(self.spec, self.database)
        with closing(sqlite3.connect(self.database)) as conn:
            conn.executescript("CREATE TABLE documents(id INTEGER PRIMARY KEY,title TEXT,path TEXT,category TEXT); CREATE TABLE chunks(id INTEGER PRIMARY KEY,document_id INTEGER,chunk_index INTEGER,content TEXT,source_info TEXT); CREATE VIRTUAL TABLE chunks_fts USING fts5(content,chunk_id UNINDEXED,document_id UNINDEXED);")
            conn.executemany("INSERT INTO documents VALUES(?,?,?,?)", ((1, "manual", "synthetic.txt", "a"), (2, "other", "other.txt", "b")))
            for identity, document, text in ((1, 1, "P5-35 电机过热保护"), (2, 1, "P5-350 电机调速"), (3, 2, "P5-36 电机过热")):
                conn.execute("INSERT INTO chunks VALUES(?,?,0,?,'')", (identity, document, text))
                conn.execute("INSERT INTO chunks_fts VALUES(?,?,?)", (text, identity, document))
            conn.commit()
        migrate(self.database)

    def test_migration_is_idempotent_and_rejects_altered_trigger(self) -> None:
        migrate(self.database)
        with closing(sqlite3.connect(self.database)) as conn, conn:
            verify_schema(conn)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0], 3)
            conn.execute("DROP TRIGGER rag_chunk_delete")
        with self.assertRaisesRegex(RagError, "rag_schema_changed"):
            migrate(self.database)

    def test_failed_batch_is_retryable_without_duplicate_vectors(self) -> None:
        self.oracle.fail = True
        first = build(self.database, self.oracle)
        self.assertEqual((first.written, first.failed, first.missing, first.status), (0, 3, 3, "partial"))
        self.oracle.fail = False
        second = build(self.database, self.oracle)
        third = build(self.database, self.oracle)
        with closing(sqlite3.connect(self.database)) as conn:
            self.assertEqual((second.written, third.written, conn.execute("SELECT COUNT(*) FROM rag_vectors").fetchone()[0], conn.execute("SELECT COUNT(*) FROM rag_failures").fetchone()[0]), (3, 0, 3, 0))

    def test_source_changes_during_inference_are_not_published(self) -> None:
        self.oracle.change = True
        result = build(self.database, self.oracle)
        self.assertEqual((result.stale, result.written, result.missing), (1, 2, 1))
        with self.assertRaisesRegex(RagError, "model_coverage_incomplete"):
            activate(self.database, self.spec.key)

    def test_update_delete_and_model_switch_never_serve_old_content(self) -> None:
        build(self.database, self.oracle)
        activate(self.database, self.spec.key)
        with closing(sqlite3.connect(self.database)) as conn, conn:
            conn.execute("UPDATE chunks SET content='replacement' WHERE id=1")
            conn.execute("DELETE FROM chunks WHERE id=2")
        result = retrieve(self.database, RetrieveRequest(query="P5-35", mode="vector"), embedder=self.oracle)
        self.assertEqual([item.chunk_id for item in result.items], [3])
        self.assertIn("vector_coverage_incomplete", result.metadata.reasons)
        with self.assertRaisesRegex(RagError, "model_coverage_incomplete"):
            activate(self.database, self.spec.key)
        changed = self.spec.model_copy(update={"revision": "second"})
        mismatch = retrieve(self.database, RetrieveRequest(query="P5-35"), embedder=Oracle(changed))
        self.assertEqual(mismatch.metadata.effective_mode, "lexical")
        self.assertIn("embedding_model_unavailable_or_mismatch", mismatch.metadata.reasons)

    def test_content_hash_is_checked_even_with_a_persisted_vector_row(self) -> None:
        build(self.database, self.oracle)
        activate(self.database, self.spec.key)
        with closing(sqlite3.connect(self.database)) as conn, conn:
            conn.execute("UPDATE rag_vectors SET content_sha256=? WHERE chunk_id=1", (digest("stale"),))
        result = retrieve(self.database, RetrieveRequest(query="P5-35", mode="vector"), embedder=self.oracle)
        self.assertEqual({item.chunk_id for item in result.items}, {1, 2, 3})
        self.assertIsNone(next(item for item in result.items if item.chunk_id == 1).vector_score)
        self.assertEqual(result.metadata.covered_chunks, 2)

    def test_filtered_vector_rankings_and_chinese_candidates(self) -> None:
        build(self.database, self.oracle)
        activate(self.database, self.spec.key)
        result = retrieve(self.database, RetrieveRequest(query="P5-35", mode="hybrid", category="a", limit=2), embedder=self.oracle)
        self.assertEqual([item.chunk_id for item in result.items], [1, 2])
        self.assertEqual((result.metadata.total_chunks, result.metadata.covered_chunks), (2, 2))
        chinese = retrieve(self.database, RetrieveRequest(query="如何排查电机过热", mode="lexical"))
        self.assertEqual({item.chunk_id for item in chinese.items}, {1, 3})

    def test_disabled_rag_uses_keywords_even_with_active_vectors(self) -> None:
        build(self.database, self.oracle)
        activate(self.database, self.spec.key)
        with patch.object(settings, "rag_enabled", False), \
             patch("app.rag.runtime.configured_model", side_effect=AssertionError("model loaded in keyword mode")):
            for mode in ("lexical", "vector", "hybrid", "rerank"):
                with self.subTest(mode=mode):
                    result = search(self.database, RetrieveRequest.model_validate({"query": "电机过热", "mode": mode}))
                    self.assertEqual({item.chunk_id for item in result.items}, {1, 3})
                    self.assertEqual(result.metadata.requested_mode, mode)
                    self.assertEqual(result.metadata.effective_mode, "lexical")
                    self.assertEqual("rag_disabled" in result.metadata.reasons, mode != "lexical")
                    self.assertTrue(all(item.vector_score is None for item in result.items))

    def test_rrf_deduplicates_and_parameter_guard_is_not_a_generic_alphanumeric_boost(self) -> None:
        def sample(identity: int, content: str) -> Hit:
            return Hit(chunk_id=identity, document_id=1, title="test", category=None, chunk_index=0,
                       content=content, source_path="fixture", source_info=None, content_sha256=digest(content))
        first, second = sample(1, "P5-35"), sample(2, "P5-350 usb3")
        merged = fuse(((second, first), (first,)))
        self.assertEqual([item.chunk_id for item in merged], [1, 2])
        self.assertAlmostEqual(merged[0].fusion_score, 1/62 + 1/61)
        self.assertEqual(protect_parameters("P5.35", (second, first)), (first, second))
        self.assertEqual(protect_parameters("usb3", (first, second)), (first, second))

    def test_reranker_unavailable_returns_stable_fusion_with_reason(self) -> None:
        build(self.database, self.oracle)
        activate(self.database, self.spec.key)
        hybrid = retrieve(self.database, RetrieveRequest(query="P5-35", mode="hybrid"), embedder=self.oracle)
        rerank = retrieve(self.database, RetrieveRequest(query="P5-35", mode="rerank"), embedder=self.oracle)
        self.assertEqual([item.chunk_id for item in hybrid.items], [item.chunk_id for item in rerank.items])
        self.assertEqual(rerank.metadata.effective_mode, "hybrid")
        self.assertIn("reranker_unavailable", rerank.metadata.reasons)

    def test_invalid_vectors_are_rejected_and_writer_is_bounded(self) -> None:
        for values in ((0.0, 0.0), (float("nan"), 1.0), (1.0,)):
            with self.subTest(values=values), self.assertRaises(RagError):
                encode(values, 2)
        self.assertEqual(decode(encode((3, 4), 2), 2), (0.6000000095367428, 0.7999999928474427))
        with writer_lock(self.database), self.assertRaisesRegex(RagError, "index_writer_busy"):
            build(self.database, self.oracle)

    def test_document_deletion_hides_orphans_without_foreign_keys(self) -> None:
        build(self.database, self.oracle)
        activate(self.database, self.spec.key)
        with closing(sqlite3.connect(self.database)) as conn, conn:
            conn.execute("DELETE FROM documents WHERE id=1")
        result = retrieve(self.database, RetrieveRequest(query="电机过热", mode="hybrid"), embedder=self.oracle)
        self.assertEqual([item.chunk_id for item in result.items], [3])
        self.assertEqual(result.metadata.covered_chunks, 1)
