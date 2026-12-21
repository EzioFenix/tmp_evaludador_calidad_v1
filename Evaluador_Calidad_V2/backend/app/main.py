"""API HTTP del evaluador de calidad. El analisis vive en el modulo `evaluador_calidad`."""
import base64
import logging
from contextlib import asynccontextmanager

from evaluador_calidad import puntaje
from evaluador_calidad.puntaje import DPI_MINIMO
from fastapi import FastAPI, HTTPException, Query, UploadFile
from fastapi.staticfiles import StaticFiles

from evaluador_calidad import Config, DocumentoInvalido, __version__, cerrar, evaluar

from . import config


def _data_url(jpeg: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()


@asynccontextmanager
async def ciclo(app: FastAPI):
    yield
    cerrar()


app = FastAPI(title="Evaluador de calidad de escaneos", version=__version__, lifespan=ciclo)


@app.middleware("http")
async def sin_cache_en_la_interfaz(peticion, siguiente):
    """El navegador debe revalidar index.html, app.js y estilos: si guarda una mezcla de versiones, falla."""
    respuesta = await siguiente(peticion)
    if not peticion.url.path.startswith("/api"):
        respuesta.headers["Cache-Control"] = "no-cache"
    return respuesta


@app.get("/api/salud")
def salud() -> dict:
    return {"estado": "ok"}


@app.get("/api/info")
def info() -> dict:
    cfg = Config()
    return {"version": __version__, "max_mb": cfg.max_mb, "max_paginas": cfg.max_paginas,
            "umbral_ok": cfg.umbral_ok, "umbral_aviso": cfg.umbral_aviso, "dpi_minimo": DPI_MINIMO,
            "pesos": puntaje.PESOS, "imagen_perdida_max": puntaje.IMAGEN_PERDIDA_MAX, "observaciones": sorted(puntaje.OBSERVACIONES), "ocr": cfg.ocr}


@app.post("/api/evaluar")
def evaluar_archivo(archivo: UploadFile, miniaturas: bool = Query(True),
                    depurar: bool = Query(False)) -> dict:
    # "def" sin async: FastAPI lo ejecuta en un hilo y no bloquea el servidor.
    cfg = Config(depurar=depurar)
    limite = cfg.max_mb * 1024 * 1024
    datos = archivo.file.read(limite + 1)
    if len(datos) > limite:
        raise HTTPException(413, f"El archivo supera {cfg.max_mb} MB.")
    try:
        r = evaluar(datos, archivo.filename or "", cfg, miniaturas)
    except DocumentoInvalido as error:
        raise HTTPException(422, str(error)) from error
    except Exception as error:
        logging.exception("Fallo al evaluar")
        raise HTTPException(500, "No se pudo evaluar el documento.") from error
    for p in r["paginas_detalle"]:
        if "miniatura" in p:
            p["miniatura"] = _data_url(p["miniatura"])
        if "depuracion" in p:
            p["depuracion"]["imagen"] = _data_url(p["depuracion"]["imagen"])
    return r


# Va al final para que "/" no tape las rutas /api.
if (config.CARPETA_WEB / "index.html").exists():
    app.mount("/", StaticFiles(directory=config.CARPETA_WEB, html=True), name="web")
