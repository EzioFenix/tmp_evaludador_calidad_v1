"""De medidas crudas a notas de 0 a 1 y al puntaje de 0 a 100.

Cada nota es una rampa lineal entre un valor "malo" (0) y uno "bueno" (1). Los valores de
RAMPAS son los puntos de partida; se ajustan con paginas etiquetadas (ver README).

Escala de 1 a 100 %, un solo numero por pagina. Con OCR:

    puntaje = 100 x legibilidad x (1 - perdida_por_imagen)

- legibilidad (0 a 1): que parte del texto se puede extraer (ver ocr.py). Es lo que manda: con
  legibilidad 0.8 y una imagen perfecta el puntaje es 80; con 0.5, 50.
- perdida_por_imagen: la calidad de la imagen (media geometrica ponderada de las demas notas)
  resta hasta IMAGEN_PERDIDA_MAX (0.45). Una pagina que se lee perfecto nunca baja de 55 por la
  imagen (amarillo: "posible lectura"), y una que no se lee nunca sube a verde por tenerla buena.
Sin OCR (CALIDAD_OCR=0) no hay legibilidad y el puntaje es solo la media geometrica de la imagen.

Los ppp bajos NO rechazan si el texto se lee (LOW_DPI es solo un aviso); el tope por ppp
(CALIDAD_DPI_MINIMO) solo se aplica cuando no hay lectura medida (sin OCR o con muy poco texto).
Lo que si resta mucho son los reflejos y las zonas muy sobreexpuestas, que borran el texto.

Semaforo: verde (legible) desde UMBRAL_OK (80); amarillo (posible lectura) por encima de
UMBRAL_AVISO (50); rojo (ilegible: volver a escanear) en 50 o menos.
"""
import math
import os

# Resolucion minima exigida (ppp): por debajo, la pagina se rechaza sin importar lo demas.
DPI_MINIMO = int(os.environ.get("CALIDAD_DPI_MINIMO", 200))
TOPE_DPI = 49.0   # maximo puntaje de una pagina bajo el minimo: siempre 'reject'

