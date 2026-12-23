"""Valida el archivo y saca SOLO la primera hoja, en gris. El tipo se decide por el contenido."""
import ctypes
import io
import threading
import zipfile
from dataclasses import dataclass

import cv2
import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import Image, ImageOps, UnidentifiedImageError

from .config import Config

FORMATOS_IMAGEN = {"PNG", "JPEG", "TIFF", "WEBP", "BMP", "GIF", "MPO"}
ENCIMADO_MINIMO = 0.005  # fraccion de la hoja bajo texto repetido: con medio renglon doble ya se nota
COBERTURA_ENTERA = 0.8   # con una imagen asi de grande, ella sola es el escaneo
_candado = threading.Lock()  # PDFium no admite llamadas simultaneas
BITONALES = ("CCITTFaxDecode", "JBIG2Decode")


class DocumentoInvalido(ValueError):
    """Error atribuible al archivo recibido; el mensaje se puede mostrar al usuario."""


@dataclass
class Hoja:
    gris: np.ndarray | None             # None: no hay nada que medir (vacia)
    gris_ocr: np.ndarray | None = None
    dpi: float | None = None            # None: pagina digital
    bitonal: bool = False
    binaria: np.ndarray | None = None   # a resolucion original, para contar motas
    digital: bool = False
    encimado: bool = False              # la capa de texto se ve encima del escaneo


def primera_hoja(datos: bytes, cfg: Config) -> Hoja:
    if not datos:
        raise DocumentoInvalido("El archivo está vacío.")
    if len(datos) > cfg.max_mb * 1024 * 1024:
        raise DocumentoInvalido(f"El archivo supera {cfg.max_mb} MB.")
    if b"%PDF-" in datos[:1024]:
        return _pdf(datos, cfg)
    if datos[:4] == b"PK\x03\x04":
        _office(datos)
    return _imagen(datos, cfg)


def _office(datos: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(datos)) as z:
            nombres = set(z.namelist())
    except zipfile.BadZipFile as error:
        raise DocumentoInvalido("El archivo está dañado.") from error
    if nombres & {"word/document.xml", "xl/workbook.xml"}:
        raise DocumentoInvalido("Es un Word o Excel, no un escaneo: no hay nada que revisar.")
    raise DocumentoInvalido("Formato no admitido. Usa PDF o una imagen.")


def _render(pag: pdfium.PdfPage, dpi: float) -> np.ndarray:
    """La pagina con formularios y anotaciones, como en un visor."""
    mapa = pag.render(scale=dpi / 72, may_draw_forms=True, draw_annots=True, grayscale=True).to_numpy()
    return mapa.reshape(mapa.shape[:2]).copy()  # un solo canal


def _imagen_principal(pag: pdfium.PdfPage) -> tuple[float, bool, object, float] | None:
    """(ppp, es de 1 bit, objeto, cobertura) de la imagen del escaneo; None si la pagina es digital."""
    ancho_pt, alto_pt = pag.get_size()
    imagenes = []
    for objeto in pag.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE]):
        izq, aba, der, arr = objeto.get_bounds()
        w, h = abs(der - izq), abs(arr - aba)
        if w >= 1 and h >= 1:
            cobertura = min(w, ancho_pt) * min(h, alto_pt) / (ancho_pt * alto_pt)
            imagenes.append((cobertura, w, h, objeto))
    if not imagenes:
        return None
    texto = pag.get_textpage()
    letras = texto.count_chars()
    texto.close()
    total = sum(i[0] for i in imagenes)
    if not (total >= 0.5 or (total >= 0.2 and letras < 50)):
        return None
    cobertura, w, h, objeto = max(imagenes, key=lambda i: i[0])
    px_w, px_h = objeto.get_px_size()
    try:
        un_bit = any(f in BITONALES for f in objeto.get_filters()) or objeto.get_metadata().bits_per_pixel == 1
    except Exception:
        un_bit = False
    return min(px_w / (w / 72), px_h / (h / 72)), un_bit, objeto, cobertura


