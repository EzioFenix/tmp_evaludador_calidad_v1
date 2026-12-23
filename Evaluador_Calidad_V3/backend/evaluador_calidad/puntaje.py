"""De medidas crudas a notas de 0 a 1 y al puntaje de 0 a 100.

Cada nota es una rampa lineal entre un valor "malo" (0) y uno "bueno" (1). Los valores de
RAMPAS son los puntos de partida; se ajustan con paginas etiquetadas (ver README).

Escala de 1 a 100 %, un solo numero por pagina. Con OCR es una suma de puntos:

    puntaje = 65 x confianza + 35 x (suma ponderada de las demas notas)

- confianza (0 a 1): que tan seguro esta el OCR de lo que extrajo, por la parte del contenido que
  logro extraer (ver ocr.py): lo que no detecto no cuenta como seguro. Es lo que manda.
- los otros 35 puntos se reparten segun PESOS: reflejos, nitidez, exposicion, resolucion, tinta,
  encuadre e inclinacion.
  Si una nota no aplica (p. ej. nitidez en blanco y negro), su parte pasa a las demas.
Sin OCR (CALIDAD_OCR=0) o con menos de 3 lineas no hay confianza y el puntaje es solo la media
geometrica de la imagen.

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
# Parte del puntaje que decide la seguridad del OCR (CALIDAD_PESO_LECTURA); el resto es para PESOS.
PESO_LECTURA = float(os.environ.get("CALIDAD_PESO_LECTURA", 0.65))
# Reparto del resto (CALIDAD_PESO_<NOMBRE>; 0 la ignora). Con 0.65 y estos valores cada uno son
# puntos de 100, porque suman 35.
PESOS = {"reflejos": 12.0, "nitidez": 10.0, "exposicion": 8.0, "resolucion": 1.5,
         "tinta": 1.5, "encuadre": 1.0, "inclinacion": 1.0}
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
    """El calculo del puntaje paso a paso."""
    usadas = {k: x for k, x in n.items() if x is not None and PESOS.get(k, 0) > 0}
    peso = sum(PESOS[k] for k in usadas)
    confianza = n.get("lectura")
    tope, motivo, puntos_de = None, None, {}
    if confianza is None:
        total = 100.0 * (math.exp(sum(PESOS[k] * math.log(max(PISO, x)) for k, x in usadas.items()) / peso)
                         if peso else 1.0)
        for nombre, debajo, maximo in TOPES:
            if n.get(nombre) is not None and n[nombre] <= debajo and (tope is None or maximo < tope):
                tope, motivo = maximo, nombre
        # Los ppp bajos solo topan el puntaje si no se pudo medir la lectura: si el texto se lee, se lee.
        if dpi is not None and round(dpi) < DPI_MINIMO and (tope is None or TOPE_DPI < tope):
            tope, motivo = TOPE_DPI, f"minimo de {DPI_MINIMO} ppp"
    else:
        resto = 100.0 * (1.0 - PESO_LECTURA)
        puntos_de = {k: resto * PESOS[k] / peso * x for k, x in usadas.items()} if peso else {}
        total = 100.0 * PESO_LECTURA * confianza + (sum(puntos_de.values()) if peso else resto)
    return {"confianza": confianza, "puntos_de_cada_nota": {k: round(x, 1) for k, x in puntos_de.items()},
            "tope": tope, "tope_por": motivo,
            "puntaje": round(max(MINIMO, min(total, 100.0 if tope is None else tope)), 1)}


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
