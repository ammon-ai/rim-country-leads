#!/usr/bin/env bash
# Manual full refresh: pull -> filter -> score -> rank, all 5 markets.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH"
uv run python -m src.cli refresh
