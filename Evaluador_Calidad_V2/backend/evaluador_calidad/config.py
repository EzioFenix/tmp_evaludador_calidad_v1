"""Parametros del evaluador. Cada valor se puede cambiar al crear Config o por variable de entorno."""
import os
from dataclasses import dataclass, field


def _env(nombre: str, defecto, tipo=str):
    return field(default_factory=lambda: tipo(os.getenv(nombre, defecto)))


@dataclass
class Config:
    dpi_analisis: int = _env("CALIDAD_DPI", 150, int)         # resolucion a la que se mide todo
    lado_max: int = _env("CALIDAD_LADO_MAX", 1800, int)       # pixeles del lado mayor
    max_mb: int = _env("CALIDAD_MAX_MB", 25, int)
    max_paginas: int = _env("CALIDAD_MAX_PAGINAS", 60, int)
    max_pixeles: int = 60_000_000
    procesos: int = _env("CALIDAD_PROCESOS", 0, int)          # 0: la mitad de los nucleos, hasta 4
    paralelo_desde: int = _env("CALIDAD_PARALELO_DESDE", 6, int)  # paginas para repartir en procesos
    umbral_ok: float = _env("CALIDAD_UMBRAL_OK", 80, float)
    umbral_aviso: float = _env("CALIDAD_UMBRAL_AVISO", 50, float)
    ocr: bool = _env("CALIDAD_OCR", "1", lambda v: str(v) not in ("0", "no", "false"))
    ocr_lineas: int = _env("CALIDAD_OCR_LINEAS", 24, int)      # lineas que se reconocen por pagina
    # Rampas de la legibilidad: confianza del OCR por linea y cobertura de lo detectado
    ocr_conf_mala: float = _env("CALIDAD_OCR_CONF_MALA", 0.5, float)
    ocr_conf_buena: float = _env("CALIDAD_OCR_CONF_BUENA", 0.9, float)
    ocr_cob_mala: float = _env("CALIDAD_OCR_COBERTURA_MALA", 0.2, float)
    ocr_cob_buena: float = _env("CALIDAD_OCR_COBERTURA_BUENA", 0.85, float)
    depurar: bool = False          # modo prueba: cajas del texto detectado y desglose (solo API/UI)
    ocr_dpi: int = 200
    ocr_lado_max: int = 2000
    miniatura: int = 220                                       # lado mayor de la miniatura, px

    def __post_init__(self):
        if self.procesos <= 0:
            self.procesos = max(1, min(4, (os.cpu_count() or 2) // 2))
