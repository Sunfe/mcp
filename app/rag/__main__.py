from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from pathlib import Path

import typer
from pydantic import ValidationError

from app.rag.assets import inventory, verify_assets
from app.rag.index import activate, build
from app.rag.inference import LocalModel
from app.rag.models import ModelSpec, RagError, RetrieveRequest, load_spec
from app.rag.runtime import search
from app.rag.schema import migrate

cli = typer.Typer(help="Local RAG; database paths are explicit; model downloads are never automatic.")


@cli.command("migrate")
def migrate_command(database: Path = typer.Option(..., exists=True, dir_okay=False)) -> None:
    migrate(database)
    typer.echo("rag_schema_ready")


@cli.command("manifest")
def manifest_command(directory: Path = typer.Option(..., exists=True, file_okay=False),
                     output: Path = typer.Option(...), name: str = typer.Option(...),
                     revision: str = typer.Option(...), library_version: str = typer.Option(...),
                     dimension: int = typer.Option(...), chunk_signature: str = typer.Option(...),
                     query_prefix: str = "", passage_prefix: str = "",
                     reranker: bool = False) -> None:
    directory = directory.resolve()
    if output.resolve().is_relative_to(directory):
        raise RagError("manifest_must_be_outside_model_directory")
    spec = ModelSpec(name=name, revision=revision, library_version=library_version,
                     dimension=dimension, directory=str(directory), files=inventory(directory),
                     chunk_signature=chunk_signature, query_prefix=query_prefix,
                     passage_prefix=passage_prefix, kind="reranker" if reranker else "embedding")
    if not spec.files:
        raise RagError("model_directory_empty")
    verify_assets(spec)
    with output.open("x", encoding="utf-8") as stream:
        stream.write(spec.model_dump_json(indent=2) + "\n")
    typer.echo(spec.key)


@cli.command("index")
def index_command(database: Path = typer.Option(..., exists=True, dir_okay=False),
                  manifest: Path = typer.Option(..., exists=True, dir_okay=False),
                  publish: bool = False) -> None:
    model = LocalModel(load_spec(manifest), request_seconds=60)
    try:
        result = build(database, model)
        typer.echo(json.dumps(asdict(result)))
        if publish:
            activate(database, result.model_key)
        if result.status != "complete":
            raise typer.Exit(2)
    finally:
        model.close()


@cli.command("relocate")
def relocate_command(manifest: Path = typer.Option(..., exists=True, dir_okay=False),
                     directory: Path = typer.Option(..., exists=True, file_okay=False),
                     output: Path = typer.Option(...)) -> None:
    directory = directory.resolve()
    if output.resolve().is_relative_to(directory):
        raise RagError("manifest_must_be_outside_model_directory")
    spec = load_spec(manifest).model_copy(update={"directory": str(directory)})
    verify_assets(spec)
    with output.open("x", encoding="utf-8") as stream:
        stream.write(spec.model_dump_json(indent=2) + "\n")
    typer.echo(spec.key)


@cli.command("activate")
def activate_command(database: Path = typer.Option(..., exists=True, dir_okay=False),
                     model_key: str = typer.Option(...)) -> None:
    activate(database, model_key)
    typer.echo("active_model_updated")


@cli.command("search")
def search_command(query: str, database: Path = typer.Option(..., exists=True, dir_okay=False),
                   mode: str = "hybrid", limit: int = 5) -> None:
    request = RetrieveRequest.model_validate({"query": query, "mode": mode, "limit": limit})
    typer.echo(search(database, request).model_dump_json(indent=2))


def main() -> None:
    try:
        cli()
    except (OSError, sqlite3.Error, ValidationError, RagError) as error:
        typer.echo(error.code if isinstance(error, RagError) else type(error).__name__, err=True)
        raise SystemExit(2) from error


if __name__ == "__main__":
    main()
