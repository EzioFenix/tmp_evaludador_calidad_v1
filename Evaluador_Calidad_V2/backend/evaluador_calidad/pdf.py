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


def quitar_texto(pag: pdfium.PdfPage) -> None:
    """Quita la capa de texto (OCR) para medir solo la imagen. No llega a textos dentro de XObjects."""
    for objeto in list(pag.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_TEXT], max_depth=1)):
        pag.remove_obj(objeto)


def _gris(pag: pdfium.PdfPage, dpi: float) -> np.ndarray:
    mapa = _render(pag, dpi, True)
    return mapa if mapa.ndim == 2 else cv2.cvtColor(mapa, cv2.COLOR_BGR2GRAY)


def evaluar_pagina(doc: pdfium.PdfDocument, indice: int, cfg: Config, con_miniatura: bool,
                   conservar_texto: bool = False) -> dict:
    """Evalua la pagina como imagen. Las digitales tambien: se rasterizan y se miden igual."""
    pag = doc[indice]
    try:
        tipo, principal, letras = clasificar(pag)
        base = {"pagina": indice + 1}
        if tipo == "vacia":
            return base | {"tipo": "vacia", "origen": "vacia", "puntaje": None, "estado": "na",
                           "semaforo": None, "etiqueta": None,
                           "problemas": [], "notas": {}, "valores": {}, "ms": 0,
                           "nota": "página vacía"}
        base["origen"] = tipo
        if tipo == "escaneo" and letras and not conservar_texto:
            quitar_texto(pag)
            base["capa_texto"] = True
        # Una pagina digital no tiene resolucion de escaneo: ese dato no se mide.
        bits = _bits(principal["objeto"]) if principal else 8
        dpi = principal["dpi"] if principal else None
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
        gris_ocr = None
        if cfg.ocr:
            gris_ocr = _gris(pag, min(dpi or cfg.ocr_dpi, cfg.ocr_dpi, 72 * cfg.ocr_lado_max / lado))
        resultado = evaluador.evaluar(bgr, gris, dpi, bits, binaria, cfg, con_miniatura, gris_ocr,
                                    digital=tipo == "digital")
        if "capa_texto" in base and resultado["tipo"] == "blanca":
            # Sin el texto no queda nada: el texto es el contenido, se vuelve a medir con el.
            pag.close()
            return evaluar_pagina(doc, indice, cfg, con_miniatura, conservar_texto=True)
        return base | resultado
    finally:
        pag.close()
