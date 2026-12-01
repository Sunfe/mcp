#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
# app.main reads APP_HOST and APP_PORT from the same .env as the MCP server.
source scripts/python_env.sh
exec "$python_bin" -u -m app.main
