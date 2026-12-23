"""Que parte del texto se puede leer (0 a 1): RapidOCR con PP-OCRv6 tiny (ONNX, CPU).

    legibilidad = lectura de las lineas  x  cobertura

- lectura: se detectan las lineas y se reconoce una muestra pareja por tamano de letra.
- giro: antes de medir nada se endereza la hoja si viene de lado o de cabeza.
- cobertura: el detector no encuentra el texto muy borroso; se mira que parte de lo que tiene
  contenido quedo dentro de alguna linea detectada.
"""
import os
import threading
from pathlib import Path

import cv2
import numpy as np

MODELOS = Path(os.getenv("CALIDAD_MODELOS", Path(__file__).resolve().parents[1] / "modelos"))
ALTO_MINIMO = 8               # px: recortes menores suelen ser rayas o motas
FILAS, COLUMNAS = 30, 24      # cuadricula de la cobertura
CONTENIDO = 10                # desviacion tipica minima de un bloque con contenido

GIRO_LINEAS = 9               # lineas con las que se decide si esta de cabeza
GIRO_DESEMPATE, GIRO_MARGEN = 6, 0.08
CLARO_BUENO, CLARO_MALO = 0.97, 0.1  # con esto en el primer paso ya no hace falta leer mas

_motor = None
_candado = threading.Lock()   # RapidOCR guarda estado entre llamadas


def _obtener_motor():
    global _motor
    if _motor is None:
        from rapidocr import ModelType, OCRVersion, RapidOCR

        MODELOS.mkdir(parents=True, exist_ok=True)
        _motor = RapidOCR(params={
            "Global.model_root_dir": str(MODELOS), "Global.log_level": "error",
            "Det.ocr_version": OCRVersion.PPOCRV6, "Det.model_type": ModelType.TINY,
            "Rec.ocr_version": OCRVersion.PPOCRV6, "Rec.model_type": ModelType.TINY})
    return _motor


def preparar() -> None:
    """Carga los modelos por adelantado para que el primer archivo no espere."""
    with _candado:
        _obtener_motor()


def rampa(x: float, malo: float, bueno: float) -> float:
    return min(1.0, max(0.0, (x - malo) / (bueno - malo)))


def _muestra(indices: list[int], cuantas: int) -> list[int]:
    if len(indices) <= cuantas:
        return indices
    pasos = np.linspace(0, len(indices) - 1, cuantas).round().astype(int)
    return [indices[i] for i in pasos]


def _cobertura(gris: np.ndarray, cajas: list) -> float | None:
    mascara = np.zeros(gris.shape, np.uint8)
    for caja in cajas:
        cv2.fillPoly(mascara, [np.asarray(caja, np.int32)], 1)
    mascara = cv2.dilate(mascara, np.ones((15, 15), np.uint8))
    bh, bw = gris.shape[0] // FILAS, gris.shape[1] // COLUMNAS
    forma = (FILAS, bh, COLUMNAS, bw)
    con_contenido = gris[:bh * FILAS, :bw * COLUMNAS].astype(np.float32).reshape(forma).std(axis=(1, 3)) > CONTENIDO
    if not con_contenido.any():
        return None
    cubierto = mascara[:bh * FILAS, :bw * COLUMNAS].reshape(forma).mean(axis=(1, 3))
    return float((con_contenido & (cubierto > 0.3)).sum() / con_contenido.sum())


def _lineas(motor, bgr: np.ndarray) -> list:
    """Cajas de las lineas de texto que encuentra el detector."""
    detectado = motor(bgr, use_det=True, use_cls=False, use_rec=False)
    return [] if detectado.boxes is None else [np.asarray(c, np.float32) for c in detectado.boxes]


def _vertical(caja: np.ndarray) -> bool:
    ancho, alto = caja.max(axis=0) - caja.min(axis=0)
    return alto > 1.5 * ancho


