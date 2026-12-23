import io
import zipfile

import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
import pytest
from fastapi.testclient import TestClient
from PIL import Image

import generador as g
from app.main import app
from evaluador_calidad import Config, DocumentoInvalido, entrada, evaluar, vistas

BASE = g.hoja(300)
DOBLE = "Se ve doble por el texto encimado."


def revisar(imagen, dpi=300, **opciones):
    return evaluar(g.pdf_de_imagenes([imagen], dpi), "a.pdf", Config(**opciones))


@pytest.mark.parametrize("vueltas", [1, 2, 3])
def test_volteada_se_detecta_se_endereza_y_no_quita_puntos(vueltas):
    r = revisar(np.ascontiguousarray(np.rot90(BASE, vueltas)))
    assert (r["puntaje"], r["texto"]) == (100, "Está volteada, pero se lee bien.")


@pytest.mark.parametrize("vueltas", [0, 1, 2, 3])
def test_el_giro_tambien_se_detecta_con_pocos_ppp(vueltas):
    r = revisar(np.ascontiguousarray(np.rot90(g.reducir(BASE, 300, 51), vueltas)), 51)
    assert r["semaforo"] == "verde" and ("volteada" in r["texto"]) == (vueltas > 0)


def test_una_hoja_limpia():
    r = revisar(BASE)
    assert (r["puntaje"], r["semaforo"], r["texto"]) == (100, "verde", "Se ve bien.")


def test_muy_borrosa_es_roja_y_dice_dos_cosas_sencillas():
    r = revisar(g.desenfocar(BASE, 6.0))
    assert r["semaforo"] == "rojo" and r["texto"] == "No se puede leer y está borrosa."


def test_reflejo():
    r = revisar(g.reflejo(BASE, radio=0.12))
    assert r["semaforo"] == "verde" and "brillos" in r["texto"]  # se lee: se avisa, pero pesa poco


def test_nunca_mas_de_dos_cosas_ni_palabras_tecnicas():
    mala = g.banda_oscura(g.girar(g.oscurecer(g.desenfocar(BASE, 4), 0.4), 4))
    texto = revisar(mala)["texto"]
    assert texto.count(" y ") == 1 and "_" not in texto and "\n" not in texto


def test_baja_resolucion_que_se_lee_sigue_en_verde():
    assert revisar(g.reducir(BASE, 300, 51), 51)["semaforo"] == "verde"


def test_solo_se_revisa_la_primera_hoja():
    mala = g.desenfocar(BASE, 8.0)
    assert evaluar(g.pdf_de_imagenes([BASE] + [mala] * 70, 72))["semaforo"] == "verde"


def test_imagen_suelta_y_tiff_de_varias_hojas():
    assert evaluar(g.imagen_a_bytes(BASE, dpi=(300, 300)))["puntaje"] == 100
    salida = io.BytesIO()
    hojas = [Image.fromarray(BASE), Image.fromarray(np.zeros_like(BASE))]
    hojas[0].save(salida, "TIFF", save_all=True, append_images=hojas[1:], dpi=(300, 300))
    assert evaluar(salida.getvalue())["puntaje"] == 100


@pytest.mark.parametrize("capa", [g.con_texto, g.con_texto_anidado])
def test_texto_duplicado_nunca_sale_en_verde(capa):
    r = evaluar(capa(g.pdf_de_imagenes([BASE], 300)))
    assert (r["puntaje"], r["semaforo"], r["texto"]) == (79, "amarillo", DOBLE)


def test_escaneo_en_blanco_y_negro_con_y_sin_texto_encimado():
    pdf = g.pdf_de_imagenes([g.binarizar(BASE)], 300, bitonal=True)  # sin binarizar, Pillow mete puntitos
    assert evaluar(pdf)["puntaje"] == 100
    assert evaluar(g.con_texto(pdf))["puntaje"] == 79


