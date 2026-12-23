"""Linea de comandos: python evaluar.py ARCHIVO_O_CARPETA [...]  ->  una linea por archivo.

Codigo de salida: 0 todo bien, 1 algun documento en rojo, 2 algun archivo no se pudo leer.
"""
import sys
from pathlib import Path

try:  # la escala se puede fijar en ../.env (lo definido en el sistema manda)
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1] / ".env", encoding="utf-8-sig")
except ImportError:
    pass

from evaluador_calidad import Config, DocumentoInvalido, evaluar

EXTENSIONES = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp", ".gif"}


def archivos(rutas):
    for ruta in map(Path, rutas):
        if ruta.is_dir():
            yield from sorted(p for p in ruta.rglob("*") if p.suffix.lower() in EXTENSIONES)
        else:
            yield ruta


def main(rutas) -> int:
    if not rutas:
        print(__doc__, file=sys.stderr)
        return 2
    cfg, codigo = Config(), 0
    for ruta in archivos(rutas):
        try:
            if ruta.stat().st_size > cfg.max_mb * 1024 * 1024:
                raise DocumentoInvalido(f"El archivo supera {cfg.max_mb} MB.")
            r = evaluar(ruta.read_bytes(), ruta.name, cfg)
            codigo = max(codigo, int(r["estado"] == "reject"))
            numero = "--" if r["puntaje"] is None else r["puntaje"]
            print(f"{numero:>3}  {r['semaforo'] or '-':8}  {ruta}: {r['texto']}")
        except (OSError, DocumentoInvalido) as error:
            codigo = 2
            print(f" --  -         {ruta}: {error}")
    return codigo


if __name__ == "__main__":
    for flujo in (sys.stdout, sys.stderr):
        flujo.reconfigure(errors="replace")  # consolas de Windows sin UTF-8
    sys.exit(main(sys.argv[1:]))
