from __future__ import annotations

import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from pydantic import ValidationError

from app.config import resolve_project_path, settings
from app.ingest import EmptySourceListError, run_ingest
from app.rag.assets import verify_assets
from app.rag.index import activate, build
from app.rag.inference import LocalModel
from app.rag.models import BuildResult, RagError, load_spec
from app.rag.schema import migrate


def _manifest(variable: str) -> Path | None:
    value = os.getenv(variable, "").strip()
    if not value:
        return None
    path = Path(resolve_project_path(value))
    if not path.is_file():
        raise RagError(f"{variable.lower()}_missing")
    return path.resolve()


def prepare(full: bool = False) -> BuildResult | None:
    if not settings.rag_enabled:
        run_ingest(full=full)
        print("[INDEX] Keyword index ready; RAG disabled for this process.", flush=True)
        return None
    embedding_manifest = _manifest("RAG_EMBEDDING_MANIFEST")
    if embedding_manifest is None:
        raise RagError("rag_embedding_manifest_required")
    reranker_manifest = _manifest("RAG_RERANKER_MANIFEST")
    if reranker_manifest is not None:
        reranker_spec = load_spec(reranker_manifest)
        if reranker_spec.kind != "reranker":
            raise RagError("rag_reranker_manifest_kind_invalid")
        verify_assets(reranker_spec)
    spec = load_spec(embedding_manifest)
    if spec.kind != "embedding":
        raise RagError("rag_embedding_manifest_kind_invalid")
    database = Path(settings.db_path)
    with closing(LocalModel(spec, startup_seconds=60, request_seconds=60)) as model:
        print("[RAG] Checking local embedding model before indexing", flush=True)
        model.embed(("startup readiness",), query=True)
        run_ingest(full=full)
        migrate(database)
        result = build(database, model)
        if result.status != "complete":
            raise RagError("rag_embedding_build_incomplete")
        activate(database, result.model_key)
    print(
        f"[RAG] Embedding index ready: written={result.written} "
        f"missing={result.missing} model_key={result.model_key}",
        flush=True,
    )
    if reranker_manifest is None:
        print("[RAG] Reranker manifest not configured; rerank requests will degrade to hybrid.", flush=True)
    return result


def main() -> None:
    try:
        prepare()
    except RagError as error:
        print(f"[ERROR] {error.code}", file=sys.stderr, flush=True)
        raise SystemExit(1) from error
    except (OSError, sqlite3.Error, ValidationError, EmptySourceListError, UnicodeError) as error:
        print(f"[ERROR] Index preparation failed: {type(error).__name__}", file=sys.stderr, flush=True)
        raise SystemExit(1) from error


if __name__ == "__main__":
    main()
