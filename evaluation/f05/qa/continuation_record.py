from __future__ import annotations

import importlib.metadata
import json
import os
import platform
import subprocess
import sys
from datetime import datetime, timezone
from time import perf_counter
from typing import TypedDict

from evaluation.f05.qa.support import ROOT, file_sha, python_command, save_json

EVIDENCE = ROOT / "data" / "f05-qa-20261130-a"


class FileRecord(TypedDict):
    bytes: int
    sha256: str


class Snapshot(TypedDict):
    sources: dict[str, str]
    qa_sources: dict[str, str]
    protected: dict[str, FileRecord]


def snapshot() -> Snapshot:
    sources = {path.relative_to(ROOT).as_posix(): file_sha(path)
               for directory in (ROOT / "app", ROOT / "evaluation") for path in sorted(directory.rglob("*.py"))
               if "qa" not in path.parts}
    qa_sources = {path.relative_to(ROOT).as_posix(): file_sha(path)
                  for path in sorted((ROOT / "evaluation/f05/qa").rglob("*.py"))}
    protected_paths = (ROOT / "knowledge.db", ROOT / "data/knowledge.db", ROOT / ".env",
                       *sorted((ROOT / "raw").rglob("*")))
    protected = {path.relative_to(ROOT).as_posix(): {"bytes": path.stat().st_size, "sha256": file_sha(path)}
                 for path in protected_paths if path.is_file()}
    return {"sources": sources, "qa_sources": qa_sources, "protected": protected}


def environment_versions() -> dict[str, str | None]:
    versions = {}
    for name in ("fastapi", "fastmcp", "mcp", "anyio", "httpx", "fastembed", "numpy", "onnxruntime", "tokenizers", "pytest"):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    return versions


def main() -> None:
    label, *arguments = sys.argv[1:]
    directory = EVIDENCE / "commands"
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{label}.json"
    if target.exists():
        raise FileExistsError(target)
    before = snapshot()
    command = python_command(*arguments)
    environment = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "HF_HUB_OFFLINE": "1",
                   "TRANSFORMERS_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1"}
    started = perf_counter()
    completed = subprocess.run(command, cwd=ROOT, env=environment, capture_output=True,
                               text=True, encoding="utf-8", timeout=1200, check=False)
    elapsed = perf_counter() - started
    (directory / f"{label}.stdout.txt").write_text(completed.stdout, encoding="utf-8")
    (directory / f"{label}.stderr.txt").write_text(completed.stderr, encoding="utf-8")
    after = snapshot()
    save_json(target, {"label": label, "command": command, "cwd": str(ROOT),
              "utc": datetime.now(timezone.utc).isoformat(), "exit_code": completed.returncode,
              "seconds": elapsed, "python": sys.version, "platform": platform.platform(),
              "versions": environment_versions(), "before": before, "after": after})
    print(completed.stdout, end="")
    print(completed.stderr, end="", file=sys.stderr)
    print(json.dumps({"label": label, "exit_code": completed.returncode,
                      "seconds": elapsed, "sources_unchanged": before["sources"] == after["sources"],
                      "protected_unchanged": before["protected"] == after["protected"]}))
    raise SystemExit(completed.returncode)


if __name__ == "__main__":
    main()
