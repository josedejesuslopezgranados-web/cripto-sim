#!/usr/bin/env bash
# Lanzador para macOS / Linux. Crea un entorno virtual la primera vez e inicia el dashboard.
set -euo pipefail
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
if [ ! -d .venv ]; then
  echo "Creando entorno virtual (.venv)…"
  "$PY" -m venv .venv
  ./.venv/bin/python -m pip install --upgrade pip >/dev/null
  ./.venv/bin/python -m pip install -r requirements.txt
fi
exec ./.venv/bin/python -m app "$@"
