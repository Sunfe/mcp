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

from evaluation.f05.qa.support import EVIDENCE, ROOT, file_sha, python_command


class ProtectedFile(TypedDict):
    bytes: int
    sha256: str


class Fingerprints(TypedDict):
    sources: dict[str, str]
    protected: dict[str, ProtectedFile]


def fingerprints() -> Fingerprints:
    sources = {path.relative_to(ROOT).as_posix(): file_sha(path)
               for root in (ROOT / "app", ROOT / "evaluation") for path in sorted(root.rglob("*.py"))
               if "qa" not in path.parts}
    protected = {path.relative_to(ROOT).as_posix(): {"bytes": path.stat().st_size, "sha256": file_sha(path)}
                 for path in (ROOT / "knowledge.db", *sorted((ROOT / "raw").rglob("*"))) if path.is_file()}
    return {"sources": sources, "protected": protected}


def main() -> None:
    label, *arguments = sys.argv[1:]
    directory = EVIDENCE / "commands"
    directory.mkdir(parents=True, exist_ok=True)
    command = python_command(*arguments)
    environment = os.environ.copy()
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    before = fingerprints()
    started = perf_counter()
    completed = subprocess.run(command, cwd=ROOT, env=environment, capture_output=True,
                               text=True, encoding="utf-8", timeout=300, check=False)
    elapsed = perf_counter() - started
    (directory / f"{label}.stdout.txt").write_text(completed.stdout, encoding="utf-8")
    (directory / f"{label}.stderr.txt").write_text(completed.stderr, encoding="utf-8")
    versions = {}
    for name in ("fastapi", "fastmcp", "mcp", "anyio", "httpx", "fastembed", "numpy", "onnxruntime", "pytest"):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    record = {"label": label, "command": command, "cwd": str(ROOT), "exit_code": completed.returncode,
              "seconds": elapsed, "utc": datetime.now(timezone.utc).isoformat(),
              "python": sys.version, "platform": platform.platform(), "versions": versions,
              "before": before, "after": fingerprints()}
    (directory / f"{label}.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(completed.stdout, end="")
    print(completed.stderr, end="", file=sys.stderr)
    print(json.dumps({"label": label, "exit_code": completed.returncode, "seconds": elapsed}))
    raise SystemExit(completed.returncode)


if __name__ == "__main__":
    main()
