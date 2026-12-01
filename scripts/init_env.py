from __future__ import annotations

import os
import secrets
from pathlib import Path


def initialize(project: Path) -> bool:
    destination = project / ".env"
    if destination.exists():
        return False
    template = (project / ".env.example").read_text(encoding="utf-8")
    content = template.replace("API_TOKEN=replace_with_a_random_token", f"API_TOKEN={secrets.token_urlsafe(32)}")
    try:
        descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
        stream.write(content)
    return True


if __name__ == "__main__":
    if initialize(Path(__file__).resolve().parents[1]):
        print("[SETUP] Created .env with a local random API_TOKEN; configure document directories there.", flush=True)
