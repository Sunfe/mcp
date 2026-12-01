from __future__ import annotations

import json
import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch

from app.config import settings
from app.rag.index import activate, build
from app.rag.models import RagError, RetrieveRequest
from app.rag.retrieve import retrieve
from app.rag.schema import connect, migrate
from evaluation.f05.qa.support import ConstantOracle, EVIDENCE, ROOT, case_directory, create_database, file_sha, oracle_spec, save_json


class BuildProvenanceQA(unittest.TestCase):
    def test_actual_build_provenance_survives_reopen_and_sqlite_snapshot(self) -> None:
        directory = case_directory("build-provenance")
        database = create_database(directory)
        spec = oracle_spec(chunk_signature="caller-claims-size1-overlap0")
        source_hashes = {name: file_sha(ROOT / name) for name in
                         ("app/config.py", "app/parsers.py", "app/ingest.py", "app/sources.py")}
        with patch.object(settings, "chunk_size", 947), patch.object(settings, "chunk_overlap", 73):
            first = build(database, ConstantOracle(spec))
        activate(database, spec.key)
        with closing(sqlite3.connect(database)) as conn, conn:
            conn.execute("UPDATE documents SET title='QA changed generation' WHERE id=1")
        with patch.object(settings, "chunk_size", 521), patch.object(settings, "chunk_overlap", 19):
            second = build(database, ConstantOracle(spec))
        self.assertEqual((first.written, second.written, first.status, second.status), (6, 0, "complete", "complete"))
        snapshot = directory / "snapshot.db"
        with closing(sqlite3.connect(database)) as source, closing(sqlite3.connect(snapshot)) as destination:
            source.backup(destination)
        with closing(sqlite3.connect(database)) as conn:
            state = conn.execute("SELECT schema_version,source_generation,active_model_key FROM rag_state").fetchone()
            columns = [row[1] for row in conn.execute("PRAGMA table_info(rag_builds)")]
            if state[0] == 1:
                save_json(EVIDENCE / "provenance-v1-fixture.json", {
                    "database": str(database.relative_to(ROOT)), "sha256": file_sha(database),
                    "snapshot": str(snapshot.relative_to(ROOT)), "state": state,
                    "builds": conn.execute("SELECT * FROM rag_builds ORDER BY id").fetchall(),
                    "vectors": [(row[0], row[1], row[2], row[3].hex()) for row in
                                conn.execute("SELECT * FROM rag_vectors ORDER BY chunk_id")],
                })
            self.assertIn("provenance_json", columns, "actual build runtime provenance is not persisted")
        expected = [(first.build_id, 947, 73, 0), (second.build_id, 521, 19, 1)]
        records = []
        for reopened in (database, snapshot):
            with closing(sqlite3.connect(reopened)) as conn:
                self.assertEqual(conn.execute("SELECT active_model_key FROM rag_state").fetchone()[0], spec.key)
                rows = conn.execute("SELECT id,model_key,source_generation,provenance_json FROM rag_builds ORDER BY id").fetchall()
            self.assertEqual(len(rows), 2)
            for row, (build_id, chunk_size, chunk_overlap, generation) in zip(rows, expected, strict=True):
                self.assertEqual(row[:3], (build_id, spec.key, generation))
                record = json.loads(row[3])
                self.assertEqual(record["chunk_size"], chunk_size)
                self.assertEqual(record["chunk_overlap"], chunk_overlap)
                self.assertEqual(record["sources_sha256"], source_hashes)
                self.assertEqual(record["source_generation"], generation)
                self.assertEqual(record["scope"], "build_runtime")
                self.assertEqual(record["chunk_origin"], "unknown")
            records.append(rows)
        self.assertEqual(records[0], records[1])
        save_json(directory / "provenance-evidence.json", {"database": str(database),
                  "snapshot": str(snapshot), "builds": [json.loads(row[3]) for row in records[0]]})

    def test_known_v1_upgrade_preserves_active_vectors_and_marks_historical_provenance_unknown(self) -> None:
        fixture = json.loads((EVIDENCE / "provenance-v1-fixture.json").read_text(encoding="utf-8"))
        original = ROOT / fixture["database"]
        self.assertEqual(file_sha(original), fixture["sha256"])
        legacy_response = retrieve(original, RetrieveRequest(query="P5-35", mode="hybrid"))
        self.assertEqual(legacy_response.metadata.effective_mode, "lexical")
        self.assertIn("rag_schema_unavailable", legacy_response.metadata.reasons)
        self.assertEqual(file_sha(original), fixture["sha256"])
        directory = case_directory("v1-upgrade")
        database = directory / "upgraded.db"
        with closing(sqlite3.connect(original)) as source, closing(sqlite3.connect(database)) as destination:
            source.backup(destination)
        with closing(sqlite3.connect(database)) as conn:
            old_builds = conn.execute("SELECT * FROM rag_builds ORDER BY id").fetchall()
            old_vectors = conn.execute("SELECT * FROM rag_vectors ORDER BY chunk_id").fetchall()
            old_models = conn.execute("SELECT * FROM rag_models ORDER BY model_key").fetchall()
            old_state = conn.execute("SELECT source_generation,active_model_key FROM rag_state").fetchone()
        migrate(database)
        after_upgrade = file_sha(database)
        migrate(database)
        self.assertEqual(file_sha(database), after_upgrade)
        with closing(sqlite3.connect(database)) as conn:
            self.assertEqual(conn.execute("SELECT schema_version FROM rag_state").fetchone()[0], 2)
            self.assertEqual(conn.execute("SELECT source_generation,active_model_key FROM rag_state").fetchone(), old_state)
            self.assertEqual(conn.execute("SELECT id,model_key,source_generation,status,written,failed,stale FROM rag_builds ORDER BY id").fetchall(), old_builds)
            self.assertEqual(conn.execute("SELECT provenance_json FROM rag_builds ORDER BY id").fetchall(), [(None,), (None,)])
            self.assertEqual(conn.execute("SELECT * FROM rag_vectors ORDER BY chunk_id").fetchall(), old_vectors)
            self.assertEqual(conn.execute("SELECT * FROM rag_models ORDER BY model_key").fetchall(), old_models)
        spec = oracle_spec(chunk_signature="caller-claims-size1-overlap0")
        response = retrieve(database, RetrieveRequest(query="thermal", mode="vector"), embedder=ConstantOracle(spec))
        self.assertEqual(response.metadata.model_key, spec.key)
        self.assertEqual(response.metadata.effective_mode, "vector")
        self.assertTrue(response.items)
        result = build(database, ConstantOracle(spec))
        self.assertEqual((result.written, result.missing, result.status), (0, 0, "complete"))
        with closing(sqlite3.connect(database)) as conn:
            rows = conn.execute("SELECT provenance_json FROM rag_builds ORDER BY id").fetchall()
        self.assertEqual(rows[:2], [(None,), (None,)])
        self.assertEqual(json.loads(rows[2][0])["chunk_origin"], "unknown")
        self.assertEqual(file_sha(original), fixture["sha256"])
        save_json(directory / "upgrade-evidence.json", {"original": str(original), "database": str(database),
                  "old_build_count": len(old_builds), "old_vector_count": len(old_vectors),
                  "new_build_id": result.build_id, "new_provenance": json.loads(rows[2][0])})

    def test_tampered_v1_signature_table_and_trigger_are_refused_without_changes(self) -> None:
        fixture = json.loads((EVIDENCE / "provenance-v1-fixture.json").read_text(encoding="utf-8"))
        original = ROOT / fixture["database"]
        mutations = {
            "signature": "UPDATE rag_state SET schema_signature='unknown-signature'",
            "table": "ALTER TABLE rag_builds ADD COLUMN unexpected TEXT",
            "trigger": "DROP TRIGGER rag_chunk_delete; CREATE TRIGGER rag_chunk_delete AFTER DELETE ON chunks BEGIN SELECT 1; END",
        }
        for label, statement in mutations.items():
            with self.subTest(mutation=label):
                directory = case_directory("tampered-v1-" + label)
                database = directory / "fixture.db"
                with closing(sqlite3.connect(original)) as source, closing(sqlite3.connect(database)) as destination:
                    source.backup(destination)
                with closing(sqlite3.connect(database)) as conn, conn:
                    conn.executescript(statement)
                before = file_sha(database)
                with self.assertRaises(RagError):
                    migrate(database)
                self.assertEqual(file_sha(database), before)
                with closing(sqlite3.connect(database)) as conn:
                    self.assertEqual(conn.execute("SELECT schema_version FROM rag_state").fetchone()[0], 1)
                    self.assertEqual(conn.execute("SELECT COUNT(*) FROM rag_vectors").fetchone()[0], 6)
                save_json(directory / "refusal-evidence.json", {"mutation": label, "sha256_before_and_after": before})
        self.assertEqual(file_sha(original), fixture["sha256"])

    def test_v1_upgrade_failure_rolls_back_added_column_and_state(self) -> None:
        fixture = json.loads((EVIDENCE / "provenance-v1-fixture.json").read_text(encoding="utf-8"))
        original = ROOT / fixture["database"]
        directory = case_directory("v1-upgrade-rollback")
        database = directory / "fixture.db"
        with closing(sqlite3.connect(original)) as source, closing(sqlite3.connect(database)) as destination:
            source.backup(destination)
        before = file_sha(database)
        connection = connect(database, writable=True)

        def authorizer(operation: int, table: str | None, column: str | None,
                       _database: str | None, _trigger: str | None) -> int:
            if operation == sqlite3.SQLITE_UPDATE and table == "rag_state" and column == "schema_version":
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        connection.set_authorizer(authorizer)
        with patch("app.rag.schema.connect", return_value=connection), self.assertRaises(sqlite3.DatabaseError):
            migrate(database)
        self.assertEqual(file_sha(database), before)
        with closing(sqlite3.connect(database)) as conn:
            self.assertNotIn("provenance_json", [row[1] for row in conn.execute("PRAGMA table_info(rag_builds)")])
            self.assertEqual(conn.execute("SELECT schema_version FROM rag_state").fetchone()[0], 1)
        migrate(database)
        with closing(sqlite3.connect(database)) as conn:
            self.assertEqual(conn.execute("SELECT schema_version FROM rag_state").fetchone()[0], 2)
        save_json(directory / "rollback-evidence.json", {"sha256_before_and_after_failure": before,
                  "successful_retry_schema_version": 2})