def _pdf(datos: bytes, cfg: Config) -> Hoja:
    with _candado:
        try:
            doc = pdfium.PdfDocument(datos)
        except pdfium.PdfiumError as error:
            if "password" in str(error).lower():
                raise DocumentoInvalido("El PDF está protegido con contraseña.") from error
            raise DocumentoInvalido("El PDF está dañado.") from error
        try:
            if len(doc) == 0:
                raise DocumentoInvalido("El documento no tiene páginas.")
            doc.init_forms()  # antes de abrir la pagina; sin esto los campos de formulario no se dibujan
            return _primera_pagina(doc[0], cfg)
        finally:
            doc.close()


def _caja(pag: pdfium.PdfPage, objeto, forma: tuple[int, int]) -> tuple[int, int, int, int]:
    """(x0, x1, y0, y1) en pixeles de un objeto sobre la pagina dibujada con esa forma."""
    alto, ancho = forma
    izq, aba, der, arr = objeto.get_bounds()
    xs, ys = [], []
    for x, y in ((izq, aba), (der, arr)):
        px, py = ctypes.c_int(), ctypes.c_int()
        pdfium_c.FPDF_PageToDevice(pag.raw, 0, 0, ancho, alto, 0, x, y, px, py)
        xs.append(px.value)
        ys.append(py.value)
    return min(xs), max(xs), min(ys), max(ys)


def _solo_imagen(pag: pdfium.PdfPage, objeto, forma: tuple[int, int]) -> np.ndarray:
    """La imagen del escaneo puesta en su sitio sobre una hoja blanca, sin dibujar la pagina.

    Asi el texto que venga encima no puede colarse, sea cual sea el sistema o la fuente.
    """
    mapa = objeto.get_bitmap(render=True).to_numpy()
    if mapa.ndim == 3 and mapa.shape[2] == 4:  # transparencia sobre blanco
        alfa = mapa[..., 3:] / 255.0
        mapa = (mapa[..., :3] * alfa + 255 * (1 - alfa)).astype(np.uint8)
    if mapa.ndim == 3:
        mapa = mapa[..., 0] if mapa.shape[2] == 1 else cv2.cvtColor(mapa, cv2.COLOR_BGR2GRAY)
    mapa = np.ascontiguousarray(np.rot90(mapa, -pag.get_rotation() // 90))
    x0, x1, y0, y1 = _caja(pag, objeto, forma)
    mapa = cv2.resize(mapa, (max(1, x1 - x0), max(1, y1 - y0)), interpolation=cv2.INTER_AREA)
    hoja = np.full(forma, 255, np.uint8)
    cx, cy = max(0, x0), max(0, y0)
    recorte = mapa[cy - y0:max(0, min(y1, forma[0]) - y0), cx - x0:max(0, min(x1, forma[1]) - x0)]
    hoja[cy:cy + recorte.shape[0], cx:cx + recorte.shape[1]] = recorte
    return hoja


def _sobre_blanco(pag: pdfium.PdfPage, objeto, imagen: np.ndarray, papel: float) -> bool:
    """True si debajo de ese texto la imagen no tiene nada: es contenido propio, no un duplicado."""
    x0, x1, y0, y1 = _caja(pag, objeto, imagen.shape)
    borde = (y1 - y0) // 5  # sin las orillas: ahi suele pasar la raya de un formulario
    zona = imagen[max(0, y0 + borde):max(0, y1 - borde), max(0, x0):max(0, x1)]
    return zona.size > 0 and float((zona < papel - 60).mean()) < 0.02


def _area(pag: pdfium.PdfPage, objetos: list, forma: tuple[int, int]) -> float:
    """Fraccion de la hoja que ocupan las cajas de esos objetos."""
    total = 0
    for objeto in objetos:
        x0, x1, y0, y1 = _caja(pag, objeto, forma)
        total += max(0, x1 - x0) * max(0, y1 - y0)
    return total / (forma[0] * forma[1])


def _primera_pagina(pag: pdfium.PdfPage, cfg: Config) -> Hoja:
    """Se mide la hoja limpia: sin el texto (OCR) que repite lo que ya esta en la imagen."""
    objetivo = min(cfg.dpi_analisis, 72 * cfg.lado_max / max(pag.get_size()))
    escaneo = _imagen_principal(pag)
    if escaneo is None:
        vista = _render(pag, objetivo)
        if not list(pag.get_objects()) and vista.min() == vista.max():
            return Hoja(None)
        return Hoja(vista, vista, digital=True)
    dpi, un_bit, imagen, cobertura = escaneo
    # En 1 bit se dibuja a la resolucion original (ahi se ven las motas) y se reduce despues.
    dibujar = min(dpi, 300) if un_bit else objetivo
    vista = _render(pag, dibujar)
    limpia, encimado = vista, False
    textos = list(pag.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_TEXT]))
    if textos:
        entera = cobertura >= COBERTURA_ENTERA
        debajo = _solo_imagen(pag, imagen, vista.shape) if entera else _sin_texto(pag, textos, dibujar)
        papel = float(np.median(debajo))
        propios = [o for o in textos if _sobre_blanco(pag, o, debajo, papel)]
        # Casi todo el texto en lo blanco (datos de un formulario) es contenido y se ve; si no, se quita.
        limpia = vista if len(propios) > len(textos) / 2 else debajo
        # El resto cae encima de lo que ya esta en la imagen: en un visor se ve doble, en los dos casos.
        repetidos = [o for o in textos if o not in propios and
                     pdfium_c.FPDFTextObj_GetTextRenderMode(o.raw) != pdfium_c.FPDF_TEXTRENDERMODE_INVISIBLE]
        encimado = _area(pag, repetidos, vista.shape) > ENCIMADO_MINIMO
    hoja = _escaneo(limpia, dpi, un_bit, dibujar, objetivo)
    hoja.encimado = encimado
    return hoja


