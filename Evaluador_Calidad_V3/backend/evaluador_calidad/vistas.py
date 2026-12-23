"""Vistas de la primera hoja sin el texto doble, para compararlas en el visor. No cambian el puntaje.

Cada vista es un PDF nuevo de una hoja; el archivo original no se toca.
"""
import ctypes
import io

import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as c
from PIL import Image

from . import entrada
from .entrada import DocumentoInvalido

MODOS = ("auto", "texto", "campos", "todo", "imagen")
EDITABLES = (c.FPDF_ANNOT_FREETEXT, c.FPDF_ANNOT_WIDGET)  # las anotaciones que escriben texto
DPI_IMAGEN = 200


class _Caja:
    """El rectangulo de una anotacion, con la forma que esperan las funciones de `entrada`."""

    def __init__(self, limites):
        self.limites = limites

    def get_bounds(self):
        return self.limites


def _abrir(datos: bytes) -> pdfium.PdfDocument:
    try:
        doc = pdfium.PdfDocument(datos)
    except pdfium.PdfiumError as error:
        raise DocumentoInvalido("El PDF está dañado o protegido.") from error
    if len(doc) == 0:
        raise DocumentoInvalido("El documento no tiene páginas.")
    return doc


def _textos(pag) -> list:
    return list(pag.get_objects(filter=[c.FPDF_PAGEOBJ_TEXT]))


def _anotaciones(pag) -> list[tuple[int, _Caja]]:
    """(indice, caja) de los campos y cuadros de texto."""
    lista = []
    for i in range(c.FPDFPage_GetAnnotCount(pag.raw)):
        nota = c.FPDFPage_GetAnnot(pag.raw, i)
        rect = c.FS_RECTF()
        if c.FPDFAnnot_GetSubtype(nota) in EDITABLES and c.FPDFAnnot_GetRect(nota, ctypes.byref(rect)):
            lista.append((i, _Caja((rect.left, rect.bottom, rect.right, rect.top))))
        c.FPDFPage_CloseAnnot(nota)
    return lista


def _repetidos(datos: bytes) -> tuple[set[int], set[int]]:
    """Posiciones de los textos y anotaciones que caen encima de algo que ya esta en la imagen.

    Se analiza en una copia aparte porque dibujar sin texto modifica la pagina.
    """
    doc = _abrir(datos)
    try:
        pag = doc[0]
        escaneo = entrada._imagen_principal(pag)
        if escaneo is None:
            return set(), set()  # pagina digital: su texto es el contenido
        _, _, imagen, cobertura = escaneo
        textos, notas = _textos(pag), _anotaciones(pag)
        dpi = min(150, 72 * 1600 / max(pag.get_size()))
        forma = entrada._render(pag, dpi).shape
        debajo = (entrada._solo_imagen(pag, imagen, forma) if cobertura >= entrada.COBERTURA_ENTERA
                  else entrada._sin_texto(pag, textos, dpi))
        papel = float(np.median(debajo))

        def encima(objeto):
            return not entrada._sobre_blanco(pag, objeto, debajo, papel)

        # La misma regla que al medir: en un formulario (casi todo en lo blanco) se conservan los datos;
        # si no, la capa repite la imagen y se quita entera. El texto invisible no estorba.
        sobre = [encima(o) for o in textos]
        formulario = sum(sobre) < len(textos) / 2
        return ({i for i, o in enumerate(textos) if (sobre[i] or not formulario) and
                 c.FPDFTextObj_GetTextRenderMode(o.raw) != c.FPDF_TEXTRENDERMODE_INVISIBLE},
                {i for i, caja in notas if encima(caja)})
    finally:
        doc.close()


def _limpiar(doc, datos: bytes, modo: str) -> None:
    pag = doc[0]
    textos = _textos(pag)
    notas = [i for i, _ in _anotaciones(pag)]
    if modo in ("auto", "imagen"):
        repetidos, encima = _repetidos(datos)
        textos = [o for i, o in enumerate(textos) if i in repetidos]
        notas = [i for i in notas if i in encima]
    elif modo == "campos":
        textos = []
    elif modo == "texto":
        notas = []
    for indice in sorted(notas, reverse=True):
        c.FPDFPage_RemoveAnnot(pag.raw, indice)
    contenedores = []
    for objeto in textos:
        if objeto.container is not None:
            contenedores.append(objeto.container)
        pag.remove_obj(objeto)
    # Lo que va dentro de otro objeto (XObject) no se guarda al borrarlo: se quita el objeto entero
    # si ya no le queda nada que dibujar.
    for objeto in list(pag.get_objects(filter=[c.FPDF_PAGEOBJ_FORM], max_depth=1)):
        if contenedores and c.FPDFFormObj_CountObjects(objeto.raw) == 0:
            pag.remove_obj(objeto)
    pag.gen_content()


def vista(datos: bytes, modo: str = "auto") -> bytes:
    """PDF de una hoja con la primera pagina limpia segun `modo`."""
    if modo not in MODOS:
        raise DocumentoInvalido("Vista desconocida.")
    if b"%PDF-" not in datos[:1024]:
        raise DocumentoInvalido("Las vistas son solo para PDF: una imagen no tiene texto encimado.")
    with entrada._candado:
        doc = _abrir(datos)
        try:
            _limpiar(doc, datos, modo)
            for i in range(len(doc) - 1, 0, -1):
                doc.del_page(i)
            salida = io.BytesIO()
            doc.save(salida)
            if modo != "imagen":
                return salida.getvalue()
            limpio = _abrir(salida.getvalue())
            try:
                limpio.init_forms()
                pag = limpio[0]
                dpi = min(DPI_IMAGEN, 72 * 3000 / max(pag.get_size()))
                mapa = pag.render(scale=dpi / 72, may_draw_forms=True, rev_byteorder=True).to_numpy()
                imagen = Image.fromarray(mapa[..., :3].copy())
            finally:
                limpio.close()
            salida = io.BytesIO()
            imagen.save(salida, "PDF", resolution=dpi)
            return salida.getvalue()
        finally:
            doc.close()
