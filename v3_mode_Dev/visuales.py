"""Dibuja sobre la hoja lo que el motor vio. Devuelve imágenes como data URL."""
import base64
import io

import cv2
import numpy as np
import pypdfium2 as pdfium
from PIL import Image, ImageOps

from evaluador_calidad import entrada, metricas, ocr, puntaje

LADO = 1100
VERDE, AMBAR, ROJO, GRIS, AZUL = (74, 163, 22), (6, 119, 217), (38, 38, 220), (150, 150, 150), (235, 99, 37)


def _color(gris: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(gris, cv2.COLOR_GRAY2BGR)


def _url(bgr: np.ndarray) -> str:
    f = min(1.0, LADO / max(bgr.shape[:2]))
    if f < 1:
        bgr = cv2.resize(bgr, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    ok, jpg = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, 82])
    return "data:image/jpeg;base64," + base64.b64encode(jpg.tobytes()).decode()


def original(datos: bytes) -> np.ndarray:
    """La primera hoja como la mostraría un visor (con texto encimado, sin enderezar)."""
    if b"%PDF-" in datos[:1024]:
        with entrada._candado:
            doc = pdfium.PdfDocument(datos)
            try:
                doc.init_forms()
                pag = doc[0]
                mapa = pag.render(scale=min(100 / 72, LADO / max(pag.get_size())), may_draw_forms=True,
                                  draw_annots=True).to_numpy()
                return np.ascontiguousarray(mapa[..., :3])
            finally:
                doc.close()
    imagen = ImageOps.exif_transpose(Image.open(io.BytesIO(datos))).convert("RGB")
    imagen.thumbnail((LADO, LADO))
    return np.ascontiguousarray(np.asarray(imagen)[..., ::-1])


def _lineas(traza) -> np.ndarray:
    """Cajas del detector: el color dice qué tan bien se leyó cada línea."""
    lienzo = _color(traza.datos["gris_ocr"])
    for i, caja in enumerate(traza.datos["cajas"]):
        linea = traza.lineas.get(i)
        if linea is None:
            color, etiqueta = (AZUL if i in traza.utiles else GRIS), ""
        else:
            c = linea["confianza"]
            color = VERDE if c >= 0.9 else AMBAR if c > 0.5 else ROJO
            etiqueta = f"{c:.2f}"
        puntos = np.asarray(caja, np.int32)
        cv2.polylines(lienzo, [puntos], True, color, 2)
        if etiqueta:
            x, y = puntos.min(axis=0)
            cv2.putText(lienzo, etiqueta, (int(x), max(10, int(y) - 2)), cv2.FONT_HERSHEY_SIMPLEX,
                        0.4, color, 1, cv2.LINE_AA)
    return lienzo


def mapa_cobertura(gris: np.ndarray, cajas: list) -> tuple[np.ndarray, np.ndarray]:
    """(bloques con contenido, bloques cubiertos por una línea). Misma cuenta que `ocr._cobertura`."""
    mascara = np.zeros(gris.shape, np.uint8)
    for caja in cajas:
        cv2.fillPoly(mascara, [np.asarray(caja, np.int32)], 1)
    mascara = cv2.dilate(mascara, np.ones((15, 15), np.uint8))
    bh, bw = gris.shape[0] // ocr.FILAS, gris.shape[1] // ocr.COLUMNAS
    forma = (ocr.FILAS, bh, ocr.COLUMNAS, bw)
    recorte = (slice(bh * ocr.FILAS), slice(bw * ocr.COLUMNAS))
    contenido = gris[recorte].astype(np.float32).reshape(forma).std(axis=(1, 3)) > ocr.CONTENIDO
    cubierto = mascara[recorte].reshape(forma).mean(axis=(1, 3)) > 0.3
    return contenido, contenido & cubierto


def _pintar_bloques(lienzo: np.ndarray, filas: int, columnas: int, color_de, texto_de=None) -> np.ndarray:
    bh, bw = lienzo.shape[0] // filas, lienzo.shape[1] // columnas
    capa = lienzo.copy()
    for f in range(filas):
        for c in range(columnas):
            color = color_de(f, c)
            if color:
                cv2.rectangle(capa, (c * bw, f * bh), ((c + 1) * bw - 1, (f + 1) * bh - 1), color, -1)
    salida = cv2.addWeighted(capa, 0.35, lienzo, 0.65, 0)
    if texto_de:
        for f in range(filas):
            for c in range(columnas):
                if texto := texto_de(f, c):
                    cv2.putText(salida, texto, (c * bw + 4, f * bh + 16), cv2.FONT_HERSHEY_SIMPLEX,
                                0.45, (0, 0, 0), 1, cv2.LINE_AA)
    return salida