def _sin_texto(pag: pdfium.PdfPage, textos: list, dpi: float) -> np.ndarray:
    """Para paginas armadas con varias imagenes: se dibuja todo con el texto invisible."""
    for objeto in textos:
        pdfium_c.FPDFTextObj_SetTextRenderMode(objeto.raw, pdfium_c.FPDF_TEXTRENDERMODE_INVISIBLE)
    return _render(pag, dpi)


def _escaneo(limpia: np.ndarray, dpi: float, un_bit: bool, dibujada: float, objetivo: float) -> Hoja:
    binaria = None
    if un_bit:
        _, binaria = cv2.threshold(limpia, 0, 1, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        f = objetivo / dibujada
        limpia = cv2.resize(limpia, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    # El OCR no gana nada con pixeles inventados: nunca se lee por encima de los ppp del escaneo.
    gris_ocr = limpia
    if dpi < objetivo:
        gris_ocr = cv2.resize(limpia, None, fx=dpi / objetivo, fy=dpi / objetivo, interpolation=cv2.INTER_AREA)
    return Hoja(limpia, gris_ocr, dpi, un_bit, binaria)


def _imagen(datos: bytes, cfg: Config) -> Hoja:
    try:
        imagen = Image.open(io.BytesIO(datos))
        if imagen.format not in FORMATOS_IMAGEN:
            raise DocumentoInvalido("Formato no admitido. Usa PDF o una imagen.")
        if imagen.width * imagen.height > cfg.max_pixeles:
            raise DocumentoInvalido("La imagen es demasiado grande.")
        cuadro = ImageOps.exif_transpose(imagen)  # solo el primer cuadro
        un_bit = cuadro.mode == "1"
        dpi = cuadro.info.get("dpi") or imagen.info.get("dpi")
        if cuadro.mode in ("1", "L"):
            gris = np.asarray(cuadro.convert("L"))
        else:
            rgba = cuadro.convert("RGBA")
            plano = Image.new("RGB", rgba.size, "white")
            plano.paste(rgba, mask=rgba.getchannel("A"))
            gris = np.asarray(plano.convert("L"))
    except DocumentoInvalido:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise DocumentoInvalido("Formato no admitido o imagen dañada.") from error
    # 72 y 96 son valores "de relleno"; sin dato se supone una hoja de 11 pulgadas de largo.
    declarado = float(min(dpi)) if dpi and float(min(dpi)) > 96 else None
    dpi = declarado or max(gris.shape) / 11.0
    f = min(1.0, cfg.dpi_analisis / dpi, cfg.lado_max / max(gris.shape))
    chica = cv2.resize(gris, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else gris
    binaria = None
    if un_bit:
        _, binaria = cv2.threshold(gris, 0, 1, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    return Hoja(chica, chica, dpi, un_bit, binaria)
