from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Final

from app.rag.models import RagError, digest

SCHEMA_VERSION: Final = 2
BUILDS_V1: Final = "CREATE TABLE rag_builds (id INTEGER PRIMARY KEY AUTOINCREMENT, model_key TEXT NOT NULL, source_generation INTEGER NOT NULL, status TEXT NOT NULL, written INTEGER NOT NULL DEFAULT 0, failed INTEGER NOT NULL DEFAULT 0, stale INTEGER NOT NULL DEFAULT 0)"
TABLES_V1: Final = (
    "CREATE TABLE rag_models (model_key TEXT PRIMARY KEY, spec_json TEXT NOT NULL)",
    "CREATE TABLE rag_vectors (model_key TEXT NOT NULL, chunk_id INTEGER NOT NULL, content_sha256 TEXT NOT NULL, vector BLOB NOT NULL, PRIMARY KEY(model_key,chunk_id))",
    "CREATE TABLE rag_failures (model_key TEXT NOT NULL, chunk_id INTEGER NOT NULL, content_sha256 TEXT NOT NULL, code TEXT NOT NULL, attempts INTEGER NOT NULL, PRIMARY KEY(model_key,chunk_id))",
    BUILDS_V1,
    "CREATE TABLE rag_state (id INTEGER PRIMARY KEY CHECK(id=1), schema_version INTEGER NOT NULL, schema_signature TEXT NOT NULL, active_model_key TEXT, source_generation INTEGER NOT NULL DEFAULT 0)",
    "CREATE VIRTUAL TABLE rag_lexical USING fts5(content, tokenize='trigram')",
)
TABLES: Final = tuple(BUILDS_V1[:-1] + ", provenance_json TEXT)" if statement == BUILDS_V1 else statement
                      for statement in TABLES_V1)
TRIGGERS: Final = (
    "CREATE TRIGGER rag_chunk_insert AFTER INSERT ON chunks BEGIN INSERT INTO rag_lexical(rowid,content) VALUES(new.id,new.content); UPDATE rag_state SET source_generation=source_generation+1; END",
    "CREATE TRIGGER rag_chunk_delete AFTER DELETE ON chunks BEGIN DELETE FROM rag_vectors WHERE chunk_id=old.id; DELETE FROM rag_failures WHERE chunk_id=old.id; DELETE FROM rag_lexical WHERE rowid=old.id; UPDATE rag_state SET source_generation=source_generation+1; END",
    "CREATE TRIGGER rag_chunk_update AFTER UPDATE ON chunks BEGIN DELETE FROM rag_vectors WHERE chunk_id=old.id; DELETE FROM rag_failures WHERE chunk_id=old.id; DELETE FROM rag_lexical WHERE rowid=old.id; INSERT INTO rag_lexical(rowid,content) VALUES(new.id,new.content); UPDATE rag_state SET source_generation=source_generation+1; END",
    "CREATE TRIGGER rag_document_delete AFTER DELETE ON documents BEGIN DELETE FROM rag_vectors WHERE chunk_id IN (SELECT id FROM chunks WHERE document_id=old.id); DELETE FROM rag_failures WHERE chunk_id IN (SELECT id FROM chunks WHERE document_id=old.id); DELETE FROM rag_lexical WHERE rowid IN (SELECT id FROM chunks WHERE document_id=old.id); UPDATE rag_state SET source_generation=source_generation+1; END",
    "CREATE TRIGGER rag_document_update AFTER UPDATE ON documents BEGIN UPDATE rag_state SET source_generation=source_generation+1; END",
)
SIGNATURE: Final = digest("\n".join(TABLES + TRIGGERS))
SIGNATURE_V1: Final = digest("\n".join(TABLES_V1 + TRIGGERS))


def connect(path: Path, *, writable: bool = False) -> sqlite3.Connection:
    mode = "rw" if writable else "ro"
    conn = sqlite3.connect(path.resolve().as_uri() + f"?mode={mode}", uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    if not writable:
        conn.execute("PRAGMA query_only=ON")
    return conn


def verify_schema(conn: sqlite3.Connection) -> None:
    _verify(conn, SCHEMA_VERSION, SIGNATURE, TABLES)


def _verify(conn: sqlite3.Connection, version: int, signature: str, tables: tuple[str, ...]) -> None:
    state = conn.execute("SELECT schema_version,schema_signature FROM rag_state WHERE id=1").fetchone()
    if state is None or state[0] != version or state[1] != signature:
        raise RagError("rag_schema_incompatible")
    for statement in tables + TRIGGERS:
        name = statement.split()[2 if statement.startswith("CREATE TABLE") or statement.startswith("CREATE TRIGGER") else 3]
        row = conn.execute("SELECT sql FROM sqlite_master WHERE name=?", (name,)).fetchone()
        if row is None or row[0] != statement:
            raise RagError("rag_schema_changed")


def migrate(path: Path) -> None:
    with closing(connect(path, writable=True)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        for table, required in (("documents", {"id", "title", "path", "category"}),
                                ("chunks", {"id", "document_id", "chunk_index", "content", "source_info"})):
            actual = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
            if not required.issubset(actual):
                raise RagError("legacy_schema_incompatible")
        existing = conn.execute("SELECT name FROM sqlite_master WHERE name GLOB 'rag_*'").fetchall()
        if existing:
            state = conn.execute("SELECT schema_version FROM rag_state WHERE id=1").fetchone()
            if state is not None and state[0] == 1:
                _verify(conn, 1, SIGNATURE_V1, TABLES_V1)
                conn.execute("ALTER TABLE rag_builds ADD COLUMN provenance_json TEXT")
                conn.execute("UPDATE rag_state SET schema_version=?,schema_signature=? WHERE id=1",
                             (SCHEMA_VERSION, SIGNATURE))
            verify_schema(conn)
            return
        for statement in TABLES + TRIGGERS:
            conn.execute(statement)
        conn.execute("INSERT INTO rag_state(id,schema_version,schema_signature) VALUES(1,?,?)", (SCHEMA_VERSION, SIGNATURE))
        conn.execute("INSERT INTO rag_lexical(rowid,content) SELECT c.id,c.content FROM chunks c JOIN documents d ON d.id=c.document_id")
