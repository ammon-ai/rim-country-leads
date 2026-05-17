#!/usr/bin/env bash
# One-time setup. Run this once after cloning. Safe to re-run.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "==> Checking uv"
if ! command -v uv >/dev/null 2>&1; then
  echo "Installing uv (Python manager)..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

echo "==> Installing Python + dependencies"
uv sync

echo "==> Installing the headless browser (Chromium only)"
uv run playwright install chromium

if [ ! -f .env ]; then
  cp .env.example .env
  echo "==> Created .env  — open it and fill in ANTHROPIC_API_KEY and your"
  echo "    name/phone/email/address before generating letters."
fi

echo "==> Initializing the database"
uv run python -c "from src.pipeline.db import init_db; print('schema v', init_db())"

cat <<'NEXT'

Setup complete. Next steps:

  1. Edit  .env            (API key + your contact info)
  2. Run   uv run python -m src.cli verify      (confirms zips/boundaries — do this first)
  3. Run   ./scripts/refresh.sh                 (full pull / filter / score)
  4. Run   uv run streamlit run src/ui/app.py   (review candidates)

NEXT