def test_el_texto_sobre_papel_en_blanco_si_cuenta():
    pdf = g.pdf_de_imagenes([g.hoja(300, 6)], 300)  # solo 6 renglones arriba; abajo, papel en blanco
    con = g.con_texto(pdf, lineas=12)               # los renglones de abajo de la capa caen en lo blanco
    antes, despues = (entrada.primera_hoja(p, Config()).gris for p in (pdf, con))
    mitad = antes.shape[0] // 3
    assert (despues[mitad:] < 100).sum() > (antes[mitad:] < 100).sum() + 500


@pytest.mark.parametrize("renglones, datos", [(3, 0), (10, 14)])  # pocos renglones; formulario lleno
def test_pocos_renglones_dobles_tambien_se_avisan(renglones, datos):
    pdf = g.pdf_de_imagenes([g.hoja(300, 10)], 300)
    for i in range(renglones):  # justo encima de cada renglon escaneado
        pdf = g.con_texto(pdf, (g.FRASES * 2)[(i * 7) % 60:][:95], lineas=1, tamano=10.5, x=73, y=711 - i * 15.84)
    for i in range(datos):      # en papel en blanco
        pdf = g.con_texto(pdf, "Dato 12345", lineas=1, x=100, y=400 - i * 22)
    r = evaluar(pdf)
    assert (r["semaforo"], r["texto"]) == ("amarillo", DOBLE)


def test_las_anotaciones_tambien_se_ven():
    doc = pdfium.PdfDocument(g.pdf_de_imagenes([BASE], 300))
    pag = doc[0]
    nota = pdfium_c.FPDFPage_CreateAnnot(pag.raw, pdfium_c.FPDF_ANNOT_SQUARE)
    pdfium_c.FPDFAnnot_SetRect(nota, pdfium_c.FS_RECTF(60, 700, 550, 400))
    pdfium_c.FPDFAnnot_SetColor(nota, pdfium_c.FPDFANNOT_COLORTYPE_InteriorColor, 0, 0, 0, 255)
    pdfium_c.FPDFPage_CloseAnnot(nota)
    salida = io.BytesIO()
    doc.save(salida)
    assert (entrada.primera_hoja(salida.getvalue(), Config()).gris < 30).mean() > 0.2


@pytest.mark.parametrize("opciones", [{"visible": False}, {"lineas": 1, "texto": "Pagina 1"}])
def test_capa_invisible_o_un_pie_de_pagina_no_avisan(opciones):
    r = evaluar(g.con_texto(g.pdf_de_imagenes([BASE], 300), **opciones))
    assert (r["puntaje"], r["texto"]) == (100, "Se ve bien.")


def test_digital_blanca_y_negra():
    assert evaluar(g.pdf_digital())["puntaje"] is not None
    blanca = revisar(np.full_like(BASE, 255))
    assert blanca["puntaje"] is None and blanca["texto"] == "La primera hoja está en blanco."
    negra = revisar(np.zeros_like(BASE))
    assert negra["semaforo"] == "rojo" and negra["texto"] == "La hoja salió toda negra."


def test_word_y_basura_se_explican():
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w") as z:
        z.writestr("word/document.xml", "<x/>")
    for datos in (salida.getvalue(), b"hola", b""):
        with pytest.raises(DocumentoInvalido):
            evaluar(datos)


def test_api():
    with TestClient(app) as cliente:
        r = cliente.post("/api/evaluar", files={"archivo": ("a.pdf", g.pdf_de_imagenes([BASE], 300))})
        assert set(r.json()) == {"archivo", "puntaje", "estado", "semaforo", "texto", "milisegundos"}
        assert cliente.post("/api/evaluar", files={"archivo": ("a.pdf", b"hola")}).status_code == 422
        assert cliente.get("/").headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("capa", [g.con_texto, g.con_texto_anidado])
@pytest.mark.parametrize("modo", ["auto", "texto", "todo", "imagen"])
def test_las_vistas_quitan_el_texto_doble(capa, modo):
    pdf = g.pdf_de_imagenes([BASE], 300)
    limpio = vistas.vista(capa(pdf), modo)
    antes, despues = (entrada.primera_hoja(p, Config()) for p in (pdf, limpio))
    assert not despues.encimado
    assert np.abs(antes.gris.astype(int) - despues.gris).mean() < 3
