"""Paginas de un PDF: distingue escaneos de paginas digitales y rasteriza solo lo necesario."""
import cv2
import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

from . import pagina as evaluador
from .config import Config

BITONALES = ("CCITTFaxDecode", "JBIG2Decode")


def _imagenes(pag: pdfium.PdfPage) -> list[dict]:
    """Imagenes de la pagina con su resolucion efectiva (pixeles / pulgadas que ocupan)."""
    ancho_pt, alto_pt = pag.get_size()
    lista = []
    for objeto in pag.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE]):
        izq, aba, der, arr = objeto.get_bounds()
        w, h = abs(der - izq), abs(arr - aba)
        if w < 1 or h < 1:
            continue
        px_w, px_h = objeto.get_px_size()
        cobertura = min(w, ancho_pt) * min(h, alto_pt) / (ancho_pt * alto_pt)
        lista.append({"objeto": objeto, "cobertura": cobertura,
                      "dpi": min(px_w / (w / 72), px_h / (h / 72))})
    return lista


def _bits(objeto) -> int:
    try:
        if any(f in BITONALES for f in objeto.get_filters()):
            return 1
        return 1 if objeto.get_metadata().bits_per_pixel == 1 else 8
    except Exception:
        return 8


def clasificar(pag: pdfium.PdfPage) -> tuple[str, dict | None, int]:
    """("escaneo" | "digital" | "vacia", imagen principal, caracteres de texto)."""
    imagenes = _imagenes(pag)
    texto = pag.get_textpage()
    try:
        letras = texto.count_chars()
    finally:
        texto.close()
    cobertura = sum(i["cobertura"] for i in imagenes)
    if cobertura >= 0.5 or (cobertura >= 0.2 and letras < 50):
        return "escaneo", max(imagenes, key=lambda i: i["cobertura"]), letras
    if not imagenes and letras == 0 and not list(pag.get_objects()):
        return "vacia", None, 0
    return "digital", None, letras


def _render(pag: pdfium.PdfPage, dpi: float, gris: bool) -> np.ndarray:
    mapa = pag.render(scale=dpi / 72, may_draw_forms=False, grayscale=gris)
    return mapa.to_numpy()


def evaluar_pagina(doc: pdfium.PdfDocument, indice: int, cfg: Config, con_miniatura: bool) -> dict:
    pag = doc[indice]
    try:
        tipo, principal, letras = clasificar(pag)
        base = {"pagina": indice + 1}
        if tipo != "escaneo":
            return base | {"tipo": tipo, "puntaje": None, "estado": "na", "problemas": [],
                           "notas": {}, "valores": {}, "ms": 0,
                           "nota": "página digital: no es un escaneo"
                                   if tipo == "digital" else "página vacía"}
        bits = _bits(principal["objeto"])
        dpi = principal["dpi"]
        lado = max(pag.get_size())
        dpi_analisis = min(cfg.dpi_analisis, 72 * cfg.lado_max / lado)
        binaria = None
        if bits == 1:
            # Las motas de un 1 bit solo se ven a su resolucion original.
            nativa = _render(pag, min(dpi, 300), True)
            nativa = nativa if nativa.ndim == 2 else cv2.cvtColor(nativa, cv2.COLOR_BGR2GRAY)
            _, binaria = cv2.threshold(nativa, 0, 1, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
            f = dpi_analisis / min(dpi, 300)
            gris = cv2.resize(nativa, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
            bgr = None
        else:
            bgr = _render(pag, dpi_analisis, False)
            bgr = bgr[..., :3] if bgr.ndim == 3 else bgr
            gris = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) if bgr.ndim == 3 else bgr
            bgr = bgr if bgr.ndim == 3 else None
        return base | evaluador.evaluar(bgr, gris, dpi, bits, binaria, cfg, con_miniatura)
    finally:
        pag.close()
