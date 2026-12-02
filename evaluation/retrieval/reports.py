from __future__ import annotations

from app.rag.models import Frozen, Mode, ModelSpec, Retrieval
from evaluation.artifacts import Provenance
from evaluation.benchmark import Request
from evaluation.database import DatabaseSnapshot
from evaluation.metrics import Score
from evaluation.models import Ranking
from evaluation.resources import ProcessPeak


class Trial(Frozen):
    sample: Request
    retrieval: Retrieval | None = None


class Performance(Frozen):
    elapsed_seconds: float
    successful_queries_per_second: float
    success_p95_ms: float | None
    successful_requests: int
    error_requests: int
    degraded_requests: int
    degraded_rate: float
    degradation_reasons: dict[str, int]
    parent_python_allocated_peak_bytes: int
    parent_process_lifetime_peak: ProcessPeak
    model_child_rss_bytes: int | None = None
    model_child_rss_reason: str = "not_sampled"
    latency_scope: str = "retrieve_function_including_model_wait;excludes_executor_queue"
    cold_load_scope: str = "included_if_first_request_starts_model;warmup_separate"


class ModeReport(Frozen):
    requested_mode: Mode
    quality_scope: str = "observed_effective_modes;degraded_is_not_requested_model_pass"
    requested_path_complete: bool
    quality: Score
    candidate_quality: Score
    quality_submission_indices: dict[str, int]
    first_results: tuple[Ranking, ...]
    warmup: tuple[Trial, ...]
    requests: tuple[Trial, ...]
    performance: Performance


class Ablation(Frozen):
    kind: str = "retrieval-ablation-1"
    source: str = "isolated_readonly_snapshot;not_API_or_MCP"
    provenance: Provenance
    sources_sha256: dict[str, str]
    dependencies: dict[str, str | None]
    options: dict[str, str | int]
    database: DatabaseSnapshot
    database_end_sha256: str
    query_set_sha256: str
    embedding: ModelSpec | None
    reranker: ModelSpec | None
    modes: tuple[ModeReport, ...]
