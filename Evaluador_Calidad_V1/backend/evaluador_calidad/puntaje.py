"""De medidas crudas a notas de 0 a 1 y al puntaje de 0 a 100.

Cada nota es una rampa lineal entre un valor "malo" (0) y uno "bueno" (1). Los valores de
RAMPAS son los puntos de partida; se ajustan con paginas etiquetadas (ver README).
El puntaje es la media geometrica ponderada de las notas: una sola nota mala hunde el total.
"""
import math
import os

# Resolucion minima exigida (ppp): por debajo, la pagina se rechaza sin importar lo demas.
DPI_MINIMO = int(os.environ.get("CALIDAD_DPI_MINIMO", 200))
TOPE_DPI = 49.0   # maximo puntaje de una pagina bajo el minimo: siempre 'reject'

# (malo, bueno)
RAMPAS = {
    "dpi": (100, 200),
    "papel": (80, 150),            # percentil 95 del brillo: el papel
    "contraste": (45, 110),        # p95 - p5
    "oscuros": (0.55, 0.15),       # fraccion de pixeles casi negros
    "nitidez": (2.5, 7.0),         # laplaciano normalizado, percentil 75 de bloques con texto
    "tinta_borde": (0.12, 0.03),   # fraccion de tinta en la franja del borde
    "sombra_borde": (0.55, 0.85),  # brillo de la franja / brillo del papel
    "angulo": (3.0, 0.5),          # grados, valor absoluto
    "tinta_poca": (0.002, 0.012),
    "tinta_mucha": (0.40, 0.18),
    "ruido_fondo": (10.0, 3.0),    # sigma del fondo, niveles de gris
    "ruido_motas": (1500.0, 150.0),  # motas de 1-2 px por megapixel (escaneos bitonales)
}
PESOS = {"resolucion": 2, "exposicion": 2, "nitidez": 2, "encuadre": 1, "inclinacion": 1, "tinta": 1}
PISO = 0.05
# Topes duros: (nota, por debajo de, puntaje maximo)
TOPES = [("resolucion", 0.0, 30), ("exposicion", PISO, 35), ("nitidez", PISO, 40)]


def rampa(x: float, malo: float, bueno: float) -> float:
    return min(1.0, max(0.0, (x - malo) / (bueno - malo)))


def r(nombre: str, x: float) -> float:
    return rampa(x, *RAMPAS[nombre])


def notas(v: dict, modo: str) -> dict[str, float | None]:
    """`v` trae los valores crudos. None: no se pudo o no aplica medir eso."""
    n: dict[str, float | None] = {}
    n["resolucion"] = None if v["dpi"] is None else r("dpi", v["dpi"])
    if modo == "bitonal":
        n["exposicion"] = None  # el contraste de un 1 bit siempre es maximo
        n["nitidez"] = None     # el laplaciano se dispara solo: no mide desenfoque
    else:
        e = v["exposicion"]
        n["exposicion"] = min(r("papel", e["p95"]), r("contraste", e["contraste"]),
                              r("oscuros", e["oscuros"]))
        n["nitidez"] = None if v["nitidez"] is None else r("nitidez", v["nitidez"])
    f = v["encuadre"]
    n["encuadre"] = min(r("tinta_borde", f["tinta_max"]), r("sombra_borde", f["sombra_min"]))
    n["inclinacion"] = None if v["angulo"] is None else r("angulo", abs(v["angulo"]))
    t = v["tinta"]
    partes = [min(r("tinta_poca", t["densidad"]), r("tinta_mucha", t["densidad"]))]
    if t["ruido"] is not None:
        partes.append(r("ruido_motas" if t["ruido_tipo"] == "motas_por_Mpx" else "ruido_fondo",
                        t["ruido"]))
    n["tinta"] = min(partes)
    return n


def puntaje(n: dict[str, float | None], dpi: float | None = None) -> float:
    usadas = {k: max(PISO, x) for k, x in n.items() if x is not None}
    peso = sum(PESOS[k] for k in usadas)
    media = math.exp(sum(PESOS[k] * math.log(x) for k, x in usadas.items()) / peso)
    tope = 100.0
    for nombre, debajo, maximo in TOPES:
        if n.get(nombre) is not None and n[nombre] <= debajo:
            tope = min(tope, maximo)
    if dpi is not None and round(dpi) < DPI_MINIMO:
        tope = min(tope, TOPE_DPI)
    return round(min(100.0 * media, tope), 1)


def problemas(v: dict, n: dict, modo: str) -> list[str]:
    """Codigos de lo que falla; `puntaje` ya los refleja, esto dice que arreglar."""
    p = []
    if v["dpi"] is not None and round(v["dpi"]) < DPI_MINIMO:
        p.append("LOW_DPI")
    if modo != "bitonal":
        e = v["exposicion"]
        if e["p95"] < 140:
            p.append("UNDEREXPOSED")
        if e["p95"] >= 250 and e["p5"] > 150:
            p.append("OVEREXPOSED")
        if e["contraste"] < 70 and "UNDEREXPOSED" not in p and "OVEREXPOSED" not in p:
            p.append("LOW_CONTRAST")
        if n["nitidez"] is not None and n["nitidez"] < 0.5:
            p.append("BLURRY_TEXT")
    f = v["encuadre"]
    if f["tinta_max"] > 0.07:
        p.append("CLIPPED_MARGIN")
    if f["sombra_min"] < 0.75:
        p.append("DARK_BORDER")
    if v["angulo"] is not None and abs(v["angulo"]) > 2:
        p.append("HEAVY_SKEW")
    t = v["tinta"]
    if t["densidad"] < 0.006:
        p.append("INK_FAINT")
    if t["densidad"] > 0.25:
        p.append("INK_HEAVY")
    if t["ruido"] is not None and n["tinta"] < 0.5 and 0.006 <= t["densidad"] <= 0.25:
        p.append("NOISY")
    return p


def estado(puntos: float, ok: float, aviso: float) -> str:
    return "ok" if puntos >= ok else "warning" if puntos >= aviso else "reject"
