from __future__ import annotations

import importlib.metadata
import math
import sqlite3
import tracemalloc
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from time import perf_counter
from typing import Annotated, Final

from pydantic import Field, ValidationError

from app.rag.inference import LocalModel
from app.rag.models import Frozen, Mode, RagError, Retrieval, RetrieveRequest
from app.rag.retrieve import retrieve
from evaluation.artifacts import provenance, sha256
from evaluation.benchmark import Request, first_submissions
from evaluation.database import describe_database, readonly_connection, snapshot_database
from evaluation.metrics import score
from evaluation.models import EvaluationError, Query, QuerySet, Ranking, Split
from evaluation.resources import process_peak
from evaluation.retrieval.reports import Ablation, ModeReport, Performance, Trial

ROOT: Final = Path(__file__).resolve().parents[2]
MODES: Final[tuple[Mode, ...]] = ("lexical", "vector", "hybrid", "rerank")


class Options(Frozen):
    split: Split = "dev"
    k: Annotated[int, Field(ge=1, le=20)] = 5
    candidates: Annotated[int, Field(ge=1, le=100)] = 40
    repeats: Annotated[int, Field(ge=1, le=1000)] = 3
    warmup: Annotated[int, Field(ge=0, le=100)] = 1
    concurrency: Annotated[int, Field(ge=1, le=4)] = 1


def execute(path: Path, query: Query, dataset: QuerySet, mode: Mode, options: Options,
            index: int, query_count: int, embedder: LocalModel | None,
            reranker: LocalModel | None) -> Trial:
    started = perf_counter()
    result: Retrieval | None = None
    try:
        result = retrieve(path, RetrieveRequest(query=query.query, mode=mode, limit=options.k,
                          candidate_limit=options.candidates), embedder=embedder, reranker=reranker)
        ranking = Ranking(query_id=query.query_id, corpus_id=dataset.corpus_id,
                          query_set_sha256=dataset.sha256, ranked_chunk_ids=tuple(item.chunk_id for item in result.items), status="ok")
    except (RagError, OSError, sqlite3.Error, ValidationError) as error:
        ranking = Ranking(query_id=query.query_id, corpus_id=dataset.corpus_id,
                          query_set_sha256=dataset.sha256, ranked_chunk_ids=(), status="error", error_kind=type(error).__name__)
    sample = Request(submission_index=index, repeat_index=index // query_count,
                     result=ranking, latency_ms=(perf_counter()-started)*1000)
    return Trial(sample=sample, retrieval=result)


def run_mode(path: Path, dataset: QuerySet, mode: Mode, options: Options,
             embedder: LocalModel | None, reranker: LocalModel | None) -> ModeReport:
    queries = dataset.selected(options.split)

    def invoke(job: tuple[int, Query]) -> Trial:
        index, query = job
        return execute(path, query, dataset, mode, options, index, len(queries), embedder, reranker)

    warmup = tuple(invoke((index, queries[index % len(queries)])) for index in range(options.warmup))
    tracemalloc.start()
    try:
        started = perf_counter()
        with ThreadPoolExecutor(max_workers=options.concurrency) as pool:
            trials = tuple(pool.map(invoke, enumerate(queries * options.repeats)))
        elapsed = perf_counter() - started
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    first = first_submissions(tuple(trial.sample for trial in trials))
    success = sorted(trial.sample.latency_ms for trial in trials if trial.sample.result.status == "ok")
    degraded = [trial for trial in trials if trial.retrieval is not None and
                (trial.retrieval.metadata.effective_mode != mode or trial.retrieval.metadata.reasons)]
    candidate_rankings = tuple(Ranking(query_id=sample.result.query_id, corpus_id=dataset.corpus_id,
        query_set_sha256=dataset.sha256, ranked_chunk_ids=trials[sample.submission_index].retrieval.metadata.candidate_ids
        if trials[sample.submission_index].retrieval else (), status=sample.result.status,
        error_kind=sample.result.error_kind) for sample in first)
    return ModeReport(requested_mode=mode,
        requested_path_complete=len(degraded) == 0 and len(success) == len(trials),
        quality=score(queries, tuple(sample.result for sample in first), options.k),
        candidate_quality=score(queries, candidate_rankings, options.candidates),
        quality_submission_indices={sample.result.query_id: sample.submission_index for sample in first},
        first_results=tuple(sample.result for sample in first), warmup=warmup, requests=trials,
        performance=Performance(elapsed_seconds=elapsed, successful_queries_per_second=len(success)/elapsed,
            success_p95_ms=success[math.ceil(.95*len(success))-1] if success else None,
            successful_requests=len(success), error_requests=len(trials)-len(success),
            degraded_requests=len(degraded), degraded_rate=len(degraded)/len(trials),
            degradation_reasons=dict(Counter(reason for trial in degraded if trial.retrieval is not None for reason in trial.retrieval.metadata.reasons)),
            parent_python_allocated_peak_bytes=peak, parent_process_lifetime_peak=process_peak()))


def ablation(database: Path, dataset: QuerySet, options: Options,
             embedder: LocalModel | None = None, reranker: LocalModel | None = None) -> Ablation:
    sources = tuple(sorted((ROOT / "app").rglob("*.py"))) + tuple(sorted((ROOT / "evaluation").rglob("*.py")))
    binding = {path.relative_to(ROOT).as_posix(): sha256(path) for path in sources if "qa" not in path.parts}
    with snapshot_database(database) as copied:
        description = describe_database(copied)
        if description.corpus_id != dataset.corpus_id:
            raise EvaluationError("benchmark_corpus_mismatch")
        with closing(readonly_connection(copied)) as conn:
            actual = {row[0] for row in conn.execute("SELECT id FROM chunks")}
        if any(identity not in actual for query in dataset.queries for identity in query.relevant_chunk_ids):
            raise EvaluationError("relevant_chunk_missing_from_snapshot")
        results = [run_mode(copied, dataset, mode, options, embedder, reranker) for mode in MODES]
        end_hash = sha256(copied)
        if end_hash != description.corpus_id:
            raise EvaluationError("snapshot_changed_during_benchmark")
    dependencies: dict[str, str | None] = {}
    for name in ("fastembed", "onnxruntime", "numpy"):
        try:
            dependencies[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            dependencies[name] = None
    return Ablation(provenance=provenance(), sources_sha256=binding, dependencies=dependencies,
        options=options.model_dump(), database=description, database_end_sha256=end_hash,
        query_set_sha256=dataset.sha256, embedding=embedder.spec if embedder else None,
        reranker=reranker.spec if reranker else None, modes=tuple(results))
