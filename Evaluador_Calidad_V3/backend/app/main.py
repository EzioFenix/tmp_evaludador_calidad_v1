"""API HTTP del evaluador. El analisis vive en el modulo `evaluador_calidad`."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Response, UploadFile
from fastapi.staticfiles import StaticFiles

from evaluador_calidad import Config, DocumentoInvalido, __version__, evaluar, ocr, vistas

from . import config


@asynccontextmanager
async def ciclo(app: FastAPI):
    if Config().ocr:
        ocr.preparar()
    yield


app = FastAPI(title="Evaluador de calidad de escaneos", version=__version__, lifespan=ciclo)


@app.middleware("http")
async def sin_cache_en_la_interfaz(peticion, siguiente):
    """El navegador debe revalidar la interfaz: si guarda una mezcla de versiones, falla."""
    respuesta = await siguiente(peticion)
    if not peticion.url.path.startswith("/api"):
        respuesta.headers["Cache-Control"] = "no-cache"
    return respuesta


@app.get("/api/salud")
def salud() -> dict:
    return {"estado": "ok"}


@app.post("/api/evaluar")
def evaluar_archivo(archivo: UploadFile) -> dict:
    # "def" sin async: FastAPI lo ejecuta en un hilo y no bloquea el servidor.
    cfg = Config()
    limite = cfg.max_mb * 1024 * 1024
    datos = archivo.file.read(limite + 1)
    if len(datos) > limite:
        raise HTTPException(413, f"El archivo supera {cfg.max_mb} MB.")
    try:
        return evaluar(datos, archivo.filename or "", cfg)
    except DocumentoInvalido as error:
        raise HTTPException(422, str(error)) from error
    except Exception as error:
        logging.exception("Fallo al evaluar")
        raise HTTPException(500, "No se pudo revisar el archivo.") from error


@app.post("/api/vista")
def vista_archivo(archivo: UploadFile, modo: str = "auto") -> Response:
    """La primera hoja sin el texto doble, para verla. No guarda nada."""
    limite = Config().max_mb * 1024 * 1024
    datos = archivo.file.read(limite + 1)
    if len(datos) > limite:
        raise HTTPException(413, f"El archivo supera {Config().max_mb} MB.")
    try:
        return Response(vistas.vista(datos, modo), media_type="application/pdf")
    except DocumentoInvalido as error:
        raise HTTPException(422, str(error)) from error
    except Exception as error:
        logging.exception("Fallo al preparar la vista")
        raise HTTPException(500, "No se pudo preparar la vista.") from error


# Va al final para que "/" no tape las rutas /api.
if (config.CARPETA_WEB / "index.html").exists():
    app.mount("/", StaticFiles(directory=config.CARPETA_WEB, html=True), name="web")
