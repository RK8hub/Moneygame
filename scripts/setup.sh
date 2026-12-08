#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if ! command -v uv >/dev/null 2>&1; then
  echo "Instalando uv..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi
export PATH="$HOME/.local/bin:$PATH"

if [ ! -d backend/.venv ]; then
  echo "Creando venv (Python 3.12)..."
  uv venv --python 3.12 backend/.venv
fi

echo "Instalando dependencias backend..."
uv pip install --python backend/.venv/bin/python -r backend/requirements-dev.txt

echo "Instalando dependencias frontend..."
(cd frontend && npm install)

echo "Listo. Ejecuta scripts/dev.sh"
