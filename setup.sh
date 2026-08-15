#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND="$ROOT/backend"
FRONTEND="$ROOT/frontend"
SKIP_FRONTEND="${SKIP_FRONTEND:-0}"

command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }
command -v node >/dev/null || { echo "Node.js 22+ is required" >&2; exit 1; }
command -v corepack >/dev/null || { echo "corepack is required" >&2; exit 1; }

if ! command -v uv >/dev/null 2>&1; then
  echo "==> uv not found, installing uv with pip"
  python3 -m pip install --user uv
  export PATH="$HOME/.local/bin:$PATH"
fi

cd "$ROOT"
[ -f .env ] || cp .env.example .env
[ -f config.yaml ] || cp config.example.yaml config.yaml
[ -f frontend/.env ] || cp frontend/.env.example frontend/.env

echo "==> Installing backend dependencies with uv"
cd "$BACKEND"
uv sync --frozen

if [ "$SKIP_FRONTEND" != "1" ]; then
  echo "==> Installing frontend dependencies with pnpm"
  cd "$FRONTEND"
  corepack pnpm install --frozen-lockfile
fi

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "Warning: ffmpeg was not found in PATH. Video merge/edit helper features may be unavailable." >&2
fi

cat <<'EOF'

Setup complete. Fill .env and config.yaml, then start backend and frontend:
  cd backend
  ./.venv/bin/python -m uvicorn app.gateway.app:app --host 0.0.0.0 --port 8001 --reload
  cd ../frontend
  corepack pnpm dev
EOF