def _de_cabeza(motor, bgr: np.ndarray, cajas: list) -> bool:
    """Si el clasificador no es unanime (falla con pocos ppp o borroso), se lee en los dos sentidos."""
    recortes = motor.crop_text_regions(bgr, np.array(cajas))
    _, res = motor.cls_and_rotate([r.copy() for r in recortes])
    seguras = {etiqueta for etiqueta, c in res.cls_res if c >= 0.9}
    if len(seguras) == 1 and all(c >= 0.9 for _, c in res.cls_res):
        return seguras == {"180"}
    prueba = recortes[:GIRO_DESEMPATE]
    tal_cual = np.mean(motor.recognize_txt(prueba).scores)
    girada = np.mean(motor.recognize_txt([np.ascontiguousarray(r[::-1, ::-1]) for r in prueba]).scores)
    return bool(girada > tal_cual + GIRO_MARGEN)


def orientar(gris: np.ndarray) -> tuple[int, list]:
    """(grados que hay que girar la hoja en sentido antihorario, cajas ya sobre la hoja derecha).

    De lado (90/270): la mayoria de las lineas salen mas altas que anchas. De cabeza: se decide
    con las lineas mas largas (ver _de_cabeza).
    """
    bgr = np.repeat(gris[..., None], 3, axis=2)
    with _candado:
        motor = _obtener_motor()
        cajas = _lineas(motor, bgr)
        giro = 0
        if len(cajas) >= 3 and sum(map(_vertical, cajas)) > len(cajas) / 2:
            giro, bgr = 90, np.ascontiguousarray(np.rot90(bgr))
            cajas = _lineas(motor, bgr)
        if len(cajas) >= 3:
            largas = sorted(cajas, key=lambda c: -np.ptp(c[:, 0]))[:GIRO_LINEAS]
            _, res = motor.cls_and_rotate(motor.crop_text_regions(bgr, np.array(largas)))
            if _de_cabeza(motor, bgr, largas):
                giro += 180
                fin = np.array([bgr.shape[1], bgr.shape[0]], np.float32)
                cajas = [(fin - c)[[2, 3, 0, 1]] for c in cajas]  # las mismas cajas, ya de pie
    return giro, cajas


def leer(gris: np.ndarray, cajas: list, cuantas: int = 18, conf_mala: float = 0.5,
         conf_buena: float = 0.9, cob_mala: float = 0.2, cob_buena: float = 0.85) -> float | None:
    """Legibilidad de 0 a 1 de una hoja derecha; None si casi no hay texto para opinar.

    Se lee en dos pasos: primero la mitad de la muestra; solo si el resultado es dudoso, el resto.
    """
    bgr = np.repeat(gris[..., None], 3, axis=2)
    with _candado:
        motor = _obtener_motor()
        recortes = motor.crop_text_regions(bgr, np.array(cajas)) if cajas else []
        utiles = [i for i, r in enumerate(recortes) if min(r.shape[:2]) >= ALTO_MINIMO]
        if len(utiles) < 3:
            return None
        orden = sorted(utiles, key=lambda i: min(recortes[i].shape[:2]))
        partes = [p for p in np.array_split(orden, 3) if len(p)]
        elegidos = [_muestra([int(i) for i in p], max(1, cuantas // 3)) for p in partes]
        notas: dict[int, float] = {}
        for paso in ([g[::2] for g in elegidos], [g[1::2] for g in elegidos]):
            plano = [i for grupo in paso for i in grupo]
            if plano:
                leidas = motor.recognize_txt([recortes[i] for i in plano]).scores
                notas.update({i: rampa(float(c), conf_mala, conf_buena) for i, c in zip(plano, leidas)})
            media = np.mean(list(notas.values()))
            if media >= CLARO_BUENO or media <= CLARO_MALO:
                break
    lectura = sum(len(p) * np.mean([notas[i] for i in g if i in notas])
                  for p, g in zip(partes, elegidos)) / len(utiles)
    cobertura = _cobertura(gris, [cajas[i] for i in utiles])
    factor = 1.0 if cobertura is None else rampa(cobertura, cob_mala, cob_buena)
    return round(float(lectura) * factor, 3)
