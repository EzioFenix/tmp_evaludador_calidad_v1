"""Comprueba que el texto se pueda leer: RapidOCR con PP-OCRv6 tiny (ONNX, CPU).

La LEGIBILIDAD (0 a 1) responde "que parte del texto de la pagina se puede extraer":

    legibilidad = lectura de las lineas  x  cobertura

- lectura de las lineas: se detectan las lineas y se reconoce una muestra estratificada por
  tamano de letra (un tercio de las mas pequenas, un tercio de las medianas, uno de las grandes;
  cada tercio pesa por cuantas lineas tiene, asi la muestra no favorece a nadie). Cada linea
  vale de 0 a 1 segun la confianza del reconocedor (rampa conf_mala..conf_buena).
- cobertura: el detector no encuentra el texto muy borroso, y eso no puede salir gratis.
  Se cuentan los bloques de la pagina con contenido (desviacion > 10 niveles de gris) y se ve
  que fraccion cae dentro de lineas detectadas (rampa cob_mala..cob_buena).
No compara el texto con nada; la confianza del reconocedor es la unica senal.
"""
import os
import threading
from pathlib import Path

import cv2
import numpy as np

MODELOS = Path(os.getenv("CALIDAD_MODELOS", Path(__file__).resolve().parents[1] / "modelos"))
ALTO_MINIMO = 8  # px: recortes menores suelen ser rayas o motas, no texto

_motor = None
_hilos = -1      # -1: los que decida onnxruntime
_candado = threading.Lock()  # RapidOCR guarda estado entre llamadas


def limitar_hilos(hilos: int) -> None:
    global _hilos, _motor
    _hilos, _motor = hilos, None


def _obtener_motor():
    global _motor
    if _motor is None:
        from rapidocr import ModelType, OCRVersion, RapidOCR

        MODELOS.mkdir(parents=True, exist_ok=True)
        _motor = RapidOCR(params={
            "Global.model_root_dir": str(MODELOS), "Global.log_level": "error",
            "Det.ocr_version": OCRVersion.PPOCRV6, "Det.model_type": ModelType.TINY,
            "Rec.ocr_version": OCRVersion.PPOCRV6, "Rec.model_type": ModelType.TINY,
            "EngineConfig.onnxruntime.intra_op_num_threads": _hilos})
    return _motor


FILAS, COLUMNAS = 30, 24      # cuadricula de la cobertura
CONTENIDO = 10                # desviacion tipica minima de un bloque con contenido


def rampa(x: float, malo: float, bueno: float) -> float:
    return min(1.0, max(0.0, (x - malo) / (bueno - malo)))


def _muestra(indices: list[int], cuantas: int) -> list[int]:
    """`cuantas` indices repartidos de forma pareja entre los que hay."""
    if len(indices) <= cuantas:
        return indices
    pasos = np.linspace(0, len(indices) - 1, cuantas).round().astype(int)
    return [indices[i] for i in pasos]


def _cobertura(gris: np.ndarray, cajas: list) -> tuple[float | None, list]:
    """(fraccion de bloques con contenido dentro de lineas detectadas, rectangulos sin cubrir)."""
    mascara = np.zeros(gris.shape, np.uint8)
    for caja in cajas:
        cv2.fillPoly(mascara, [np.asarray(caja, np.int32)], 1)
    mascara = cv2.dilate(mascara, np.ones((15, 15), np.uint8))
    alto, ancho = gris.shape
    bh, bw = alto // FILAS, ancho // COLUMNAS
    bloques = gris[:bh * FILAS, :bw * COLUMNAS].astype(np.float32).reshape(FILAS, bh, COLUMNAS, bw)
    con_contenido = bloques.std(axis=(1, 3)) > CONTENIDO
    if not con_contenido.any():
        return None, []
    cubierto = mascara[:bh * FILAS, :bw * COLUMNAS].reshape(FILAS, bh, COLUMNAS, bw).mean(axis=(1, 3))
    sin_cubrir = con_contenido & (cubierto <= 0.3)
    huecos = [[int(j * bw), int(i * bh), int((j + 1) * bw), int((i + 1) * bh)]
              for i, j in zip(*np.nonzero(sin_cubrir))]
    return float((con_contenido & ~sin_cubrir).sum() / con_contenido.sum()), huecos


