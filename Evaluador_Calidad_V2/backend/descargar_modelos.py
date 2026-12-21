"""Descarga (una sola vez) y carga los modelos del OCR en backend/modelos/."""
import numpy as np

from evaluador_calidad import ocr

ocr._obtener_motor()
ocr.leer(np.full((200, 600), 255, np.uint8))
print("Modelos en", ocr.MODELOS)
