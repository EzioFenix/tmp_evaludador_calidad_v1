"""Evalua una hoja en gris: medidas, notas, puntaje y codigos de lo que falla."""
import numpy as np

from . import metricas, ocr, puntaje
from .config import Config


def evaluar(gris: np.ndarray, gris_ocr: np.ndarray, dpi: float | None, bitonal: bool,
            binaria: np.ndarray | None, cfg: Config, digital: bool = False) -> dict:
    # Lo primero: enderezar. Todo lo demas se mide sobre la hoja ya derecha.
    giro, cajas = ocr.orientar(gris_ocr) if cfg.ocr else (0, [])
    if giro:
        gris, gris_ocr, binaria = (None if x is None else np.ascontiguousarray(np.rot90(x, giro // 90))
                                   for x in (gris, gris_ocr, binaria))
    modo = "bitonal" if bitonal else "gris"
    hist = metricas.histograma(gris)
    expo = metricas.exposicion(gris, hist)
    if metricas.es_negra(expo):
        return {"puntaje": puntaje.MINIMO, "problemas": ["BLACK_PAGE"], "notas": {}, "calculo": None}
    if metricas.es_blanca(expo, hist):
        return {"puntaje": None, "problemas": ["BLANK_PAGE"], "notas": {}, "calculo": None}
    legible = ocr.leer(gris_ocr, cajas, cfg.ocr_lineas, cfg.ocr_conf_mala, cfg.ocr_conf_buena,
                       cfg.ocr_cob_mala, cfg.ocr_cob_buena) if cfg.ocr else None
    valores = {"dpi": dpi, "exposicion": expo, "lectura": legible,
               "nitidez": None if bitonal else metricas.nitidez(gris)[0],
               "encuadre": metricas.encuadre(gris, max(expo["p95"], 1.0)),
               "reflejos": None if bitonal or digital else metricas.reflejos(gris),
               "angulo": metricas.inclinacion(gris),
               "tinta": metricas.tinta_y_ruido(gris, binaria)}
    notas = puntaje.notas(valores, modo, digital)
    calculo = puntaje.explicar(notas, dpi)
    return {"giro": giro, "puntaje": calculo["puntaje"], "notas": notas, "calculo": calculo,
            "problemas": puntaje.problemas(valores, notas, modo, digital)}
