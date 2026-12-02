from __future__ import annotations

import sqlite3
from pathlib import Path

import typer
from pydantic import ValidationError

from app.rag.inference import LocalModel
from app.rag.models import RagError, load_spec
from evaluation.artifacts import ensure_new_output
from evaluation.retrieval.runner import Options, ablation
from evaluation.models import EvaluationError, load_queries

cli = typer.Typer()


@cli.command()
def run(database: Path = typer.Option(..., exists=True, dir_okay=False),
        queries: Path = typer.Option(..., exists=True, dir_okay=False), output: Path = typer.Option(...),
        split: str = "dev", k: int = 5, candidates: int = 40, repeats: int = 3,
        warmup: int = 1, concurrency: int = 1, embedding_manifest: Path | None = None,
        reranker_manifest: Path | None = None) -> None:
    ensure_new_output(output)
    options = Options.model_validate({"split": split, "k": k, "candidates": candidates,
        "repeats": repeats, "warmup": warmup, "concurrency": concurrency})
    embedding = LocalModel(load_spec(embedding_manifest)) if embedding_manifest else None
    reranker = LocalModel(load_spec(reranker_manifest), request_seconds=5) if reranker_manifest else None
    try:
        report = ablation(database, load_queries(queries), options, embedding, reranker)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf-8") as stream:
            stream.write(report.model_dump_json(indent=2) + "\n")
        typer.echo(str(output))
    finally:
        if embedding:
            embedding.close()
        if reranker:
            reranker.close()


def main() -> None:
    try:
        cli()
    except (EvaluationError, RagError, OSError, sqlite3.Error, ValidationError) as error:
        typer.echo(error.code if isinstance(error, (EvaluationError, RagError)) else type(error).__name__, err=True)
        raise SystemExit(2) from error


if __name__ == "__main__":
    main()
