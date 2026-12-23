#!/usr/bin/env bash
# Modo dev en http://127.0.0.1:8002 (Ctrl+C para detenerlo). Antes: ../Evaluador_Calidad_V3/setup.sh
cd "$(dirname "$0")"
PY="$(cd .. && pwd)/.venv/bin/python"
[ -x "$PY" ] || { echo "Primero ejecuta ../Evaluador_Calidad_V3/setup.sh"; exit 1; }
URL="http://127.0.0.1:${CALIDAD_DEV_PUERTO:-8002}"
(sleep 6; command -v open >/dev/null && open "$URL" || command -v xdg-open >/dev/null && xdg-open "$URL" || true) &
exec "$PY" run.py
