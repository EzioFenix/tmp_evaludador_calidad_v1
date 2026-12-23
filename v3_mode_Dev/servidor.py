"""API del modo dev. Usa el motor de ../Evaluador_Calidad_V3 tal cual, y además cuenta qué hizo."""
import logging
import os
import sys
import traceback
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler
from pathlib import Path

AQUI = Path(__file__).resolve().parent
V3 = AQUI.parent / "Evaluador_Calidad_V3"
sys.path.insert(0, str(V3 / "backend"))

try:  # la misma escala que producción; antes de importar el motor, que la lee del entorno
    from dotenv import load_dotenv
    load_dotenv(V3 / ".env", encoding="utf-8-sig")
except ImportError:
    pass

from fastapi import FastAPI, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from evaluador_calidad import Config, DocumentoInvalido, mensajes, ocr, puntaje

import traza
import visuales

PUERTO = int(os.getenv("CALIDAD_DEV_PUERTO", "8002"))  # distinto al de producción: pueden correr a la vez
log = logging.getLogger("dev")


def _configurar_log() -> None:
    """Consola y logs/dev.log. Ahí van medidas y tiempos, nunca el texto de los documentos."""
    if log.handlers:
        return
    (AQUI / "logs").mkdir(exist_ok=True)
    formato = logging.Formatter("%(asctime)s %(levelname)-7s %(message)s")
    for destino in (logging.StreamHandler(),
                    RotatingFileHandler(AQUI / "logs" / "dev.log", maxBytes=2_000_000, backupCount=3,
                                        encoding="utf-8")):
        destino.setFormatter(formato)
        log.addHandler(destino)
    log.setLevel(logging.DEBUG)


@asynccontextmanager
async def ciclo(app: FastAPI):
    _configurar_log()
    if Config().ocr:
        ocr.preparar()
    log.info("modo dev listo; configuración: %s", Config())
    yield


traza.instalar()
app = FastAPI(title="Revisor de escaneos - modo dev", lifespan=ciclo)


@app.middleware("http")
async def sin_cache(peticion, siguiente):
    respuesta = await siguiente(peticion)
    respuesta.headers["Cache-Control"] = "no-cache"
    return respuesta


def _jsonable(x):
    """Los valores crudos traen números de NumPy; JSON no los entiende."""
    if isinstance(x, dict):
        return {k: _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    if hasattr(x, "item"):
        x = x.item()
    return round(x, 4) if isinstance(x, float) else x


def _tabla(medida: dict | None) -> list[dict]:
    """Cada nota de imagen con su peso y los puntos que (aprox.) le quita a la hoja."""
    if not medida or not medida.get("calculo"):
        return []
    return [{"nota": nombre, "valor": None if valor is None else round(float(valor), 3),
             "peso": puntaje.PESOS.get(nombre),
             "resta": None if valor is None or nombre == "lectura"
             else round(float(mensajes._costo(nombre, medida)), 1)}
            for nombre, valor in medida["notas"].items()]


def informe(datos: bytes, t: traza.Traza) -> dict:
    medida = t.datos.get("medida")
    try:
        vistas = visuales.dibujar(datos, t)
    except Exception:  # si no se puede dibujar, el resto del informe igual sirve
        log.exception("No se pudieron dibujar las vistas")
        t.anotar("ERROR al dibujar:\n" + traceback.format_exc())
        vistas = []
    lineas = [{"n": i, **linea} for i, linea in sorted(t.lineas.items())]
    return _jsonable({"log": t.eventos, "tiempos": t.pasos, "vistas": vistas, "lineas": lineas,
                      "detectadas": len(t.datos.get("cajas") or []),
                      "codigos": medida["problemas"] if medida else [],
                      "calculo": medida["calculo"] if medida else None, "notas": _tabla(medida),
                      "valores": t.datos.get("valores")})


@app.get("/api/salud")
def salud() -> dict:
    return {"estado": "ok", "modo": "dev"}


@app.post("/api/evaluar")
def evaluar_archivo(archivo: UploadFile):
    cfg = Config()
    limite = cfg.max_mb * 1024 * 1024
    datos = archivo.file.read(limite + 1)
    if len(datos) > limite:
        return JSONResponse({"detail": f"El archivo supera {cfg.max_mb} MB."}, 413)
    nombre = archivo.filename or ""
    resultado, t, error = traza.revisar(datos, nombre, cfg)
    for evento in t.eventos:
        log.debug("%s | %s", nombre, evento.strip())
    if error is None:
        return {**resultado, "dev": informe(datos, t)}
    conocido = isinstance(error, DocumentoInvalido)
    if not conocido:
        log.error("Fallo al evaluar %s", nombre, exc_info=error)
        t.eventos += "".join(traceback.format_exception(error)).splitlines()
    return JSONResponse({"detail": str(error) if conocido else f"{type(error).__name__}: {error}",
                         "dev": {"log": t.eventos}}, 422 if conocido else 500)


app.mount("/", StaticFiles(directory=AQUI / "static", html=True), name="web")
