from __future__ import annotations

import importlib.metadata
from typing import TypedDict

from tests.retrieval.support import ROOT, file_sha


class SourceSnapshot(TypedDict):
    sources: dict[str, str]


def snapshot() -> SourceSnapshot:
    return {"sources": {
        path.relative_to(ROOT).as_posix(): file_sha(path)
        for directory in (ROOT / "app", ROOT / "evaluation")
        for path in sorted(directory.rglob("*.py"))
    }}


def environment_versions() -> dict[str, str | None]:
    versions: dict[str, str | None] = {}
    for name in ("fastapi", "fastmcp", "mcp", "anyio", "httpx", "fastembed",
                 "numpy", "onnxruntime", "tokenizers", "pytest"):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    return versions
