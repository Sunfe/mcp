#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
source scripts/search_mode.sh "$@"
source scripts/python_env.sh
exec "$python_bin" -u -m app.rag.bootstrap
