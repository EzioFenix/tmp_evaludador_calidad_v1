"""Evalua un archivo: solo su primera hoja."""
import time

from . import entrada, mensajes, pagina, puntaje
from .config import Config


def evaluar(datos: bytes, nombre: str = "", cfg: Config | None = None) -> dict:
    cfg = cfg or Config()
    inicio = time.perf_counter()
    hoja = entrada.primera_hoja(datos, cfg)
    if hoja.gris is None:
        medida = {"puntaje": None, "problemas": ["BLANK_PAGE"], "notas": {}, "calculo": None}
    else:
        medida = pagina.evaluar(hoja.gris, hoja.gris_ocr, hoja.dpi, hoja.bitonal, hoja.binaria, cfg, hoja.digital)
    medida["encimado"] = hoja.encimado
    puntos, estado, semaforo = medida["puntaje"], "na", None
    if puntos is not None:
        puntos = round(puntos)  # se decide con el mismo numero que se muestra
        if hoja.encimado:       # en un visor se ve doble: nunca llega a verde
            puntos = min(puntos, round(cfg.umbral_ok) - 1)
        estado = puntaje.estado(puntos, cfg.umbral_ok, cfg.umbral_aviso)
        semaforo = puntaje.SEMAFORO[estado][0]
    return {"archivo": nombre, "puntaje": puntos, "estado": estado, "semaforo": semaforo,
            "texto": mensajes.resumen(medida, estado),
            "milisegundos": round((time.perf_counter() - inicio) * 1000)}
