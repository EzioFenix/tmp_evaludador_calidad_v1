#!/usr/bin/env bash
# Arranca el evaluador en http://127.0.0.1:8001 (Ctrl+C para detenerlo).
cd "$(dirname "$0")/backend"
PY="$(cd ../.. && pwd)/.venv/bin/python"
[ -x "$PY" ] || { echo "Primero ejecuta ./setup.sh"; exit 1; }
# El puerto puede venir del sistema o de ../.env (manda el del sistema).
PUERTO="${CALIDAD_PUERTO:-$(sed -nE 's/^[[:space:]]*CALIDAD_PUERTO[[:space:]]*=[[:space:]]*([0-9]+).*/\1/p' ../.env 2>/dev/null | tail -1)}"
(sleep 3; command -v open >/dev/null && open "http://127.0.0.1:${PUERTO:-8001}" || command -v xdg-open >/dev/null && xdg-open "http://127.0.0.1:${PUERTO:-8001}" || true) &
exec "$PY" run.py
