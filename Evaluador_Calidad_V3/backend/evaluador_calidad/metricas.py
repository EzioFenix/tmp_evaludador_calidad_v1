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
    # El contraste se mide contra la tinta real (el nucleo oscuro de los trazos segun Otsu), no contra
    # un percentil fijo: con poco texto el p5 ya es papel y el contraste saldria bajo aunque se lea bien.
    umbral, _ = cv2.threshold(gris, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    trazos = gris[gris < umbral]
    tinta = float(np.percentile(trazos, 25)) if trazos.size >= 200 else percentil(hist, 1)
    return {"p5": p5, "p95": p95, "contraste": p95 - tinta, "tinta": tinta,
            "oscuros": float(hist[:30].sum()), "media": float(gris.mean()),
            "desviacion": float(gris.std())}


def reflejos(gris: np.ndarray) -> dict:
    """Manchas brillantes y saturadas (reflejos, flash) que se comen el texto.

    Una mancha es una zona DENSA de pixeles casi blancos y mas claros que el papel: los halos
    finos que deja el reescalado alrededor de las letras no cuentan (son dispersos), y el texto
    que queda dentro de un reflejo apenas la agujerea. Si el papel ya esta saturado de lado a lado
    no hay manchas locales (eso lo dice `exposicion`). Se ignora una franja de 4 % en cada borde:
    ahi el fondo blanco del escaner no es un reflejo.
    Devuelve la fraccion de la pagina cubierta y los rectangulos (normalizados de 0 a 1)."""
    alto, ancho = gris.shape
    umbral_papel, _ = cv2.threshold(gris, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    fondo = gris[gris > umbral_papel]
    papel = float(np.median(fondo)) if fondo.size else 255.0
    vacio = {"fraccion": 0.0, "rectangulos": []}
    if papel >= 250:
        return vacio
    # 8 niveles sobre el papel: tolera el JPEG, que ensucia el blanco puro
    brillante = (gris >= max(248.0, papel + 8.0)).astype(np.float32)
    k = max(5, round(min(alto, ancho) / 60))
    densidad = cv2.boxFilter(brillante, -1, (k, k))
    manchas = (densidad >= 0.4).astype(np.uint8)   # medido: sin reflejo <= 0.28; con reflejo >= 0.55
    mx, my = int(ancho * 0.04), int(alto * 0.04)
    manchas[:my], manchas[-my:], manchas[:, :mx], manchas[:, -mx:] = 0, 0, 0, 0
    manchas = cv2.morphologyEx(manchas, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(manchas, connectivity=8)
    if n <= 1:
        return vacio
    area = stats[1:, cv2.CC_STAT_AREA]
    grandes = [i for i in np.argsort(area)[::-1][:30] if area[i] >= k * k * 4]
    return {"fraccion": float(area.sum() / gris.size),
            "rectangulos": [[stats[i + 1, cv2.CC_STAT_LEFT] / ancho, stats[i + 1, cv2.CC_STAT_TOP] / alto,
                             (stats[i + 1, cv2.CC_STAT_LEFT] + stats[i + 1, cv2.CC_STAT_WIDTH]) / ancho,
                             (stats[i + 1, cv2.CC_STAT_TOP] + stats[i + 1, cv2.CC_STAT_HEIGHT]) / alto]
                            for i in grandes]}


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
