"""Muestra como se dibuja el texto encimado en este equipo:  python diagnostico.py  ->  diagnostico.png"""
import platform
import sys

sys.path.insert(0, "tests")
import cv2
import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

import generador as g

datos = g.con_texto(g.pdf_de_imagenes([g.hoja(300, 6)], 300), lineas=12)
doc = pdfium.PdfDocument(datos)
pag = doc[0]


def dibujar(nombre):
    a = pag.render(scale=150 / 72, grayscale=True).to_numpy()
    a = a.reshape(a.shape[:2]).copy()
    print(f"{nombre:10} oscuros={int((a < 100).sum()):7}  grises={int((a < 200).sum()):7}")
    return a


textos = list(pag.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_TEXT]))
print(platform.system(), "pdfium", pdfium.version.PDFIUM_INFO, "| textos:", len(textos))
print("modo:", pdfium_c.FPDFTextObj_GetTextRenderMode(textos[0].raw),
      "| caja:", [round(x) for x in textos[0].get_bounds()])
con = dibujar("con texto")
for t in textos:
    pdfium_c.FPDFTextObj_SetTextRenderMode(t.raw, pdfium_c.FPDF_TEXTRENDERMODE_INVISIBLE)
sin = dibujar("sin texto")
alto = con.shape[0] // 3
cv2.imwrite("diagnostico.png", np.hstack([con[:alto], np.zeros((alto, 8), np.uint8), sin[:alto]]))
print("Imagen guardada: diagnostico.png  (izquierda con texto, derecha sin texto)")
