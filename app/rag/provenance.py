from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Literal

from pydantic import Field

from app.config import settings
from app.rag.models import Digest, Frozen


class SourceHashes(Frozen):
    config: Digest = Field(alias="app/config.py")
    parsers: Digest = Field(alias="app/parsers.py")
    ingest: Digest = Field(alias="app/ingest.py")
    sources: Digest = Field(alias="app/sources.py")


class BuildProvenance(Frozen):
    chunk_size: int
    chunk_overlap: int
    sources_sha256: SourceHashes
    source_generation: int
    scope: Literal["build_runtime"] = "build_runtime"
    chunk_origin: Literal["unknown"] = "unknown"


def capture(source_generation: int) -> BuildProvenance:
    root = Path(__file__).resolve().parents[2]
    hashes: dict[str, str] = {}
    for name in ("app/config.py", "app/parsers.py", "app/ingest.py", "app/sources.py"):
        with (root / name).open("rb") as stream:
            hashes[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return BuildProvenance(chunk_size=settings.chunk_size, chunk_overlap=settings.chunk_overlap,
                           sources_sha256=SourceHashes.model_validate(hashes),
                           source_generation=source_generation)
