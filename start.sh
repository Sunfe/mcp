#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
source scripts/search_mode.sh "$@"

if [[ ! -f .env ]]; then
    printf '%s\n' '[ERROR] Create .env from .env.example and configure document directories first.' >&2
    exit 1
fi

if [[ ! -x .venv/bin/python && ! -x .venv/Scripts/python.exe ]]; then
    python_command="${PYTHON:-python3}"
    if ! "$python_command" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
        printf '%s\n' '[ERROR] Python 3.11+ is required. Set PYTHON=python3.11 if needed.' >&2
        exit 1
    fi
    printf '%s\n' '[SETUP] Creating .venv'
    "$python_command" -m venv .venv
fi

source scripts/python_env.sh

if ! "$python_bin" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
    printf '%s\n' '[ERROR] The existing .venv requires Python 3.11+; recreate it with a supported Python.' >&2
    exit 1
fi

printf '%s\n' '[SETUP] Installing/checking dependencies'
if ! "$python_bin" -m pip --version >/dev/null 2>&1; then
    "$python_bin" -m ensurepip --upgrade
fi
"$python_bin" -m pip install --disable-pip-version-check -r requirements.txt
if [[ "$search_mode" == rag ]]; then
    printf '%s\n' '[SETUP] Installing/checking RAG dependencies'
    "$python_bin" -m pip install --disable-pip-version-check -r requirements.txt -r requirements-rag.txt
fi
"$python_bin" -c 'from pathlib import Path; from app.config import settings; Path(settings.db_path).parent.mkdir(parents=True, exist_ok=True)'

printf '[INDEX] Updating indexes for mode=%s\n' "$search_mode"
bash scripts/reindex.sh "$search_mode"

printf '%s\n' '[API] Starting API in foreground; press Ctrl+C to stop'
exec bash scripts/start_api.sh
