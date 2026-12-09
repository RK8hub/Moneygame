#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export PATH="$HOME/.local/bin:$PATH"

BACK_LOG="/tmp/moneygame-backend.log"
FRONT_LOG="/tmp/moneygame-frontend.log"
BACK_PORT="${BACK_PORT:-8000}"
FRONT_PORT="${FRONT_PORT:-5173}"

kill_port() {
  local port="$1"
  local pids
  pids="$(ss -ltnp | grep ":${port}" | sed -n 's/.*pid=\([0-9]*\).*/\1/p' | sort -u || true)"
  if [ -n "$pids" ]; then
    kill $pids 2>/dev/null || true
    sleep 1
  fi
}

kill_port "$BACK_PORT"
kill_port "$FRONT_PORT"

cd "$ROOT/backend"
nohup .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port "$BACK_PORT" --app-dir "$ROOT/backend" > "$BACK_LOG" 2>&1 < /dev/null &
BACK_PID=$!

cd "$ROOT/frontend"
nohup npm run dev -- --host 127.0.0.1 --port "$FRONT_PORT" > "$FRONT_LOG" 2>&1 < /dev/null &
FRONT_PID=$!

echo "Backend  -> http://127.0.0.1:${BACK_PORT} (pid ${BACK_PID}, log ${BACK_LOG})"
echo "Frontend -> http://127.0.0.1:${FRONT_PORT} (pid ${FRONT_PID}, log ${FRONT_LOG})"

for i in $(seq 1 20); do
  b=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:${BACK_PORT}/api/health" || true)
  f=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:${FRONT_PORT}/" || true)
  if [ "$b" = "200" ] && [ "$f" = "200" ]; then
    echo "OK"
    exit 0
  fi
  sleep 1
done

echo "WARN: servicios iniciando (revisa logs)" >&2
exit 1
