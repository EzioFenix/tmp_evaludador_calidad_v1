"""Escaneos sinteticos para las pruebas: texto sobre hoja carta con defectos controlados."""
import ctypes
import io

import cv2
import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import Image, ImageDraw, ImageFont

FRASES = ("El presente contrato se celebra entre las partes que se indican a continuacion y "
          "se obliga cada una a cumplir con las clausulas pactadas en este documento. ")


def hoja(dpi: int = 300, lineas: int = 40, desplazar: tuple[int, int] = (0, 0)) -> np.ndarray:
    """Hoja carta en gris (uint8): papel 245, tinta 25."""
    ancho, alto = round(8.5 * dpi), round(11 * dpi)
    imagen = Image.new("L", (ancho, alto), 245)
    dibujo = ImageDraw.Draw(imagen)
    letra = ImageFont.load_default(round(10.5 / 72 * dpi))
    margen, salto = round(dpi * 1.0), round(dpi * 0.22)
    for i in range(lineas):
        y = margen + i * salto + desplazar[1]
        if y > alto - margen:
            break
        dibujo.text((margen + desplazar[0], y), (FRASES * 2)[(i * 7) % 60:][:95], fill=25, font=letra)
    return np.asarray(imagen).copy()


def desenfocar(x, sigma):
    return cv2.GaussianBlur(x, (0, 0), sigma)


def girar(x, grados):
    alto, ancho = x.shape[:2]
    m = cv2.getRotationMatrix2D((ancho / 2, alto / 2), grados, 1.0)
    return cv2.warpAffine(x, m, (ancho, alto), borderValue=245)


def oscurecer(x, factor):
    return (x.astype(np.float32) * factor).clip(0, 255).astype(np.uint8)


def quemar(x, suma):
    return (x.astype(np.int16) + suma).clip(0, 255).astype(np.uint8)


def ruido(x, sigma, semilla=0):
    r = np.random.default_rng(semilla).normal(0, sigma, x.shape)
    return (x + r).clip(0, 255).astype(np.uint8)


def sal_y_pimienta(x, fraccion, semilla=0):
    r = np.random.default_rng(semilla).random(x.shape)
    y = x.copy()
    y[r < fraccion / 2] = 0
    y[r > 1 - fraccion / 2] = 255
    return y


def banda_oscura(x, lado="izquierda", ancho_fraccion=0.06):
    y, n = x.copy(), int(x.shape[1] * ancho_fraccion)
    if lado == "izquierda":
        y[:, :n] = 30
    else:
        y[:, -n:] = 30
    return y


def reflejo(x, cx=0.6, cy=0.4, radio=0.06, fuerza=200):
    """Mancha brillante (flash o luz directa): suma una gaussiana que satura el papel."""
    alto, ancho = x.shape[:2]
    yy, xx = np.mgrid[0:alto, 0:ancho]
    m = np.exp(-(((xx - cx * ancho) ** 2 + (yy - cy * alto) ** 2) / (2 * (radio * ancho) ** 2)))
    return np.clip(x.astype(np.float32) + fuerza * m, 0, 255).astype(np.uint8)


def reducir(x, dpi_origen, dpi_nuevo):
    """Simula un escaneo hecho a menos ppp: mismo papel, menos pixeles."""
    f = dpi_nuevo / dpi_origen
    return cv2.resize(x, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)


def binarizar(x):
    return cv2.threshold(x, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]


def en_color(x, tinte=(1.0, 0.97, 0.9)):
    return np.dstack([x * t for t in tinte]).clip(0, 255).astype(np.uint8)[..., ::-1].copy()


def pdf_de_imagenes(imagenes: list[np.ndarray], dpi: int, bitonal: bool = False) -> bytes:
    """Un PDF por escaneo: cada imagen ocupa su pagina entera, como en un escaner real."""
    hojas = []
    for x in imagenes:
        if x.ndim == 3:
            hojas.append(Image.fromarray(x[..., ::-1]))
        else:
            hojas.append(Image.fromarray(x).convert("1" if bitonal else "L"))
    salida = io.BytesIO()
    hojas[0].save(salida, "PDF", save_all=True, append_images=hojas[1:], resolution=dpi)
    return salida.getvalue()


def imagen_a_bytes(x: np.ndarray, formato="PNG", **opciones) -> bytes:
    salida = io.BytesIO()
    Image.fromarray(x[..., ::-1] if x.ndim == 3 else x).save(salida, formato, **opciones)
    return salida.getvalue()


def pdf_digital(texto: str = "Contrato de prueba") -> bytes:
    """PDF con texto y sin imagenes, armado a mano."""
    flujo = f"BT /F1 12 Tf 72 720 Td ({texto}) Tj ET".encode()
    objetos = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
               b"/Resources << /Font << /F1 5 0 R >> >> >>",
               b"<< /Length %d >>\nstream\n" % len(flujo) + flujo + b"\nendstream",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    cuerpo, posiciones = b"%PDF-1.4\n", []
    for i, o in enumerate(objetos, 1):
        posiciones.append(len(cuerpo))
        cuerpo += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(cuerpo)
    cuerpo += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objetos) + 1)
    cuerpo += b"".join(b"%010d 00000 n \n" % p for p in posiciones)
    return cuerpo + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (
        len(objetos) + 1, xref)


def con_texto(pdf: bytes, texto: str = "CAPA DE OCR " * 4, visible: bool = True, lineas: int = 30,
              tamano: float = 14, x: float = 40, y: float = 750) -> bytes:
    """Agrega una capa de texto encima de la primera pagina, como hace un programa de OCR."""
    doc = pdfium.PdfDocument(pdf)
    pag = doc[0]
    datos = (texto + "\0").encode("utf-16-le")
    cadena = (ctypes.c_ushort * (len(datos) // 2)).from_buffer_copy(datos)  # vive mientras se usa
    for i in range(lineas):
        objeto = pdfium_c.FPDFPageObj_NewTextObj(doc.raw, b"Helvetica", tamano)
        pdfium_c.FPDFText_SetText(objeto, cadena)
        pdfium_c.FPDFTextObj_SetTextRenderMode(
            objeto, pdfium_c.FPDF_TEXTRENDERMODE_FILL if visible else pdfium_c.FPDF_TEXTRENDERMODE_INVISIBLE)
        pdfium_c.FPDFPageObj_Transform(objeto, 1, 0, 0, 1, x, y - 24 * i)
        pdfium_c.FPDFPage_InsertObject(pag.raw, objeto)
    pag.gen_content()
    salida = io.BytesIO()
    doc.save(salida)
    return salida.getvalue()


def con_texto_anidado(pdf: bytes, **opciones) -> bytes:
    """Como con_texto, pero la capa va dentro de otro objeto (XObject) de la pagina."""
    vacio = pdfium.PdfDocument.new()
    vacio.new_page(612, 792)
    salida = io.BytesIO()
    vacio.save(salida)
    capa = pdfium.PdfDocument(con_texto(salida.getvalue(), **opciones))
    doc = pdfium.PdfDocument(pdf)
    pag = doc[0]
    pag.insert_obj(capa.page_as_xobject(0, doc).as_pageobject())
    pag.gen_content()
    salida = io.BytesIO()
    doc.save(salida)
    return salida.getvalue()
