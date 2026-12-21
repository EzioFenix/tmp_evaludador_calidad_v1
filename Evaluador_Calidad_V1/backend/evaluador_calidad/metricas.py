"""Medidas baratas sobre la pagina ya reducida (~150 ppp). Todo es OpenCV y NumPy en CPU.

Cada funcion recibe la pagina en gris (uint8) y devuelve valores crudos; `puntaje.py` los
convierte en notas de 0 a 1. Ninguna llama a un modelo.
"""
import cv2
import numpy as np

FILAS, COLUMNAS = 6, 8          # cuadricula de nitidez
FRANJA = 0.03                   # grosor de la franja de borde, fraccion del lado


def histograma(gris: np.ndarray) -> np.ndarray:
    h = cv2.calcHist([gris], [0], None, [256], [0, 256]).ravel()
    return h / h.sum()


def percentil(hist: np.ndarray, p: float) -> float:
    return float(np.searchsorted(np.cumsum(hist), p / 100.0))


def exposicion(gris: np.ndarray, hist: np.ndarray) -> dict:
    p5, p95 = percentil(hist, 5), percentil(hist, 95)
    return {"p5": p5, "p95": p95, "contraste": p95 - p5,
            "oscuros": float(hist[:30].sum()), "media": float(gris.mean()),
            "desviacion": float(gris.std())}


def es_blanca(e: dict, hist: np.ndarray) -> bool:
    """Casi sin tinta: papel liso."""
    return e["desviacion"] < 6 and e["p95"] > 200 and float(hist[:140].sum()) < 0.0005


def es_negra(e: dict) -> bool:
    return e["media"] < 25 and e["desviacion"] < 12


def nitidez(gris: np.ndarray) -> tuple[float | None, int]:
    """Laplaciano normalizado por el contraste local, solo en bloques con contenido.

    Devuelve (percentil 75 de los bloques con texto, cuantos bloques hubo)."""
    alto, ancho = gris.shape
    bh, bw = alto // FILAS, ancho // COLUMNAS
    g = gris[:bh * FILAS, :bw * COLUMNAS].astype(np.float32)
    lap = cv2.Laplacian(g, cv2.CV_32F, ksize=3)

    def por_bloque(x):
        return x.reshape(FILAS, bh, COLUMNAS, bw).transpose(0, 2, 1, 3).reshape(FILAS, COLUMNAS, -1)

    bloques, laps = por_bloque(g), por_bloque(lap)
    var_g, var_l = bloques.var(axis=2), laps.var(axis=2)
    con_contenido = var_g > 15 ** 2
    if con_contenido.sum() < 3:
        return None, int(con_contenido.sum())
    notas = var_l[con_contenido] / (var_g[con_contenido] + 25.0)
    return float(np.percentile(notas, 75)), int(con_contenido.sum())


def encuadre(gris: np.ndarray, papel: float) -> dict:
    """Tinta y sombra en las franjas de los cuatro bordes."""
    alto, ancho = gris.shape
    fh, fw = max(2, int(alto * FRANJA)), max(2, int(ancho * FRANJA))
    franjas = {"arriba": gris[:fh], "abajo": gris[-fh:], "izquierda": gris[:, :fw],
               "derecha": gris[:, -fw:]}
    corte = 0.5 * papel
    tinta, sombra = {}, {}
    for lado, f in franjas.items():
        oscuros = f < corte
        tinta[lado] = float(oscuros.mean())
        sombra[lado] = float(f.mean() / max(papel, 1.0)) if f.std() < 30 else 1.0
    return {"tinta": tinta, "sombra": sombra,
            "tinta_max": max(tinta.values()), "sombra_min": min(sombra.values())}


def _perfil(binaria: np.ndarray, grados: float) -> float:
    alto, ancho = binaria.shape
    m = cv2.getRotationMatrix2D((ancho / 2, alto / 2), grados, 1.0)
    giro = cv2.warpAffine(binaria, m, (ancho, alto), flags=cv2.INTER_NEAREST)
    filas = giro.sum(axis=1, dtype=np.float64)
    return float(np.square(np.diff(filas)).sum())


def inclinacion(gris: np.ndarray) -> float | None:
    """Angulo del texto en grados (perfil de proyeccion a un tercio de resolucion).

    Grueso de -6 a 6 en pasos de 1 y despues fino de +-1 en pasos de 0.25."""
    chica = cv2.resize(gris, None, fx=1 / 3, fy=1 / 3, interpolation=cv2.INTER_AREA)
    chica = cv2.GaussianBlur(chica, (3, 3), 0)
    _, tinta = cv2.threshold(chica, 0, 1, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    if tinta.mean() < 0.003:
        return None
    gruesos = {a: _perfil(tinta, a) for a in range(-6, 7)}
    mejor = max(gruesos, key=gruesos.get)
    if gruesos[mejor] < 1.05 * float(np.median(list(gruesos.values()))):
        return None  # sin renglones claros (grafico, tabla, foto): no hay angulo fiable
    finos = {a: _perfil(tinta, a) for a in np.arange(mejor - 1, mejor + 1.01, 0.25)}
    return float(max(finos, key=finos.get))


def tinta_y_ruido(gris: np.ndarray, binaria_nativa: np.ndarray | None) -> dict:
    """Densidad de tinta (Otsu) y ruido: motas sueltas si es bitonal, sigma del fondo si no."""
    _, tinta = cv2.threshold(gris, 0, 1, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    densidad = float(tinta.mean())
    if binaria_nativa is not None:
        n, _, stats, _ = cv2.connectedComponentsWithStats(binaria_nativa, connectivity=8)
        motas = int((stats[1:, cv2.CC_STAT_AREA] <= 2).sum())
        megapixeles = binaria_nativa.size / 1e6
        return {"densidad": densidad, "ruido": motas / megapixeles, "ruido_tipo": "motas_por_Mpx"}
    suave = cv2.GaussianBlur(gris, (5, 5), 0)
    residuo = np.abs(gris.astype(np.int16) - suave.astype(np.int16)).astype(np.uint8)
    alto, ancho = gris.shape
    bh, bw = alto // FILAS, ancho // COLUMNAS
    planos = gris[:bh * FILAS, :bw * COLUMNAS].reshape(FILAS, bh, COLUMNAS, bw)
    var = planos.astype(np.float32).var(axis=(1, 3))
    res = residuo[:bh * FILAS, :bw * COLUMNAS].reshape(FILAS, bh, COLUMNAS, bw).mean(axis=(1, 3))
    lisos = var < 8 ** 2   # bloques de fondo, sin texto
    sigma = float(np.median(res[lisos])) if lisos.any() else None
    return {"densidad": densidad, "ruido": sigma, "ruido_tipo": "sigma_fondo"}
