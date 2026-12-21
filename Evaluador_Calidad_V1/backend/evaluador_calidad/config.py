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
    miniatura: int = 220                                       # lado mayor de la miniatura, px

    def __post_init__(self):
        if self.procesos <= 0:
            self.procesos = max(1, min(4, (os.cpu_count() or 2) // 2))
