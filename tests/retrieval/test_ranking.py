from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import struct
import unittest
from collections.abc import Sequence
from contextlib import closing

from pydantic import ValidationError

from app.rag.candidates import fuse, protect_parameters
from app.rag.index import activate, build
from app.rag.models import Hit, RagError, RetrieveRequest
from app.rag.retrieve import retrieve
from tests.retrieval.support import ConstantOracle, case_directory, create_database, oracle_spec, run_python, save_json


class RankingTests(unittest.TestCase):
    def test_independent_float32_vectors_survive_process_boundary_with_exact_cosine_order(self) -> None:
        directory = case_directory("manual-vectors")
        database = create_database(directory)
        spec = oracle_spec()
        vectors = ((-1., 0.), (0., 1.), (1., 0.), (.6, .8), (1., 0.), (0., -1.))
        with closing(sqlite3.connect(database)) as conn, conn:
            conn.execute("INSERT INTO rag_models VALUES(?,?)", (spec.key, spec.model_dump_json()))
            contents = conn.execute("SELECT id,content FROM chunks ORDER BY id").fetchall()
            for (identity, content), vector in zip(contents, vectors, strict=True):
                conn.execute("INSERT INTO rag_vectors VALUES(?,?,?,?)", (spec.key, identity,
                             hashlib.sha256(content.encode()).hexdigest(), struct.pack("<2f", *vector)))
        activate(database, spec.key)
        manifest = directory / "oracle.json"
        manifest.write_text(spec.model_dump_json(), encoding="utf-8")
        completed = run_python("-m", "tests.retrieval.subprocess_worker", "query", str(database), str(manifest))
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = json.loads(completed.stdout)
        self.assertEqual([item["chunk_id"] for item in result["items"]], [3, 5, 4, 2, 6, 1])
        for item, expected in zip(result["items"], (1, 1, .6, 0, 0, -1), strict=True):
            self.assertAlmostEqual(item["vector_score"], expected, places=6)
        self.assertEqual(result["metadata"]["reasons"], [])
        save_json(directory / "cross-process-result.json", result)

    def test_lexical_punctuation_chinese_short_queries_and_prefiltered_top_one(self) -> None:
        database = create_database(case_directory("lexical-matrix"))
        for query in ("P5-35", "P5.35", 'P5"35', "P5'35"):
            with self.subTest(query=query):
                result = retrieve(database, RetrieveRequest(query=query, mode="lexical"))
                self.assertTrue(result.items)
                self.assertEqual(result.items[0].chunk_id, 2)
                self.assertNotIn(1, [item.chunk_id for item in result.items])
        chinese = retrieve(database, RetrieveRequest(query="如何排查电机过热", mode="lexical"))
        self.assertEqual({item.chunk_id for item in chinese.items}, {2, 3, 4})
        self.assertTrue(retrieve(database, RetrieveRequest(query="电机", mode="lexical")).metadata.short_chinese_query)
        self.assertEqual(retrieve(database, RetrieveRequest(query='" OR * NEAR() - :', mode="lexical")).items, ())
        filtered = retrieve(database, RetrieveRequest(query="P5-35", mode="lexical", document_id=2,
                                                       category="beta", candidate_limit=1, limit=1))
        self.assertEqual([item.chunk_id for item in filtered.items], [3])

    def test_rrf_math_version_rejection_and_parameter_control(self) -> None:
        def sample(identity: int, content: str) -> Hit:
            return Hit(chunk_id=identity, document_id=1, title="test", category=None, chunk_index=0,
                       content=content, source_path="fixture", source_info=None,
                       content_sha256=hashlib.sha256(content.encode()).hexdigest())

        similar, exact, plain = sample(1, "P5-350"), sample(2, "P5.35"), sample(3, "usb3")
        merged = fuse(((similar, exact), (exact, plain)))
        self.assertEqual([item.chunk_id for item in merged], [2, 1, 3])
        self.assertAlmostEqual(merged[0].fusion_score, 1 / 62 + 1 / 61)
        self.assertEqual(protect_parameters("P5-35", (similar, exact)), (exact, similar))
        self.assertEqual(protect_parameters("usb3", (similar, plain)), (similar, plain))
        duplicate = fuse(((similar, similar), (similar,)))
        self.assertEqual(len(duplicate), 1)
        self.assertAlmostEqual(duplicate[0].fusion_score, 2 / 61)
        with self.assertRaisesRegex(RagError, "candidate_version_mismatch"):
            fuse(((exact,), (sample(2, "changed"),)))

    def test_rrf_rejects_conflicting_versions_within_one_source_before_deduplication(self) -> None:
        original = Hit(chunk_id=1, document_id=1, title="test", category=None, chunk_index=0,
                       content="original", source_path="fixture", source_info=None,
                       content_sha256=hashlib.sha256(b"original").hexdigest())
        changed = original.model_copy(update={"content": "changed", "content_sha256": hashlib.sha256(b"changed").hexdigest()})
        with self.assertRaisesRegex(RagError, "candidate_version_mismatch"):
            fuse(((original, changed),))

    def test_rerank_faults_keep_original_order_and_top_twenty_is_bounded(self) -> None:
        database = create_database(case_directory("rerank-matrix"), tuple((index, 1, f"motor {index}") for index in range(1, 31)))
        spec = oracle_spec()
        oracle = ConstantOracle(spec)
        build(database, oracle)
        activate(database, spec.key)
        hybrid = retrieve(database, RetrieveRequest(query="motor", mode="hybrid", limit=20), embedder=oracle)
        original = [item.chunk_id for item in hybrid.items]

        class FaultReranker:
            def __init__(self, behavior: str) -> None:
                self.spec = oracle_spec(kind="reranker", dimension=1)
                self.behavior = behavior
                self.count = 0

            def rerank(self, query: str, texts: Sequence[str]) -> tuple[float, ...]:
                self.count = len(texts)
                if self.behavior == "timeout":
                    raise RagError("model_timeout")
                if self.behavior == "short":
                    return (1.,)
                if self.behavior == "nan":
                    return tuple(math.nan for _text in texts)
                return tuple(float(index) for index, _text in enumerate(texts))

        for behavior in ("timeout", "short", "nan"):
            reranker = FaultReranker(behavior)
            result = retrieve(database, RetrieveRequest(query="motor", mode="rerank", limit=20), embedder=oracle, reranker=reranker)
            self.assertEqual([item.chunk_id for item in result.items], original)
            self.assertEqual(reranker.count, 20)
            self.assertEqual(result.metadata.effective_mode, "hybrid")
            self.assertTrue(result.metadata.reasons)
        reranker = FaultReranker("success")
        result = retrieve(database, RetrieveRequest(query="motor", mode="rerank", limit=20), embedder=oracle, reranker=reranker)
        self.assertEqual([item.chunk_id for item in result.items], list(reversed(original)))
        self.assertEqual(result.metadata.effective_mode, "rerank")

    def test_scan_limit_counts_all_filtered_chunks_before_embedding(self) -> None:
        database = create_database(case_directory("scan-budget"), tuple((index, 1 if index < 50001 else 2, "budget") for index in range(1, 50002)))
        spec = oracle_spec()
        with closing(sqlite3.connect(database)) as conn, conn:
            conn.execute("INSERT INTO rag_models VALUES(?,?)", (spec.key, spec.model_dump_json()))
            conn.execute("UPDATE rag_state SET active_model_key=?", (spec.key,))

        class CountingOracle:
            def __init__(self) -> None:
                self.spec = spec
                self.calls = 0

            def embed(self, texts: Sequence[str], *, query: bool = False) -> tuple[tuple[float, ...], ...]:
                self.calls += 1
                return ((1., 0.),)

        oracle = CountingOracle()
        result = retrieve(database, RetrieveRequest(query="budget", mode="vector", candidate_limit=1), embedder=oracle)
        self.assertIn("vector_scan_limit", result.metadata.reasons)
        self.assertEqual((result.metadata.total_chunks, oracle.calls), (50001, 0))
        with closing(sqlite3.connect(database)) as conn, conn:
            conn.execute("INSERT INTO rag_vectors VALUES(?,?,?,?)", (spec.key, 50000,
                         hashlib.sha256(b"budget").hexdigest(), struct.pack("<2f", 1., 0.)))
        boundary = retrieve(database, RetrieveRequest(query="budget", mode="vector", document_id=1,
                            candidate_limit=1), embedder=oracle)
        self.assertEqual((boundary.metadata.total_chunks, boundary.metadata.covered_chunks, oracle.calls), (50000, 1, 1))
        self.assertNotIn("vector_scan_limit", boundary.metadata.reasons)
        self.assertTrue(any(item.chunk_id == 50000 and item.vector_score == 1. for item in boundary.items))
        filtered = retrieve(database, RetrieveRequest(query="budget", mode="vector", document_id=2), embedder=oracle)
        self.assertEqual((filtered.metadata.total_chunks, oracle.calls), (1, 2))
        self.assertNotIn("vector_scan_limit", filtered.metadata.reasons)

    def test_input_and_output_budgets_keep_full_content_hash(self) -> None:
        content = "budget " + "中" * 4500
        database = create_database(case_directory("io-budget"), tuple((index, 1, content) for index in range(1, 11)))
        result = retrieve(database, RetrieveRequest(query="budget", mode="lexical", limit=20))
        self.assertEqual((len(result.items), sum(len(item.content) for item in result.items)), (4, 16000))
        self.assertTrue(all(item.truncated and len(item.content) == 4000 for item in result.items))
        self.assertTrue(all(item.content_sha256 == hashlib.sha256(content.encode()).hexdigest() and item.source_info is None for item in result.items))
        for invalid in ({"query": "x" * 2001}, {"limit": 0}, {"limit": 21}, {"candidate_limit": 0},
                        {"candidate_limit": 101}, {"subject": "other"}, {"domain": "other"}):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                RetrieveRequest.model_validate({"query": "ok", **invalid})
