"""Evalua una pagina ya rasterizada: medidas, notas, puntaje, estado y codigos de problema."""
import time

import cv2
import numpy as np

from . import metricas, puntaje
from .config import Config


def modo_de(bgr: np.ndarray | None, bits: int) -> str:
    """bitonal por los bits de la imagen original; color por la saturacion."""
    if bits == 1:
        return "bitonal"
    if bgr is not None and bgr.ndim == 3:
        chica = cv2.resize(bgr, None, fx=0.125, fy=0.125, interpolation=cv2.INTER_AREA)
        saturacion = cv2.cvtColor(chica, cv2.COLOR_BGR2HSV)[..., 1]
        if (saturacion > 50).mean() > 0.02:
            return "color"
    return "gris"


def miniatura(imagen: np.ndarray, lado: int) -> bytes:
    f = lado / max(imagen.shape[:2])
    chica = cv2.resize(imagen, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    return cv2.imencode(".jpg", chica, [cv2.IMWRITE_JPEG_QUALITY, 70])[1].tobytes()


def evaluar(bgr: np.ndarray | None, gris: np.ndarray, dpi: float | None, bits: int,
            binaria_nativa: np.ndarray | None, cfg: Config, con_miniatura: bool) -> dict:
    """`gris` y `bgr` ya vienen a ~150 ppp; `binaria_nativa` solo en escaneos de 1 bit."""
    inicio = time.perf_counter()
    modo = modo_de(bgr, bits)
    hist = metricas.histograma(gris)
    expo = metricas.exposicion(gris, hist)
    salida = {"tipo": "escaneo", "modo": modo, "dpi": None if dpi is None else round(dpi),
              "alto": gris.shape[0], "ancho": gris.shape[1]}
    if con_miniatura:
        salida["miniatura"] = miniatura(bgr if bgr is not None else gris, cfg.miniatura)
    if metricas.es_negra(expo):
        salida.update(puntaje=0.0, estado="reject", problemas=["BLACK_PAGE"], notas={}, valores={})
    elif metricas.es_blanca(expo, hist):
        salida.update(tipo="blanca", puntaje=None, estado="blank", problemas=["BLANK_PAGE"],
                      notas={}, valores={})
    else:
        sharp, bloques = (None, 0) if modo == "bitonal" else metricas.nitidez(gris)
        valores = {"dpi": dpi, "exposicion": expo, "nitidez": sharp,
                   "encuadre": metricas.encuadre(gris, max(expo["p95"], 1.0)),
                   "angulo": metricas.inclinacion(gris),
                   "tinta": metricas.tinta_y_ruido(gris, binaria_nativa)}
        notas = puntaje.notas(valores, modo)
        puntos = puntaje.puntaje(notas, dpi)
        salida.update(puntaje=puntos, estado=puntaje.estado(puntos, cfg.umbral_ok, cfg.umbral_aviso),
                      problemas=puntaje.problemas(valores, notas, modo),
                      notas={k: None if x is None else round(x, 3) for k, x in notas.items()},
                      valores=_redondear({
                          "dpi": dpi, "papel_p95": expo["p95"], "contraste": expo["contraste"],
                          "nitidez": sharp, "tinta_borde_max": valores["encuadre"]["tinta_max"],
                          "sombra_borde_min": valores["encuadre"]["sombra_min"],
                          "angulo": valores["angulo"], "densidad_tinta": valores["tinta"]["densidad"],
                          "ruido": valores["tinta"]["ruido"]}))
    salida["ms"] = round((time.perf_counter() - inicio) * 1000, 1)
    return salida


def _redondear(d: dict) -> dict:
    return {k: None if v is None else round(float(v), 3) for k, v in d.items()}