def pagina_jpeg(gris: np.ndarray, lado: int = 1800) -> bytes:
    """La pagina sin marcas (las cajas se dibujan encima, como vectores, en la interfaz)."""
    f = min(1.0, lado / max(gris.shape))
    chica = cv2.resize(gris, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else gris
    return cv2.imencode(".jpg", chica, [cv2.IMWRITE_JPEG_QUALITY, 82])[1].tobytes()


def leer(gris: np.ndarray, cuantas: int = 24, conf_mala: float = 0.5, conf_buena: float = 0.9,
         cob_mala: float = 0.2, cob_buena: float = 0.85, depurar: bool = False) -> dict:
    bgr = np.repeat(gris[..., None], 3, axis=2)
    with _candado:
        motor = _obtener_motor()
        detectado = motor(bgr, use_det=True, use_cls=False, use_rec=False)
        cajas = [] if detectado.boxes is None else [np.asarray(c, np.float32) for c in detectado.boxes]
        recortes = motor.crop_text_regions(bgr, np.array(cajas)) if cajas else []
        utiles = [i for i, r in enumerate(recortes) if min(r.shape[:2]) >= ALTO_MINIMO]
        notas: dict[int, float] = {}
        confianzas: list[float] = []
        terciles = []
        if utiles:
            orden = sorted(utiles, key=lambda i: min(recortes[i].shape[:2]))
            partes = [p for p in np.array_split(orden, 3) if len(p)]
            elegidos = [_muestra([int(i) for i in p], max(1, cuantas // 3)) for p in partes]
            plano = [i for grupo in elegidos for i in grupo]
            enderezados, _ = motor.cls_and_rotate([recortes[i] for i in plano])  # endereza las de 180
            leido = motor.recognize_txt(enderezados)
            confianzas = [float(c) for c in leido.scores]
            notas = {i: rampa(c, conf_mala, conf_buena) for i, c in zip(plano, confianzas)}
            terciles = [(len(p), float(np.mean([notas[i] for i in grupo])))
                        for p, grupo in zip(partes, elegidos)]
        completo = {}
        if depurar and utiles:
            # Solo para mostrar: se lee TODA la pagina, sin tocar el puntaje (que usa la muestra).
            todo, _ = motor.cls_and_rotate([recortes[i] for i in utiles])
            res = motor.recognize_txt(todo)
            completo = {i: (str(tx), float(c)) for i, tx, c in zip(utiles, res.txts, res.scores)}
            muestra_txt = {i: str(tx) for i, tx in zip(plano, leido.txts)}
    lineas = len(utiles)
    cobertura, huecos = (None, []) if lineas < 3 else _cobertura(gris, [cajas[i] for i in utiles])
    if lineas < 3:  # casi sin texto detectado: no hay base para opinar
        salida = {"lineas": lineas, "leidas": len(confianzas), "legibilidad": None}
    else:
        lectura = sum(n * m for n, m in terciles) / sum(n for n, _ in terciles)
        factor = 1.0 if cobertura is None else rampa(cobertura, cob_mala, cob_buena)
        salida = {"lineas": lineas, "leidas": len(confianzas), "lectura": round(lectura, 3),
                  "pequenas": round(terciles[0][1], 3),
                  "cobertura": None if cobertura is None else round(cobertura, 3),
                  "confianza": round(sum(confianzas) / len(confianzas), 3),
                  "legibilidad": round(lectura * factor, 3)}
    if depurar:
        detalle = []
        for i in utiles:
            tx, c = completo[i]
            en_muestra = i in notas
            detalle.append({"caja": np.round(cajas[i], 1).tolist(), "muestra": en_muestra,
                            "texto": muestra_txt.get(i, tx)[:90], "confianza": round(c, 3),
                            "nota": round(notas[i] if en_muestra else rampa(c, conf_mala, conf_buena), 3)})
        salida["depuracion"] = {"ancho": int(gris.shape[1]), "alto": int(gris.shape[0]),
                                "lineas": detalle, "huecos": huecos}
        salida["depuracion"]["imagen"] = pagina_jpeg(gris)
        notas_todas = [d["nota"] for d in detalle]
        salida["depuracion"]["lectura_completa"] = round(float(np.mean(notas_todas)), 3) if notas_todas else None
    return salida
