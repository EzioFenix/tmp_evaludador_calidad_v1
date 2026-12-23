"""Descarga (una sola vez) y carga los modelos del OCR en backend/modelos/."""
import numpy as np

from evaluador_calidad import ocr

hoja = np.full((200, 600), 255, np.uint8)
_, cajas = ocr.orientar(hoja)
ocr.leer(hoja, cajas)
print("Modelos en", ocr.MODELOS)
