from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Final, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from app.config import resolve_project_path

SCAN_LIMIT: Final = 50_000
PAGE_SIZE: Final = 512
BATCH_SIZE: Final = 16
OUTPUT_CHARS: Final = 16_000
PASSAGE_CHARS: Final = 4_000
RERANK_LIMIT: Final = 20
Mode = Literal["lexical", "vector", "hybrid", "rerank"]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class RagError(RuntimeError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False, protected_namespaces=())


class ModelFile(Frozen):
    path: str
    sha256: Digest
    bytes: Annotated[int, Field(ge=0)]


class ModelSpec(Frozen):
    name: Annotated[str, Field(min_length=1)]
    revision: Annotated[str, Field(min_length=1)]
    library_version: Annotated[str, Field(min_length=1)]
    directory: str
    files: tuple[ModelFile, ...]
    dimension: Annotated[int, Field(gt=0, le=4096)]
    max_tokens: Annotated[int, Field(gt=0, le=512)] = 512
    query_prefix: str = ""
    passage_prefix: str = ""
    kind: Literal["embedding", "reranker"] = "embedding"
    processing: Literal["head4000-l2-f32-v1"] = "head4000-l2-f32-v1"
    chunk_signature: str
    normalization: Literal["l2"] = "l2"
    format_version: Literal[1] = 1

    @property
    def key(self) -> str:
        data = self.model_dump(exclude={"directory"})
        return digest(json.dumps(data, sort_keys=True, separators=(",", ":")))


class RetrieveRequest(Frozen):
    query: Annotated[str, Field(max_length=2000)]
    limit: Annotated[int, Field(ge=1, le=20)] = 5
    candidate_limit: Annotated[int, Field(ge=1, le=100)] = 40
    mode: Mode = "hybrid"
    category: Annotated[str | None, Field(max_length=200)] = None
    document_id: Annotated[int | None, Field(gt=0)] = None
    subject: Literal["local"] = "local"
    domain: Literal["local"] = "local"


class Hit(Frozen):
    chunk_id: int
    document_id: int
    title: str
    category: str | None
    chunk_index: int
    content: str
    source_path: str
    source_info: str | None
    content_sha256: str
    model_key: str | None = None
    lexical_score: float | None = None
    vector_score: float | None = None
    fusion_score: float | None = None
    rerank_score: float | None = None
    truncated: bool = False


class Metadata(Frozen):
    requested_mode: Mode
    effective_mode: Mode
    reasons: tuple[str, ...] = ()
    model_key: str | None = None
    reranker_key: str | None = None
    total_chunks: int = 0
    covered_chunks: int = 0
    source_generation: int | None = None
    timings_ms: dict[str, float] = {}
    candidate_ids: tuple[int, ...] = ()
    output_chars: int = OUTPUT_CHARS
    scan_limit: int = SCAN_LIMIT
    short_chinese_query: bool = False


class Retrieval(Frozen):
    query: str
    items: tuple[Hit, ...]
    metadata: Metadata


class Embedder(Protocol):
    spec: ModelSpec

    def embed(self, texts: Sequence[str], *, query: bool = False) -> tuple[tuple[float, ...], ...]: ...


class Reranker(Protocol):
    spec: ModelSpec

    def rerank(self, query: str, texts: Sequence[str]) -> tuple[float, ...]: ...


@dataclass(frozen=True, slots=True)
class BuildResult:
    build_id: int
    model_key: str
    written: int
    failed: int
    stale: int
    missing: int
    status: str


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_spec(path: Path) -> ModelSpec:
    spec = ModelSpec.model_validate_json(path.read_bytes())
    if spec.directory:
        return spec.model_copy(update={"directory": resolve_project_path(spec.directory)})
    return spec
