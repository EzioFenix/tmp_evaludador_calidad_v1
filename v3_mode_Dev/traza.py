"""Observa el motor de la V3 SIN modificarlo: envuelve sus funciones y anota lo que pasa por ellas.

Nada de esto cambia un resultado: cada envoltura llama a la funcion original y devuelve lo mismo.
"""
import functools
import logging
import threading
import time

from evaluador_calidad import entrada, evaluar, metricas, ocr, pagina, puntaje

log = logging.getLogger("dev")
_candado = threading.Lock()   # una revision a la vez, para no mezclar trazas
_actual = None                # traza de la revision en curso


class Traza:
    def __init__(self):
        self.inicio = time.perf_counter()
        self.eventos = []     # líneas de log
        self.pasos = []       # (paso, milisegundos)
        self.datos = {}       # lo capturado: hoja, gris, cajas, valores, notas...
        self.lineas = {}      # índice de caja -> {"confianza", "texto"}
        self.utiles = []      # cajas lo bastante altas para leerse
        self.leyendo = False
        self._recortes = {}   # id(recorte) -> índice de caja

    def anotar(self, texto: str) -> None:
        self.eventos.append(f"{(time.perf_counter() - self.inicio) * 1000:8.0f} ms  {texto}")


class _Recolector(logging.Handler):
    """Mete en la traza lo que cualquier librería escriba en el log durante la revisión."""

    def emit(self, registro):
        if _actual is not None:
            _actual.anotar(f"{registro.levelname:7} {registro.name}: {registro.getMessage()}")


def _envolver(modulo, nombre: str, despues=None, etiqueta: str | None = None) -> None:
    original = getattr(modulo, nombre)
    etiqueta = etiqueta or f"{modulo.__name__.split('.')[-1]}.{nombre}"

    @functools.wraps(original)
    def envuelta(*args, **kwargs):
        if _actual is None:
            return original(*args, **kwargs)
        inicio = time.perf_counter()
        resultado = original(*args, **kwargs)
        ms = (time.perf_counter() - inicio) * 1000
        _actual.pasos.append((etiqueta, round(ms, 1)))
        _actual.anotar(f"{etiqueta} ({ms:.1f} ms)")
        if despues:
            despues(_actual, args, resultado)
        return resultado

    setattr(modulo, nombre, envuelta)


def _hoja(t, args, hoja):
    t.datos["hoja"] = hoja
    forma = None if hoja.gris is None else hoja.gris.shape
    t.anotar(f"  hoja={forma} ppp={hoja.dpi and round(hoja.dpi)} bitonal={hoja.bitonal} "
             f"digital={hoja.digital} encimado={hoja.encimado}")


def _histograma(t, args, resultado):
    t.datos["gris"] = args[0]  # ya enderezada


def _orientar(t, args, resultado):
    giro, cajas = resultado
    t.datos["giro"], t.datos["cajas"] = giro, cajas
    t.anotar(f"  giro={giro} líneas detectadas={len(cajas)}")


def _notas(t, args, notas):
    t.datos["valores"], t.datos["notas"] = args[0], notas


def _observar_motor() -> None:
    motor = ocr._obtener_motor()
    if getattr(motor, "_observado", False):
        return
    recortar, reconocer = motor.crop_text_regions, motor.recognize_txt

    def crop_text_regions(img, cajas):
        recortes = recortar(img, cajas)
        if _actual is not None and _actual.leyendo:
            _actual._recortes = {id(r): i for i, r in enumerate(recortes)}
            _actual.utiles = [i for i, r in enumerate(recortes) if min(r.shape[:2]) >= ocr.ALTO_MINIMO]
        return recortes

    def recognize_txt(imagenes):
        res = reconocer(imagenes)
        if _actual is not None and _actual.leyendo:
            for imagen, texto, confianza in zip(imagenes, res.txts, res.scores):
                indice = _actual._recortes.get(id(imagen))
                if indice is not None:
                    _actual.lineas[indice] = {"confianza": round(float(confianza), 3), "texto": texto}
            _actual.anotar(f"  OCR reconoce {len(imagenes)} líneas")
        return res

    motor.crop_text_regions, motor.recognize_txt = crop_text_regions, recognize_txt
    motor._observado = True


def _envolver_lectura() -> None:
    original = ocr.leer

    @functools.wraps(original)
    def leer(gris, cajas, *args):
        if _actual is None:
            return original(gris, cajas, *args)
        _observar_motor()
        _actual.datos["gris_ocr"], _actual.datos["cajas"] = gris, cajas
        inicio, _actual.leyendo = time.perf_counter(), True
        try:
            resultado = original(gris, cajas, *args)
        finally:
            _actual.leyendo = False
        ms = (time.perf_counter() - inicio) * 1000
        _actual.pasos.append(("ocr.leer", round(ms, 1)))
        _actual.anotar(f"ocr.leer ({ms:.1f} ms) -> legibilidad={resultado}")
        return resultado

    ocr.leer = leer


def instalar() -> None:
    """Se llama una sola vez, al arrancar."""
    if getattr(instalar, "hecho", False):
        return
    instalar.hecho = True
    _envolver(entrada, "primera_hoja", _hoja)
    _envolver(ocr, "orientar", _orientar)
    _envolver_lectura()
    _envolver(metricas, "histograma", _histograma)
    for nombre in ("exposicion", "nitidez", "reflejos", "encuadre", "inclinacion", "tinta_y_ruido"):
        _envolver(metricas, nombre)
    _envolver(puntaje, "notas", _notas)
    _envolver(puntaje, "explicar")
    _envolver(pagina, "evaluar", lambda t, args, r: t.datos.update(medida=r))
    logging.getLogger().addHandler(_Recolector())


def revisar(datos: bytes, nombre: str, cfg) -> tuple[dict | None, Traza, Exception | None]:
    """Como `evaluar`, pero devuelve además la traza. El error se devuelve, no se lanza."""
    global _actual
    with _candado:
        traza = _actual = Traza()
        try:
            traza.anotar(f"archivo={nombre} bytes={len(datos)}")
            resultado = evaluar(datos, nombre, cfg)
            traza.anotar(f"resultado={resultado['puntaje']} {resultado['semaforo']}")
            return resultado, traza, None
        except Exception as error:
            traza.anotar(f"ERROR {type(error).__name__}: {error}")
            return None, traza, error
        finally:
            _actual = None
