"""Parametros del servicio. Se pueden cambiar con variables de entorno."""
import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
CARPETA_WEB = RAIZ / "static"
HOST = os.getenv("CALIDAD_HOST", "127.0.0.1")  # no hay autenticacion: no lo abras a la red
PUERTO = int(os.getenv("CALIDAD_PUERTO", "8001"))
