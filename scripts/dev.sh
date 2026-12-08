#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export PATH="$HOME/.local/bin:$PATH"

cleanup() {
  kill "${BACK_PID:-}" "${FRONT_PID:-}" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "Backend  -> http://localhost:8000  (docs en /docs)"
(cd backend && .venv/bin/python -m uvicorn app.main:app --reload --port 8000) &
BACK_PID=$!

echo "Frontend -> http://localhost:5173"
(cd frontend && npm run dev) &
FRONT_PID=$!

wait
