#!/usr/bin/env bash
# macOS/Linux: crea el entorno e instala dependencias. Necesita Python 3.12 o superior.
set -euo pipefail
cd "$(dirname "$0")/backend"
RAIZ="$(cd ../.. && pwd)"   # un solo .venv para todas las versiones
PYTHON="${PYTHON:-}"
for candidato in python3.12 python3.13 python3; do
  [ -n "$PYTHON" ] && break
  command -v "$candidato" >/dev/null &&
    "$candidato" -c 'import sys; sys.exit(sys.version_info < (3, 12))' && PYTHON="$candidato"
done
[ -n "$PYTHON" ] || { echo "Se necesita Python 3.12 o superior."; exit 1; }
echo "[1/3] Creando entorno virtual..."
"$PYTHON" -m venv "$RAIZ/.venv"
"$RAIZ/.venv/bin/python" -m pip install -q --upgrade pip
echo "[2/3] Instalando dependencias (un minuto aprox.)..."
"$RAIZ/.venv/bin/python" -m pip install --require-hashes -r "$RAIZ/requirements.txt"
echo "[3/3] Comprobando la instalación..."
"$RAIZ/.venv/bin/python" descargar_modelos.py
"$RAIZ/.venv/bin/python" -m pytest -q
echo "Listo. Ejecuta ./run.sh"
