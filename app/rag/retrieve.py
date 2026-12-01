from __future__ import annotations

import math
import sqlite3
from contextlib import closing
from pathlib import Path
from time import perf_counter
from typing import assert_never

from pydantic import ValidationError

from app.rag.candidates import CHINESE, filters, fuse, lexical, protect_parameters, vector_candidates
from app.rag.models import OUTPUT_CHARS, PASSAGE_CHARS, RERANK_LIMIT, SCAN_LIMIT, Embedder, Hit, Metadata, ModelSpec, RagError, Reranker, Retrieval, RetrieveRequest
from app.rag.schema import connect, verify_schema


def retrieve(path: Path, request: RetrieveRequest, *, embedder: Embedder | None = None,
             reranker: Reranker | None = None) -> Retrieval:
    started = perf_counter()
    reasons: list[str] = []
    timings: dict[str, float] = {}
    model_key: str | None = None
    reranker_key: str | None = None
    generation: int | None = None
    total = covered = 0
    effective = request.mode
    with closing(connect(path)) as conn:
        conn.execute("BEGIN")
        clause, values = filters(request)
        total = int(conn.execute("SELECT COUNT(*) FROM chunks c JOIN documents d ON d.id=c.document_id WHERE 1=1" + clause, values).fetchone()[0])
        try:
            verify_schema(conn)
            schema_ready = True
            state = conn.execute("SELECT active_model_key,source_generation FROM rag_state WHERE id=1").fetchone()
            model_key, generation = state[0], state[1]
        except (sqlite3.Error, RagError):
            schema_ready = False
            reasons.append("rag_schema_unavailable")
        lexical_started = perf_counter()
        words = lexical(conn, request, trigram=schema_ready) if request.query.strip() else ()
        timings["lexical"] = (perf_counter() - lexical_started) * 1000
        vectors: tuple[Hit, ...] = ()
        if request.mode != "lexical" and request.query.strip():
            vector_started = perf_counter()
            try:
                if not schema_ready or model_key is None:
                    raise RagError("active_model_missing")
                row = conn.execute("SELECT spec_json FROM rag_models WHERE model_key=?", (model_key,)).fetchone()
                if row is None:
                    raise RagError("active_model_missing")
                spec = ModelSpec.model_validate_json(row[0])
                if spec.key != model_key or embedder is None or embedder.spec.key != model_key:
                    raise RagError("embedding_model_unavailable_or_mismatch")
                clause, values = filters(request)
                total = conn.execute("SELECT COUNT(*) FROM chunks c JOIN documents d ON d.id=c.document_id WHERE 1=1" + clause, values).fetchone()[0]
                if total > SCAN_LIMIT:
                    raise RagError("vector_scan_limit")
                encoded = embedder.embed((request.query,), query=True)
                if len(encoded) != 1:
                    raise RagError("embedding_count_mismatch")
                vectors, total, covered = vector_candidates(conn, request, spec, encoded[0])
                if total != covered:
                    reasons.append("vector_coverage_incomplete")
            except (RagError, ValidationError, sqlite3.Error) as error:
                reasons.append(error.code if isinstance(error, RagError) else "vector_index_invalid")
            timings["vector"] = (perf_counter() - vector_started) * 1000
        match request.mode:
            case "lexical":
                ordered = words
            case "vector":
                ordered = vectors
                if reasons:
                    ordered = fuse((vectors, words))
                    effective = "hybrid" if vectors else "lexical"
            case "hybrid" | "rerank":
                ordered = fuse((words, vectors))
                if not vectors and request.query.strip():
                    effective = "lexical"
            case unreachable:
                assert_never(unreachable)
        ordered = protect_parameters(request.query, ordered)
        candidate_ids = tuple(item.chunk_id for item in ordered)
        if request.mode == "rerank" and ordered:
            rerank_started = perf_counter()
            base = ordered
            try:
                if reranker is None:
                    raise RagError("reranker_unavailable")
                top = base[:RERANK_LIMIT]
                scores = reranker.rerank(request.query, tuple(item.content[:PASSAGE_CHARS] for item in top))
                if len(scores) != len(top) or any(not math.isfinite(score) for score in scores):
                    raise RagError("reranker_output_invalid")
                reranked = tuple(item.model_copy(update={"rerank_score": score}) for item, score in zip(top, scores, strict=True))
                ordered = protect_parameters(request.query, sorted(reranked, key=lambda item: (-float(item.rerank_score or 0), item.chunk_id))) + base[RERANK_LIMIT:]
                reranker_key = reranker.spec.key
                if vectors and not reasons:
                    effective = "rerank"
            except RagError as error:
                ordered = base
                reasons.append(error.code)
                effective = "hybrid" if vectors else "lexical"
            timings["rerank"] = (perf_counter() - rerank_started) * 1000
    budget = OUTPUT_CHARS
    result: list[Hit] = []
    for item in ordered[:request.limit]:
        allowance = min(budget, PASSAGE_CHARS)
        if allowance <= 0:
            break
        content = item.content[:allowance]
        result.append(item.model_copy(update={"content": content, "truncated": len(content) < len(item.content)}))
        budget -= len(content)
    timings["total"] = (perf_counter() - started) * 1000
    return Retrieval(query=request.query, items=tuple(result), metadata=Metadata(
        requested_mode=request.mode, effective_mode=effective, reasons=tuple(dict.fromkeys(reasons)),
        model_key=model_key, reranker_key=reranker_key, total_chunks=total, covered_chunks=covered,
        source_generation=generation, timings_ms=timings, candidate_ids=candidate_ids,
        short_chinese_query=any(len(part) < 3 for part in CHINESE.findall(request.query))))