def _cobertura(traza) -> np.ndarray:
    gris = traza.datos["gris_ocr"]
    utiles = [traza.datos["cajas"][i] for i in traza.utiles]
    contenido, cubierto = mapa_cobertura(gris, utiles)
    return _pintar_bloques(_color(gris), ocr.FILAS, ocr.COLUMNAS,
                           lambda f, c: (VERDE if cubierto[f, c] else ROJO) if contenido[f, c] else None)


def mapa_nitidez(gris: np.ndarray) -> np.ndarray:
    """Nitidez de cada bloque (NaN sin contenido). Misma cuenta que `metricas.nitidez`."""
    filas, columnas = metricas.FILAS, metricas.COLUMNAS
    bh, bw = gris.shape[0] // filas, gris.shape[1] // columnas
    g = gris[:bh * filas, :bw * columnas].astype(np.float32)
    lap = cv2.Laplacian(g, cv2.CV_32F, ksize=3)

    def por_bloque(x):
        return x.reshape(filas, bh, columnas, bw).transpose(0, 2, 1, 3).reshape(filas, columnas, -1)

    var_g, var_l = por_bloque(g).var(axis=2), por_bloque(lap).var(axis=2)
    return np.where(var_g > 15 ** 2, var_l / (var_g + 25.0), np.nan)


def _nitidez(gris: np.ndarray) -> np.ndarray:
    notas = mapa_nitidez(gris)

    def color(f, c):
        if np.isnan(notas[f, c]):
            return None
        n = puntaje.r("nitidez", float(notas[f, c]))
        return VERDE if n >= 0.8 else AMBAR if n >= 0.5 else ROJO

    return _pintar_bloques(_color(gris), metricas.FILAS, metricas.COLUMNAS, color,
                           lambda f, c: None if np.isnan(notas[f, c]) else f"{notas[f, c]:.1f}")


def _reflejos_y_bordes(traza) -> np.ndarray:
    gris, valores = traza.datos["gris"], traza.datos["valores"]
    lienzo = _color(gris)
    alto, ancho = gris.shape
    fh, fw = max(2, int(alto * metricas.FRANJA)), max(2, int(ancho * metricas.FRANJA))
    franjas = {"arriba": ((0, 0), (ancho - 1, fh)), "abajo": ((0, alto - fh), (ancho - 1, alto - 1)),
               "izquierda": ((0, 0), (fw, alto - 1)), "derecha": ((ancho - fw, 0), (ancho - 1, alto - 1))}
    encuadre = valores["encuadre"]
    for lado, (a, b) in franjas.items():
        mal = encuadre["tinta"][lado] > 0.07 or encuadre["sombra"][lado] < 0.75
        cv2.rectangle(lienzo, a, b, ROJO if mal else VERDE, 2)
    for x0, y0, x1, y1 in (valores.get("reflejos") or {}).get("rectangulos", []):
        cv2.rectangle(lienzo, (int(x0 * ancho), int(y0 * alto)), (int(x1 * ancho), int(y1 * alto)), AMBAR, 3)
    return lienzo


def dibujar(datos: bytes, traza) -> list[dict]:
    """Las vistas que se puedan hacer con lo que alcanzó a capturarse."""
    d = traza.datos
    hoja = d.get("hoja")
    vistas = [("Original", "La primera hoja como la mostraría un visor.", lambda: original(datos))]
    if hoja is not None and hoja.gris is not None and "gris" in d:
        vistas.append(("Lo que se mide", "En gris, sin texto encimado y ya enderezada.",
                       lambda: _color(d["gris"])))
    if "gris_ocr" in d and d.get("cajas"):
        vistas.append(("Líneas leídas", "Verde: clara. Ámbar: dudosa. Rojo: no se lee. "
                       "Azul: detectada pero fuera de la muestra. Gris: muy chica.", lambda: _lineas(traza)))
        vistas.append(("Cobertura", "Bloques con contenido. Verde: dentro de una línea detectada. "
                       "Rojo: el detector no la vio.", lambda: _cobertura(traza)))
    if "gris" in d and "valores" in d:
        if d["valores"]["nitidez"] is not None:
            vistas.append(("Nitidez", "Nitidez por bloque; el puntaje usa el percentil 75.",
                           lambda: _nitidez(d["gris"])))
        vistas.append(("Reflejos y bordes", "Ámbar: brillos. Marco rojo: borde con tinta o sombra.",
                       lambda: _reflejos_y_bordes(traza)))
    return [{"titulo": titulo, "nota": nota, "imagen": _url(hacer())} for titulo, nota, hacer in vistas]
