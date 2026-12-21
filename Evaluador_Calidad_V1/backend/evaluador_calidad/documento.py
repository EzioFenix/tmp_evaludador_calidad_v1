"""Evalua un archivo completo. Los PDF largos se reparten entre procesos (CPU)."""
import os
import statistics
import threading
import time
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np
import pypdfium2 as pdfium

from . import entrada, pagina as evaluador, pdf
from .config import Config
from .entrada import DocumentoInvalido

_pool: ProcessPoolExecutor | None = None
_candado = threading.Lock()


def _iniciar_trabajador() -> None:
    cv2.setNumThreads(1)  # cada proceso usa un nucleo: el reparto ya es por paginas


def _trabajo(datos: bytes, indices: list[int], cfg: Config, miniaturas: bool) -> list[dict]:
    doc = pdfium.PdfDocument(datos)
    try:
        return [pdf.evaluar_pagina(doc, i, cfg, miniaturas) for i in indices]
    finally:
        doc.close()


def _obtener_pool(cfg: Config) -> ProcessPoolExecutor:
    global _pool
    with _candado:
        if _pool is None:
            # "spawn" en todos los sistemas: igual en Windows, macOS y Linux.
            import multiprocessing
            _pool = ProcessPoolExecutor(cfg.procesos, multiprocessing.get_context("spawn"),
                                        initializer=_iniciar_trabajador)
        return _pool


def cerrar() -> None:
    global _pool
    with _candado:
        if _pool is not None:
            _pool.shutdown(wait=False, cancel_futures=True)
            _pool = None


def _paginas_pdf(datos: bytes, total: int, cfg: Config, miniaturas: bool) -> list[dict]:
    if total >= cfg.paralelo_desde and cfg.procesos > 1:
        try:
            pool = _obtener_pool(cfg)
            reparto = [list(range(k, total, cfg.procesos)) for k in range(cfg.procesos)]
            partes = [pool.submit(_trabajo, datos, r, cfg, miniaturas) for r in reparto if r]
            return sorted((p for f in partes for p in f.result()), key=lambda p: p["pagina"])
        except Exception:  # un pool roto no debe impedir evaluar: se sigue en este proceso
            cerrar()
    return _trabajo(datos, list(range(total)), cfg, miniaturas)


def _paginas_imagen(datos: bytes, cfg: Config, miniaturas: bool) -> list[dict]:
    paginas = []
    for numero, (matriz, declarado, bits) in enumerate(entrada.cuadros_imagen(datos, cfg), 1):
        alto, ancho = matriz.shape[:2]
        estimado = declarado is None
        # Sin resolucion declarada se supone que la imagen es una hoja de 11 pulgadas de largo.
        dpi = declarado or max(alto, ancho) / 11.0
        f = min(1.0, cfg.dpi_analisis / dpi, cfg.lado_max / max(alto, ancho))
        chica = cv2.resize(matriz, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else matriz
        gris = cv2.cvtColor(chica, cv2.COLOR_BGR2GRAY) if chica.ndim == 3 else chica
        binaria = None
        if bits == 1:
            _, binaria = cv2.threshold(matriz if matriz.ndim == 2 else gris, 0, 1,
                                       cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        resultado = evaluador.evaluar(chica if chica.ndim == 3 else None, gris, dpi, bits,
                                      binaria, cfg, miniaturas)
        paginas.append({"pagina": numero, "dpi_estimado": estimado} | resultado)
    return paginas


def evaluar(datos: bytes, nombre: str = "", cfg: Config | None = None,
            miniaturas: bool = False) -> dict:
    """Devuelve un dict serializable a JSON (las miniaturas son bytes JPEG)."""
    cfg = cfg or Config()
    inicio = time.perf_counter()
    info = entrada.clasificar(datos, cfg)
    if info.formato == "pdf":
        paginas = _paginas_pdf(datos, info.paginas, cfg, miniaturas)
    elif info.paginas:
        paginas = _paginas_imagen(datos, cfg, miniaturas)
    else:
        paginas = []
    medidas = [p for p in paginas if p["tipo"] == "escaneo" and p["puntaje"] is not None]
    peor = min(medidas, key=lambda p: p["puntaje"], default=None)
    puntos = None if peor is None else peor["puntaje"]
    avisos = list(info.avisos)
    if info.paginas and not medidas:
        avisos.append("No hay páginas escaneadas que evaluar (digitales, vacías o en blanco).")
    return {
        "archivo": nombre, "formato": info.formato, "paginas": info.paginas,
        "puntaje": puntos, "puntaje_medio": round(statistics.fmean(p["puntaje"] for p in medidas), 1)
        if medidas else None,
        "estado": "na" if peor is None else peor["estado"],
        "peor_pagina": None if peor is None else peor["pagina"],
        "problemas": [] if peor is None else peor["problemas"],
        "escaneadas": len(medidas), "paginas_detalle": paginas, "avisos": avisos,
        "milisegundos": round((time.perf_counter() - inicio) * 1000)}
