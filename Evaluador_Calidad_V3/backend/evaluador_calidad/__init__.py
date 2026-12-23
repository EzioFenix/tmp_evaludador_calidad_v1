"""Evaluador de calidad de escaneos V3: solo la primera hoja, un puntaje y una frase.

    from evaluador_calidad import evaluar
    evaluar(contenido_en_bytes, "contrato.pdf")  # {"puntaje": 72, "semaforo": "amarillo", "texto": ...}
"""
from .config import Config
from .documento import evaluar
from .entrada import DocumentoInvalido

__all__ = ["Config", "DocumentoInvalido", "evaluar"]
__version__ = "3.0.0"
