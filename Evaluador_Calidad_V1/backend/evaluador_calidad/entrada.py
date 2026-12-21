"""Valida el archivo y lo reparte en paginas que evaluar. El tipo se decide por el contenido."""
import io
import zipfile
from dataclasses import dataclass, field

import numpy as np
import pypdfium2 as pdfium
from PIL import Image, ImageOps, ImageSequence, UnidentifiedImageError

from .config import Config

FORMATOS_IMAGEN = {"PNG", "JPEG", "TIFF", "WEBP", "BMP", "GIF", "MPO"}


class DocumentoInvalido(ValueError):
    """Error atribuible al archivo recibido; el mensaje se puede mostrar al usuario."""


@dataclass
class Entrada:
    formato: str                      # pdf, docx, xlsx o el de la imagen
    paginas: int = 0                  # 0 en documentos digitales que no se evaluan
    avisos: list[str] = field(default_factory=list)


def clasificar(datos: bytes, cfg: Config) -> Entrada:
    if not datos:
        raise DocumentoInvalido("El archivo está vacío.")
    if len(datos) > cfg.max_mb * 1024 * 1024:
        raise DocumentoInvalido(f"El archivo supera {cfg.max_mb} MB.")
    if b"%PDF-" in datos[:1024]:
        return Entrada("pdf", _paginas_pdf(datos, cfg))
    if datos[:4] == b"PK\x03\x04":
        return _office(datos, cfg)
    return _imagen(datos, cfg)


def _limite(total: int, cfg: Config) -> int:
    if total == 0:
        raise DocumentoInvalido("El documento no tiene páginas.")
    if total > cfg.max_paginas:
        raise DocumentoInvalido(f"El documento tiene {total} páginas; máximo {cfg.max_paginas}.")
    return total


def _paginas_pdf(datos: bytes, cfg: Config) -> int:
    try:
        doc = pdfium.PdfDocument(datos)
    except pdfium.PdfiumError as error:
        if "password" in str(error).lower():
            raise DocumentoInvalido("El PDF está protegido con contraseña.") from error
        raise DocumentoInvalido("El PDF está dañado.") from error
    try:
        return _limite(len(doc), cfg)
    finally:
        doc.close()


def _office(datos: bytes, cfg: Config) -> Entrada:
    try:
        with zipfile.ZipFile(io.BytesIO(datos)) as z:
            nombres = set(z.namelist())
            if sum(i.file_size for i in z.infolist()) > 8 * cfg.max_mb * 1024 * 1024:
                raise DocumentoInvalido("El archivo es demasiado grande al descomprimir.")
    except zipfile.BadZipFile as error:
        raise DocumentoInvalido("El archivo está dañado.") from error
    formato = ("docx" if "word/document.xml" in nombres else
               "xlsx" if "xl/workbook.xml" in nombres else None)
    if formato is None:
        raise DocumentoInvalido("El ZIP no es un documento DOCX ni XLSX.")
    return Entrada(formato, 0, [f"Es un {formato.upper()}: un documento digital, no un escaneo. "
                                "No hay calidad de escaneo que medir."])


def _imagen(datos: bytes, cfg: Config) -> Entrada:
    try:
        imagen = Image.open(io.BytesIO(datos))
        if imagen.format not in FORMATOS_IMAGEN:
            raise DocumentoInvalido("Formato no admitido. Usa PDF, DOCX, XLSX o una imagen.")
        if imagen.width * imagen.height > cfg.max_pixeles:
            raise DocumentoInvalido("La imagen es demasiado grande.")
        formato = "jpeg" if imagen.format == "MPO" else imagen.format.lower()
        total = getattr(imagen, "n_frames", 1) if formato == "tiff" else 1
        return Entrada(formato, _limite(total, cfg))
    except DocumentoInvalido:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise DocumentoInvalido("Formato no admitido o imagen dañada.") from error


def cuadros_imagen(datos: bytes, cfg: Config):
    """(arreglo BGR o gris, dpi declarado o None, bits por pixel) de cada cuadro."""
    imagen = Image.open(io.BytesIO(datos))
    for numero, cuadro in enumerate(ImageSequence.Iterator(imagen)):
        if numero >= cfg.max_paginas:
            break
        cuadro = ImageOps.exif_transpose(cuadro)
        bits = 1 if cuadro.mode == "1" else 8
        dpi = cuadro.info.get("dpi") or imagen.info.get("dpi")
        # 72 y 96 son los valores "de relleno" de camaras y programas: no dicen nada.
        declarado = float(min(dpi)) if dpi and float(min(dpi)) > 96 else None
        if cuadro.mode in ("1", "L"):
            yield np.asarray(cuadro.convert("L")), declarado, bits
            continue
        rgba = cuadro.convert("RGBA")
        plano = Image.new("RGB", rgba.size, "white")
        plano.paste(rgba, mask=rgba.getchannel("A"))
        yield np.asarray(plano)[..., ::-1].copy(), declarado, bits
