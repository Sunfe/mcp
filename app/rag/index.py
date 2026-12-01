from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from app.rag.models import BATCH_SIZE, BuildResult, Embedder, ModelSpec, RagError, digest
from app.rag.provenance import capture
from app.rag.schema import connect, verify_schema
from app.rag.vectors import decode, encode
from app.rag.locking import writer_lock


def coverage(conn: sqlite3.Connection, spec: ModelSpec) -> tuple[int, int]:
    total = 0
    covered = 0
    cursor = conn.execute("SELECT c.content,v.content_sha256,v.vector FROM chunks c JOIN documents d ON d.id=c.document_id LEFT JOIN rag_vectors v ON v.chunk_id=c.id AND v.model_key=?", (spec.key,))
    while rows := cursor.fetchmany(512):
        for row in rows:
            total += 1
            if row[1] == digest(row[0]) and row[2] is not None:
                try:
                    decode(row[2], spec.dimension)
                    covered += 1
                except RagError:
                    continue
    return total, covered


def activate(path: Path, key: str) -> None:
    with closing(connect(path, writable=True)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        verify_schema(conn)
        row = conn.execute("SELECT spec_json FROM rag_models WHERE model_key=?", (key,)).fetchone()
        if row is None:
            raise RagError("model_not_registered")
        spec = ModelSpec.model_validate_json(row[0])
        total, covered = coverage(conn, spec)
        if spec.key != key or total != covered or spec.kind != "embedding":
            raise RagError("model_coverage_incomplete")
        conn.execute("UPDATE rag_state SET active_model_key=? WHERE id=1", (key,))


def build(path: Path, embedder: Embedder) -> BuildResult:
    with writer_lock(path):
        return _build(path, embedder)


def _build(path: Path, embedder: Embedder) -> BuildResult:
    spec = embedder.spec
    if spec.kind != "embedding":
        raise RagError("embedding_model_required")
    with closing(connect(path, writable=True)) as conn:
        verify_schema(conn)
        with conn:
            conn.execute("UPDATE rag_builds SET status='interrupted' WHERE status='running'")
            conn.execute("INSERT OR REPLACE INTO rag_models(model_key,spec_json) VALUES(?,?)", (spec.key, spec.model_dump_json()))
            generation = conn.execute("SELECT source_generation FROM rag_state WHERE id=1").fetchone()[0]
            provenance = capture(generation).model_dump_json(by_alias=True)
            cursor = conn.execute("INSERT INTO rag_builds(model_key,source_generation,status,provenance_json) VALUES(?,?,'running',?)", (spec.key, generation, provenance))
            build_id = int(cursor.lastrowid or 0)
        written = failed = stale = 0
        after = 0
        try:
            while rows := conn.execute("SELECT c.id,c.content,v.content_sha256,v.vector FROM chunks c JOIN documents d ON d.id=c.document_id LEFT JOIN rag_vectors v ON v.chunk_id=c.id AND v.model_key=? WHERE c.id>? ORDER BY c.id LIMIT ?", (spec.key, after, BATCH_SIZE)).fetchall():
                after = rows[-1][0]
                pending: list[tuple[int, str, str]] = []
                for row in rows:
                    current_hash = digest(row[1])
                    if row[2] == current_hash and row[3] is not None:
                        try:
                            decode(row[3], spec.dimension)
                            continue
                        except RagError:
                            pending.append((row[0], row[1], current_hash))
                            continue
                    pending.append((row[0], row[1], current_hash))
                if not pending:
                    continue
                try:
                    vectors = embedder.embed(tuple(item[1] for item in pending))
                    if len(vectors) != len(pending):
                        raise RagError("embedding_count_mismatch")
                    blobs = tuple(encode(vector, spec.dimension) for vector in vectors)
                except RagError as error:
                    with conn:
                        for chunk_id, _content, content_hash in pending:
                            current = conn.execute("SELECT c.content FROM chunks c JOIN documents d ON d.id=c.document_id WHERE c.id=?", (chunk_id,)).fetchone()
                            if current is None or digest(current[0]) != content_hash:
                                stale += 1
                                continue
                            conn.execute("INSERT INTO rag_failures VALUES(?,?,?,?,1) ON CONFLICT(model_key,chunk_id) DO UPDATE SET content_sha256=excluded.content_sha256,code=excluded.code,attempts=rag_failures.attempts+1", (spec.key, chunk_id, content_hash, error.code))
                        failed += len(pending)
                        conn.execute("UPDATE rag_builds SET failed=?,stale=? WHERE id=?", (failed, stale, build_id))
                    continue
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    for (chunk_id, _content, content_hash), blob in zip(pending, blobs, strict=True):
                        current = conn.execute("SELECT c.content FROM chunks c JOIN documents d ON d.id=c.document_id WHERE c.id=?", (chunk_id,)).fetchone()
                        if current is None or digest(current[0]) != content_hash:
                            stale += 1
                            continue
                        conn.execute("INSERT OR REPLACE INTO rag_vectors VALUES(?,?,?,?)", (spec.key, chunk_id, content_hash, blob))
                        conn.execute("DELETE FROM rag_failures WHERE model_key=? AND chunk_id=?", (spec.key, chunk_id))
                        written += 1
                    conn.execute("UPDATE rag_builds SET written=?,stale=? WHERE id=?", (written, stale, build_id))
            total, covered = coverage(conn, spec)
            missing = total - covered
            status = "complete" if not missing and not stale and not failed else "partial"
            with conn:
                conn.execute("UPDATE rag_builds SET status=? WHERE id=?", (status, build_id))
            return BuildResult(build_id, spec.key, written, failed, stale, missing, status)
        except (sqlite3.Error, OSError, RagError):
            with conn:
                conn.execute("UPDATE rag_builds SET status='failed' WHERE id=?", (build_id,))
            raise
