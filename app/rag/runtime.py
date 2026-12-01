from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import ValidationError

from app.config import resolve_project_path, settings
from app.rag.inference import LocalModel
from app.rag.models import RagError, Retrieval, RetrieveRequest, load_spec
from app.rag.retrieve import retrieve


@lru_cache(maxsize=2)
def configured_model(variable: str) -> LocalModel | None:
    location = os.getenv(variable, "").strip()
    if not location:
        return None
    try:
        spec = load_spec(Path(resolve_project_path(location)))
        return LocalModel(spec, request_seconds=5 if spec.kind == "reranker" else 10)
    except (OSError, ValidationError, RagError):
        return None


def search(path: Path, request: RetrieveRequest) -> Retrieval:
    if not settings.rag_enabled:
        result = retrieve(path, request.model_copy(update={"mode": "lexical"}))
        reasons = result.metadata.reasons
        if request.mode != "lexical":
            reasons = (*reasons, "rag_disabled")
        return result.model_copy(update={"metadata": result.metadata.model_copy(update={
            "requested_mode": request.mode, "reasons": reasons,
        })})
    return retrieve(path, request, embedder=configured_model("RAG_EMBEDDING_MANIFEST"),
                    reranker=configured_model("RAG_RERANKER_MANIFEST"))
