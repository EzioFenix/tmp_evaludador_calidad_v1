"""Evaluador de calidad de escaneos, de 0 a 100, en CPU.

    from evaluador_calidad import evaluar
    resultado = evaluar(contenido_en_bytes, "contrato.pdf")
"""
from .config import Config
from .documento import cerrar, evaluar
from .entrada import DocumentoInvalido

__all__ = ["Config", "DocumentoInvalido", "cerrar", "evaluar"]
__version__ = "1.0.0"
