from __future__ import annotations

import os
import sqlite3
import subprocess
import time
import unittest
from collections.abc import Sequence
from contextlib import closing
from unittest.mock import patch

from app.rag.index import activate, build
from app.rag.models import RagError, RetrieveRequest
from app.rag.retrieve import retrieve
from app.rag.schema import connect, migrate
from tests.retrieval.support import ConstantOracle, ROOT, case_directory, create_database, file_sha, oracle_spec, python_command, save_json


class StorageTests(unittest.TestCase):
    def test_readonly_query_does_not_migrate_legacy_or_create_missing_database(self) -> None:
        directory = case_directory("readonly-legacy")
        database = create_database(directory, migrated=False)
        before = file_sha(database)
        result = retrieve(database, RetrieveRequest(query="P5-35"))
        self.assertEqual(result.items[0].chunk_id, 2)
        self.assertIn("rag_schema_unavailable", result.metadata.reasons)
        self.assertEqual(result.metadata.effective_mode, "lexical")
        self.assertEqual(file_sha(database), before)
        with closing(sqlite3.connect(database)) as conn:
            self.assertEqual(conn.execute("SELECT name FROM sqlite_master WHERE name GLOB 'rag_*'").fetchall(), [])
        absent = directory / "missing.db"
        with self.assertRaises(sqlite3.OperationalError):
            retrieve(absent, RetrieveRequest(query="P5-35"))
        self.assertFalse(absent.exists())

    def test_migration_fault_rolls_back_every_rag_object(self) -> None:
        directory = case_directory("migration-rollback")
        database = create_database(directory, migrated=False)
        connection = connect(database, writable=True)

        def authorizer(operation: int, name: str | None, _table: str | None,
                       _database: str | None, _trigger: str | None) -> int:
            return sqlite3.SQLITE_DENY if operation == sqlite3.SQLITE_CREATE_TRIGGER and name == "rag_chunk_update" else sqlite3.SQLITE_OK

        connection.set_authorizer(authorizer)
        with patch("app.rag.schema.connect", return_value=connection), self.assertRaises(sqlite3.DatabaseError):
            migrate(database)
        with closing(sqlite3.connect(database)) as conn:
            self.assertEqual(conn.execute("SELECT name FROM sqlite_master WHERE name GLOB 'rag_*'").fetchall(), [])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0], 6)
        migrate(database)
        migrate(database)
        with closing(sqlite3.connect(database)) as conn, conn:
            conn.execute("UPDATE rag_state SET schema_version=9")
        with self.assertRaisesRegex(RagError, "rag_schema_incompatible"):
            migrate(database)

    def test_partial_batches_persist_failures_and_only_retry_gaps(self) -> None:
        database = create_database(case_directory("partial-batch"), tuple((index, 1, f"entry {index}") for index in range(1, 36)))
        spec = oracle_spec()

        class BatchOracle:
            def __init__(self) -> None:
                self.spec = spec
                self.sizes: list[int] = []
                self.fail = True

            def embed(self, texts: Sequence[str], *, query: bool = False) -> tuple[tuple[float, ...], ...]:
                self.sizes.append(len(texts))
                if self.fail and "entry 17" in texts:
                    raise RagError("test_batch_fault")
                return tuple((1.0, 0.0) for _text in texts)

        oracle = BatchOracle()
        first = build(database, oracle)
        second = build(database, oracle)
        self.assertEqual((first.written, first.failed, first.missing, first.status), (19, 16, 16, "partial"))
        self.assertEqual((second.written, second.failed), (0, 16))
        with closing(sqlite3.connect(database)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*),MIN(attempts),MAX(attempts) FROM rag_failures").fetchone(), (16, 2, 2))
        oracle.fail = False
        self.assertEqual((build(database, oracle).written, build(database, oracle).written), (16, 0))
        self.assertEqual(oracle.sizes, [16, 16, 3, 16, 16])
        with closing(sqlite3.connect(database)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM rag_vectors").fetchone()[0], 35)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM rag_failures").fetchone()[0], 0)

    def test_real_process_crash_releases_writer_and_resumes_committed_batch(self) -> None:
        directory = case_directory("crash-resume")
        database = create_database(directory, tuple((index, 1, f"entry {index}") for index in range(1, 36)))
        marker = directory / "inference.marker"
        environment = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        with (directory / "child.stdout").open("w") as output, (directory / "child.stderr").open("w") as errors:
            child = subprocess.Popen(python_command("-m", "tests.retrieval.subprocess_worker", "crash", str(database), str(marker)),
                                     cwd=ROOT, env=environment, stdout=output, stderr=errors)
            try:
                deadline = time.monotonic() + 15
                while not marker.exists() and child.poll() is None and time.monotonic() < deadline:
                    time.sleep(.05)
                self.assertTrue(marker.exists(), "child did not reach second inference batch")
                with closing(sqlite3.connect(database)) as conn:
                    self.assertEqual(conn.execute("SELECT COUNT(*) FROM rag_vectors").fetchone()[0], 16)
                with self.assertRaisesRegex(RagError, "index_writer_busy"):
                    build(database, ConstantOracle(oracle_spec()))
            finally:
                marker.with_suffix(".exit-request").touch()
                child.wait(timeout=25)
        result = build(database, ConstantOracle(oracle_spec()))
        self.assertEqual((result.written, result.missing, result.status), (19, 0, "complete"))
        with closing(sqlite3.connect(database)) as conn:
            states = conn.execute("SELECT status,written FROM rag_builds ORDER BY id").fetchall()
        self.assertEqual(states, [("interrupted", 16), ("complete", 19)])
        save_json(directory / "crash-evidence.json", {"pid": child.pid, "exit_code": child.returncode,
                  "actual_interpreter": marker.read_text(encoding="utf-8"), "builds": states})

    def test_delete_and_same_id_replacement_during_inference_never_publish_stale_vector(self) -> None:
        database = create_database(case_directory("source-race"))
        spec = oracle_spec()

        class ChangingOracle:
            def __init__(self) -> None:
                self.spec = spec

            def embed(self, texts: Sequence[str], *, query: bool = False) -> tuple[tuple[float, ...], ...]:
                with closing(sqlite3.connect(database)) as conn, conn:
                    conn.execute("DELETE FROM documents WHERE id=2")
                    conn.execute("DELETE FROM chunks WHERE id=2")
                    conn.execute("INSERT INTO chunks VALUES(2,1,1,'same id new content',NULL)")
                return tuple((1.0, 0.0) for _text in texts)

        result = build(database, ChangingOracle())
        self.assertEqual((result.stale, result.written, result.missing), (4, 2, 1))
        with closing(sqlite3.connect(database)) as conn:
            self.assertEqual([row[0] for row in conn.execute("SELECT chunk_id FROM rag_vectors ORDER BY chunk_id")], [1, 4])
        result = retrieve(database, RetrieveRequest(query="P5-35", mode="lexical"))
        self.assertEqual(result.items, ())
        with self.assertRaisesRegex(RagError, "model_coverage_incomplete"):
            activate(database, spec.key)

    def test_model_switch_refuses_incomplete_and_corrupt_models_and_allows_verified_back(self) -> None:
        database = create_database(case_directory("safe-activate"))
        first = oracle_spec()
        second = oracle_spec(revision="retrieval-oracle-v2", dimension=3)
        build(database, ConstantOracle(first))
        activate(database, first.key)
        build(database, ConstantOracle(second))
        with closing(sqlite3.connect(database)) as conn, conn:
            conn.execute("UPDATE rag_vectors SET vector=x'00000000' WHERE model_key=? AND chunk_id=1", (second.key,))
        with self.assertRaisesRegex(RagError, "model_coverage_incomplete"):
            activate(database, second.key)
        with closing(sqlite3.connect(database)) as conn:
            self.assertEqual(conn.execute("SELECT active_model_key FROM rag_state").fetchone()[0], first.key)
        self.assertEqual(build(database, ConstantOracle(second)).written, 1)
        activate(database, second.key)
        activate(database, first.key)
        restored = database.with_name("restored.db")
        with closing(sqlite3.connect(database)) as source, closing(sqlite3.connect(restored)) as destination:
            source.backup(destination)
        self.assertEqual(retrieve(restored, RetrieveRequest(query="math", mode="vector"),
                         embedder=ConstantOracle(first)).metadata.model_key, first.key)
        for changed in (oracle_spec(revision="other"), oracle_spec(dimension=3), oracle_spec(chunk_signature="other")):
            result = retrieve(database, RetrieveRequest(query="P5-35"), embedder=ConstantOracle(changed))
            self.assertIn("embedding_model_unavailable_or_mismatch", result.metadata.reasons)
