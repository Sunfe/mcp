from __future__ import annotations

import sys
import time
import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import assert_never

from app.rag.index import build
from app.rag.models import ModelSpec, RetrieveRequest
from app.rag.retrieve import retrieve
from evaluation.f05.qa.support import ConstantOracle, oracle_spec


class CrashOracle:
    def __init__(self, marker: Path) -> None:
        self.spec = oracle_spec()
        self.marker = marker
        self.calls = 0

    def embed(self, texts: Sequence[str], *, query: bool = False) -> tuple[tuple[float, ...], ...]:
        self.calls += 1
        if self.calls == 2:
            self.marker.write_text(json.dumps({"pid": os.getpid(), "parent_pid": os.getppid(),
                                              "stage": "second batch; first committed"}), encoding="utf-8")
            deadline = time.monotonic() + 20
            while not self.marker.with_suffix(".exit-request").exists() and time.monotonic() < deadline:
                time.sleep(.02)
            os._exit(77)
        return tuple((1.0, 0.0) for _text in texts)


def main() -> None:
    mode, database, *arguments = sys.argv[1:]
    match mode:
        case "crash":
            build(Path(database), CrashOracle(Path(arguments[0])))
        case "query":
            spec = ModelSpec.model_validate_json(Path(arguments[0]).read_bytes())
            result = retrieve(Path(database), RetrieveRequest(query="math query", mode="vector", limit=6),
                              embedder=ConstantOracle(spec))
            print(result.model_dump_json())
        case unreachable:
            assert_never(unreachable)


if __name__ == "__main__":
    main()
