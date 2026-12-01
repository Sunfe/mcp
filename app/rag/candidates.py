from __future__ import annotations

import heapq
import math
import re
import sqlite3
import unicodedata
from collections.abc import Sequence
from typing import Final

from app.rag.models import PAGE_SIZE, SCAN_LIMIT, Hit, ModelSpec, RagError, RetrieveRequest, digest
from app.rag.vectors import decode, normalize

SELECT: Final = "SELECT c.id AS chunk_id,d.id AS document_id,d.title,d.category,c.chunk_index,c.content,d.path AS source_path,c.source_info FROM chunks c JOIN documents d ON d.id=c.document_id"
PARAMETER: Final = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{1,6}\d{0,4}[-.\"']\d{1,6})(?![A-Za-z0-9])")
CHINESE: Final = re.compile(r"[\u3400-\u9fff]+")


def filters(request: RetrieveRequest) -> tuple[str, tuple[str | int, ...]]:
    clauses: list[str] = []
    values: list[str | int] = []
    if request.category is not None:
        clauses.append("d.category=?")
        values.append(request.category)
    if request.document_id is not None:
        clauses.append("d.id=?")
        values.append(request.document_id)
    return (" AND " + " AND ".join(clauses) if clauses else ""), tuple(values)


def hit(row: sqlite3.Row) -> Hit:
    return Hit(chunk_id=row["chunk_id"], document_id=row["document_id"], title=row["title"],
               category=row["category"], chunk_index=row["chunk_index"], content=row["content"],
               source_path=row["source_path"], source_info=row["source_info"] or None,
               content_sha256=digest(row["content"]))


def quoted(terms: Sequence[str], operator: str = " AND ") -> str:
    return operator.join('"' + term.replace('"', '""') + '"' for term in terms)


def lexical(conn: sqlite3.Connection, request: RetrieveRequest, *, trigram: bool) -> tuple[Hit, ...]:
    clause, values = filters(request)
    query = quoted(request.query.split())
    if not query:
        return ()
    rows = conn.execute(SELECT + " JOIN chunks_fts ON chunks_fts.chunk_id=c.id WHERE chunks_fts MATCH ? AND chunks_fts.content=c.content" + clause + " ORDER BY bm25(chunks_fts),c.id LIMIT ?", (query, *values, request.candidate_limit)).fetchall()
    lists = [tuple(hit(row) for row in rows)]
    grams = tuple(dict.fromkeys(part[index:index+3] for part in CHINESE.findall(request.query)
                               for index in range(len(part)-2)))[:64]
    if trigram and grams:
        rows = conn.execute(SELECT + " JOIN rag_lexical ON rag_lexical.rowid=c.id WHERE rag_lexical MATCH ?" + clause + " ORDER BY bm25(rag_lexical),c.id LIMIT ?", (quoted(grams, " OR "), *values, request.candidate_limit)).fetchall()
        lists.append(tuple(hit(row) for row in rows))
    combined = fuse(tuple(lists))
    return tuple(item.model_copy(update={"lexical_score": item.fusion_score, "fusion_score": None}) for item in combined[:request.candidate_limit])


def vector_candidates(conn: sqlite3.Connection, request: RetrieveRequest, spec: ModelSpec,
                      query_vector: Sequence[float]) -> tuple[tuple[Hit, ...], int, int]:
    clause, values = filters(request)
    total = int(conn.execute("SELECT COUNT(*) FROM chunks c JOIN documents d ON d.id=c.document_id WHERE 1=1" + clause, values).fetchone()[0])
    if total > SCAN_LIMIT:
        raise RagError("vector_scan_limit")
    query = normalize(query_vector, spec.dimension)
    cursor = conn.execute("SELECT c.id,c.content,v.content_sha256,v.vector FROM chunks c JOIN documents d ON d.id=c.document_id LEFT JOIN rag_vectors v ON v.chunk_id=c.id AND v.model_key=? WHERE 1=1" + clause, (spec.key, *values))
    best: list[tuple[float, int]] = []
    covered = 0
    while rows := cursor.fetchmany(PAGE_SIZE):
        for row in rows:
            if row[2] != digest(row[1]) or row[3] is None:
                continue
            values_vector = decode(row[3], spec.dimension)
            covered += 1
            score = math.fsum(left * right for left, right in zip(query, values_vector, strict=True))
            entry = (score, -int(row[0]))
            if len(best) < request.candidate_limit:
                heapq.heappush(best, entry)
            elif entry > best[0]:
                heapq.heapreplace(best, entry)
    hits: list[Hit] = []
    for score, negative_id in sorted(best, reverse=True):
        row = conn.execute(SELECT + " WHERE c.id=?", (-negative_id,)).fetchone()
        hits.append(hit(row).model_copy(update={"vector_score": score, "model_key": spec.key}))
    return tuple(hits), total, covered


def fuse(lists: Sequence[Sequence[Hit]]) -> tuple[Hit, ...]:
    candidates: dict[int, Hit] = {}
    scores: dict[int, float] = {}
    for items in lists:
        seen: set[int] = set()
        for rank, item in enumerate(items, 1):
            previous = candidates.get(item.chunk_id, item)
            if previous.content_sha256 != item.content_sha256:
                raise RagError("candidate_version_mismatch")
            if item.chunk_id in seen:
                continue
            seen.add(item.chunk_id)
            candidates[item.chunk_id] = previous.model_copy(update={
                "vector_score": item.vector_score if item.vector_score is not None else previous.vector_score,
                "model_key": item.model_key or previous.model_key,
                "lexical_score": item.lexical_score if item.lexical_score is not None else previous.lexical_score})
            scores[item.chunk_id] = scores.get(item.chunk_id, 0.0) + 1 / (60 + rank)
    return tuple(candidates[chunk_id].model_copy(update={"fusion_score": scores[chunk_id]})
                 for chunk_id in sorted(candidates, key=lambda identity: (-scores[identity], identity)))


def protect_parameters(query: str, items: Sequence[Hit]) -> tuple[Hit, ...]:
    def tokens(text: str) -> set[str]:
        return {re.sub(r"[-.\"']", "-", match.group(1)).upper()
                for match in PARAMETER.finditer(unicodedata.normalize("NFKC", text))}

    required = tokens(query)
    if not required:
        return tuple(items)
    return tuple(sorted(items, key=lambda item: not required.issubset(tokens(item.content))))