# (malo, bueno). Cada una se cambia con CALIDAD_RAMPA_<NOMBRE>="malo,bueno" (ver .env.example).
RAMPAS = {
    "dpi": (100, 200),
    "papel": (80, 150),            # percentil 95 del brillo: el papel
    "contraste": (45, 110),        # p95 - p5
    "tinta_nivel": (190, 120),     # gris del nucleo de los trazos: mas claro que esto = tinta quemada o palida
    "reflejos": (0.04, 0.005),     # fraccion de la pagina cubierta por manchas saturadas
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
# Importancia de cada nota de IMAGEN dentro de la calidad de imagen (CALIDAD_PESO_<NOMBRE>; 0 la ignora).
PESOS = {"reflejos": 3.0, "nitidez": 2.0, "exposicion": 2.0, "resolucion": 0.5,
         "encuadre": 0.5, "inclinacion": 0.5, "tinta": 0.5}
# Cuanto puede restar la calidad de imagen a una pagina que se lee perfecto (CALIDAD_IMAGEN_PERDIDA_MAX).
IMAGEN_PERDIDA_MAX = float(os.environ.get("CALIDAD_IMAGEN_PERDIDA_MAX", 0.45))
MINIMO = 1.0  # la escala va de 1 a 100
# Legibilidad por debajo de la cual se dice que el texto no se lee (UNREADABLE_TEXT).
LEGIBILIDAD_MINIMA = float(os.environ.get("CALIDAD_LEGIBILIDAD_MINIMA", 0.5))
LEGIBILIDAD_PARCIAL = float(os.environ.get("CALIDAD_LEGIBILIDAD_PARCIAL", 0.8))  # PARTIAL_TEXT
# Codigos que se avisan pero no cuentan como problema de legibilidad (CALIDAD_OBSERVACIONES).
OBSERVACIONES = {"CLIPPED_MARGIN", "DARK_BORDER", "HEAVY_SKEW", "INK_HEAVY", "LOW_DPI"}


def _leer_escala() -> None:
    for nombre in RAMPAS:
        texto = os.environ.get(f"CALIDAD_RAMPA_{nombre.upper()}", "").strip()
        if texto:
            try:
                malo, bueno = (float(x) for x in texto.split(","))
            except ValueError as error:
                raise ValueError(f'CALIDAD_RAMPA_{nombre.upper()} debe ser "malo,bueno"') from error
            if malo == bueno:
                raise ValueError(f"CALIDAD_RAMPA_{nombre.upper()}: los dos valores no pueden ser iguales")
            RAMPAS[nombre] = (malo, bueno)
    for nombre in PESOS:
        texto = os.environ.get(f"CALIDAD_PESO_{nombre.upper()}", "").strip()
        if texto:
            PESOS[nombre] = float(texto)
    texto = os.environ.get("CALIDAD_OBSERVACIONES")
    if texto is not None:
        OBSERVACIONES.clear()
        OBSERVACIONES.update(c.strip().upper() for c in texto.split(",") if c.strip())


_leer_escala()
PISO = 0.05
# Topes duros de la imagen, solo cuando no hay legibilidad medida: (nota, por debajo de, puntaje maximo)
TOPES = [("resolucion", 0.0, 30), ("exposicion", PISO, 35), ("nitidez", PISO, 40)]


def rampa(x: float, malo: float, bueno: float) -> float:
    return min(1.0, max(0.0, (x - malo) / (bueno - malo)))


def r(nombre: str, x: float) -> float:
    return rampa(x, *RAMPAS[nombre])


def notas(v: dict, modo: str, digital: bool = False) -> dict[str, float | None]:
    """`v` trae los valores crudos. None: no se pudo o no aplica medir eso."""
    n: dict[str, float | None] = {}
    n["resolucion"] = None if v["dpi"] is None else r("dpi", v["dpi"])
    n["lectura"] = v.get("lectura")  # ya es de 0 a 1: la legibilidad
    n["reflejos"] = None if v.get("reflejos") is None else r("reflejos", v["reflejos"]["fraccion"])
    if modo == "bitonal":
        n["exposicion"] = None  # el contraste de un 1 bit siempre es maximo
        n["nitidez"] = None     # el laplaciano se dispara solo: no mide desenfoque
    elif digital:
        n["exposicion"] = None  # el papel blanco puro es lo ideal; no hay luz que medir
        n["nitidez"] = None if v["nitidez"] is None else r("nitidez", v["nitidez"])
    else:
        e = v["exposicion"]
        n["exposicion"] = min(r("papel", e["p95"]), r("contraste", e["contraste"]),
                              r("oscuros", e["oscuros"]), r("tinta_nivel", e["tinta"]))
        n["nitidez"] = None if v["nitidez"] is None else r("nitidez", v["nitidez"])
    f = v["encuadre"]
    n["encuadre"] = min(r("tinta_borde", f["tinta_max"]), r("sombra_borde", f["sombra_min"]))
    n["inclinacion"] = None if v["angulo"] is None else r("angulo", abs(v["angulo"]))
    t = v["tinta"]
    # En una pagina digital poca tinta es normal (una hoja corta); solo se mira el exceso.
    partes = [r("tinta_mucha", t["densidad"]) if digital else
              min(r("tinta_poca", t["densidad"]), r("tinta_mucha", t["densidad"]))]
    if t["ruido"] is not None:
        partes.append(r("ruido_motas" if t["ruido_tipo"] == "motas_por_Mpx" else "ruido_fondo",
                        t["ruido"]))
    n["tinta"] = min(partes)
    return n


def explicar(n: dict[str, float | None], dpi: float | None = None) -> dict:
    """El calculo del puntaje paso a paso (lo que muestra el modo prueba)."""
    usadas = {k: max(PISO, x) for k, x in n.items() if x is not None and PESOS.get(k, 0) > 0}
    peso = sum(PESOS[k] for k in usadas)
    imagen = math.exp(sum(PESOS[k] * math.log(x) for k, x in usadas.items()) / peso) if peso else 1.0
    legible = n.get("lectura")
    if legible is None:
        base, topes = imagen, TOPES
    else:
        base = max(legible, 0.0) * (1.0 - IMAGEN_PERDIDA_MAX * (1.0 - imagen))
        topes = []  # con la lectura medida no hay topes: lo dice la legibilidad (ver docstring)
    tope, motivo = 100.0, None
    for nombre, debajo, maximo in topes:
        if n.get(nombre) is not None and n[nombre] <= debajo and maximo < tope:
            tope, motivo = maximo, nombre
    # Los ppp bajos solo topan el puntaje si no se pudo medir la lectura: si el texto se lee, se lee.
    if legible is None and dpi is not None and round(dpi) < DPI_MINIMO and TOPE_DPI < tope:
        tope, motivo = TOPE_DPI, f"minimo de {DPI_MINIMO} ppp"
    sin_imagen = 100.0 * (legible if legible is not None else 1.0)
    return {"legibilidad": legible, "calidad_imagen": round(imagen, 3),
            "puntos_sin_imagen": round(sin_imagen, 1), "puntos_que_resta_la_imagen":
            round(sin_imagen - 100.0 * base, 1) if legible is not None else None,
            "tope": None if motivo is None else tope, "tope_por": motivo,
            "puntaje": round(max(MINIMO, min(100.0 * base, tope)), 1)}


def puntaje(n: dict[str, float | None], dpi: float | None = None) -> float:
    return explicar(n, dpi)["puntaje"]


def problemas(v: dict, n: dict, modo: str, digital: bool = False) -> list[str]:
    """Codigos de lo que falla; `puntaje` ya los refleja, esto dice que arreglar."""
    p = []
    if v["dpi"] is not None and round(v["dpi"]) < DPI_MINIMO:
        p.append("LOW_DPI")
    if modo != "bitonal" and not digital:
        e = v["exposicion"]
        if e["p95"] < 140:
            p.append("UNDEREXPOSED")
        if e["p95"] >= 250 and e["p5"] > 150:
            p.append("OVEREXPOSED")
        if e["contraste"] < 70 and "UNDEREXPOSED" not in p and "OVEREXPOSED" not in p:
            p.append("LOW_CONTRAST")
    if v.get("reflejos") and v["reflejos"]["fraccion"] > 0.01:
        p.append("GLARE")
    if modo != "bitonal" and n["nitidez"] is not None and n["nitidez"] < 0.5:
        p.append("BLURRY_TEXT")
    f = v["encuadre"]
    if f["tinta_max"] > 0.07:
        p.append("CLIPPED_MARGIN")
    if f["sombra_min"] < 0.75:
        p.append("DARK_BORDER")
    if v["angulo"] is not None and abs(v["angulo"]) > 2:
        p.append("HEAVY_SKEW")
    t = v["tinta"]
    if t["densidad"] < 0.006 and not digital:
        p.append("INK_FAINT")
    if t["densidad"] > 0.25:
        p.append("INK_HEAVY")
    if n.get("lectura") is not None:
        if n["lectura"] < LEGIBILIDAD_MINIMA:
            p.append("UNREADABLE_TEXT")      # menos de la mitad del texto se extrae
        elif n["lectura"] < LEGIBILIDAD_PARCIAL:
            p.append("PARTIAL_TEXT")         # una parte del texto no se extrae
    if t["ruido"] is not None and n["tinta"] < 0.5 and 0.006 <= t["densidad"] <= 0.25:
        p.append("NOISY")
    return p


def separar(codigos: list[str]) -> tuple[list[str], list[str]]:
    """(problemas de legibilidad, observaciones que solo se avisan)."""
    return ([c for c in codigos if c not in OBSERVACIONES],
            [c for c in codigos if c in OBSERVACIONES])


def estado(puntos: float, ok: float, aviso: float) -> str:
    """ok desde `ok`; warning solo por ENCIMA de `aviso`; reject en `aviso` o menos."""
    return "ok" if puntos >= ok else "warning" if puntos > aviso else "reject"


SEMAFORO = {"ok": ("verde", "Legible"),
            "warning": ("amarillo", "Posible lectura: revisar"),
            "reject": ("rojo", "Ilegible: vuelve a escanearlo")}
