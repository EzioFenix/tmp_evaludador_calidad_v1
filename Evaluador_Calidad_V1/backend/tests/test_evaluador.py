import io
import zipfile

import numpy as np
import pytest
from PIL import Image

import generador as g
from evaluador_calidad import Config, DocumentoInvalido, evaluar

BASE = g.hoja(300)


def pagina(imagen, dpi=300, bitonal=False, **opciones):
    r = evaluar(g.pdf_de_imagenes([imagen], dpi, bitonal), "a.pdf", Config(**opciones))
    return r["paginas_detalle"][0]


def test_una_hoja_limpia_saca_100():
    p = pagina(BASE)
    assert (p["puntaje"], p["estado"], p["problemas"], p["modo"]) == (100.0, "ok", [], "gris")


@pytest.mark.parametrize("defecto,codigo,estado", [
    (lambda: g.desenfocar(BASE, 3.0), "BLURRY_TEXT", "reject"),
    (lambda: g.girar(BASE, 3), "HEAVY_SKEW", "warning"),
    (lambda: g.oscurecer(BASE, 0.3), "UNDEREXPOSED", "reject"),
    (lambda: g.quemar(BASE, 120), "OVEREXPOSED", "ok"),
    (lambda: g.banda_oscura(BASE), "DARK_BORDER", "warning"),
    (lambda: g.hoja(300, desplazar=(-330, 0)), "CLIPPED_MARGIN", "ok")])
def test_cada_defecto_se_nombra_y_baja_el_puntaje(defecto, codigo, estado):
    p = pagina(defecto())
    assert codigo in p["problemas"] and p["estado"] == estado and p["puntaje"] < 100


def test_baja_resolucion_topa_el_puntaje_en_30():
    p = pagina(g.reducir(BASE, 300, 100), 100)
    assert p["puntaje"] == 30 and p["problemas"] == ["LOW_DPI"] and p["dpi"] == 100


def test_el_puntaje_baja_al_empeorar_el_desenfoque():
    puntos = [pagina(g.desenfocar(BASE, s))["puntaje"] for s in (0.6, 2.2, 3.0)]
    assert puntos[0] > puntos[1] > puntos[2]


def test_blanca_y_negra():
    blanca = pagina(np.full_like(BASE, 245))
    assert (blanca["tipo"], blanca["puntaje"], blanca["problemas"]) == ("blanca", None, ["BLANK_PAGE"])
    negra = pagina(np.full_like(BASE, 8))
    assert (negra["puntaje"], negra["estado"], negra["problemas"]) == (0.0, "reject", ["BLACK_PAGE"])


def test_bitonal_no_mide_nitidez_y_detecta_motas():
    limpia = pagina(g.binarizar(BASE), bitonal=True)
    assert limpia["modo"] == "bitonal" and limpia["notas"]["nitidez"] is None
    assert limpia["puntaje"] == 100
    sucia = pagina(g.binarizar(g.sal_y_pimienta(BASE, 0.005)), bitonal=True)
    assert "NOISY" in sucia["problemas"] and sucia["puntaje"] < 60


def test_modo_color():
    color = g.en_color(BASE, (1.0, 0.45, 0.2))  # tinte azul fuerte
    assert pagina(color)["modo"] == "color"


def test_el_documento_vale_lo_que_su_peor_pagina():
    pdf = g.pdf_de_imagenes([BASE, g.desenfocar(BASE, 3.0), BASE], 300)
    r = evaluar(pdf, "a.pdf", Config(), miniaturas=True)
    assert (r["estado"], r["peor_pagina"], r["escaneadas"]) == ("reject", 2, 3)
    assert r["puntaje"] == r["paginas_detalle"][1]["puntaje"] < r["puntaje_medio"]
    assert r["paginas_detalle"][0]["miniatura"][:2] == b"\xff\xd8"  # JPEG


def test_pdf_digital_no_se_evalua():
    r = evaluar(g.pdf_digital(), "a.pdf", Config())
    assert (r["estado"], r["puntaje"], r["paginas_detalle"][0]["tipo"]) == ("na", None, "digital")
    assert r["avisos"]


def test_repartir_en_procesos_da_lo_mismo_que_en_uno():
    imagenes = [BASE, g.girar(BASE, 3), g.desenfocar(BASE, 2.2), g.oscurecer(BASE, .45)] * 2
    pdf = g.pdf_de_imagenes(imagenes, 300)
    uno = evaluar(pdf, "a.pdf", Config(paralelo_desde=99))
    varios = evaluar(pdf, "a.pdf", Config(paralelo_desde=2, procesos=2))
    quitar = lambda r: [{k: v for k, v in p.items() if k != "ms"} for p in r["paginas_detalle"]]
    assert quitar(uno) == quitar(varios) and uno["puntaje"] == varios["puntaje"]


def test_imagen_suelta_con_y_sin_resolucion_declarada():
    declarada = evaluar(g.imagen_a_bytes(BASE, dpi=(300, 300)), "a.png", Config())
    assert declarada["paginas_detalle"][0]["dpi"] == 300
    sin = evaluar(g.imagen_a_bytes(BASE), "a.png", Config())
    p = sin["paginas_detalle"][0]
    assert p["dpi_estimado"] and 250 < p["dpi"] <= 300  # lado largo / 11 pulgadas


def test_tiff_de_varias_paginas():
    salida = io.BytesIO()
    hojas = [Image.fromarray(x) for x in (BASE, g.oscurecer(BASE, .3))]
    hojas[0].save(salida, "TIFF", save_all=True, append_images=hojas[1:], dpi=(300, 300))
    r = evaluar(salida.getvalue(), "a.tif", Config())
    assert (r["formato"], r["paginas"], r["peor_pagina"]) == ("tiff", 2, 2)


def test_docx_y_xlsx_no_son_escaneos():
    for nombre, interno in (("docx", "word/document.xml"), ("xlsx", "xl/workbook.xml")):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as z:
            z.writestr(interno, "<x/>")
        r = evaluar(buffer.getvalue(), f"a.{nombre}", Config())
        assert (r["formato"], r["estado"], r["puntaje"]) == (nombre, "na", None) and r["avisos"]


@pytest.mark.parametrize("datos", [b"", b"hola", b"%PDF-1.4 roto", b"PK\x03\x04no"])
def test_entradas_invalidas(datos):
    with pytest.raises(DocumentoInvalido):
        evaluar(datos, "a", Config())


def test_limites():
    with pytest.raises(DocumentoInvalido, match="máximo"):
        evaluar(g.pdf_de_imagenes([BASE] * 3, 300), "a.pdf", Config(max_paginas=2))
    with pytest.raises(DocumentoInvalido, match="MB"):
        evaluar(bytes(2 * 1024 * 1024), "a.pdf", Config(max_mb=1))


def test_rapido_en_cpu():
    # Cota holgada (maquinas lentas, CI): la medicion real son ~30 ms por pagina.
    r = evaluar(g.pdf_de_imagenes([BASE] * 3, 300), "a.pdf", Config(paralelo_desde=99))
    assert all(p["ms"] < 400 for p in r["paginas_detalle"])


@pytest.mark.parametrize("dpi,estado", [(150, "reject"), (199, "reject"), (200, "ok"), (300, "ok")])
def test_menos_de_200_ppp_siempre_se_rechaza(dpi, estado):
    p = pagina(g.reducir(BASE, 300, dpi), dpi)
    assert p["estado"] == estado and p["puntaje"] <= 100
    assert ("LOW_DPI" in p["problemas"]) == (estado == "reject")
    if estado == "reject":
        assert p["puntaje"] <= 49
