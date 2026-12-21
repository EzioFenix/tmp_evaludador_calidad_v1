import io
import zipfile

import numpy as np
import pytest
from PIL import Image

import generador as g
from evaluador_calidad import Config, DocumentoInvalido, evaluar

BASE = g.hoja(300)


def pagina(imagen, dpi=300, bitonal=False, **opciones):
    opciones.setdefault("ocr", False)  # estas pruebas miran las medidas de imagen; el OCR, abajo
    r = evaluar(g.pdf_de_imagenes([imagen], dpi, bitonal), "a.pdf", Config(**opciones))
    return r["paginas_detalle"][0]


def test_una_hoja_limpia_saca_100():
    p = pagina(BASE)
    assert (p["puntaje"], p["estado"], p["problemas"], p["modo"]) == (100.0, "ok", [], "gris")


@pytest.mark.parametrize("defecto,codigo,estado", [
    (lambda: g.desenfocar(BASE, 3.0), "BLURRY_TEXT", "reject"),
    (lambda: g.oscurecer(BASE, 0.3), "UNDEREXPOSED", "reject"),
    (lambda: g.quemar(BASE, 120), "OVEREXPOSED", "ok")])
def test_cada_defecto_de_legibilidad_se_nombra_y_baja_el_puntaje(defecto, codigo, estado):
    p = pagina(defecto())
    assert codigo in p["problemas"] and p["estado"] == estado and p["puntaje"] < 100


@pytest.mark.parametrize("defecto,codigo,minimo", [
    (lambda: g.girar(BASE, 3), "HEAVY_SKEW", 75),
    (lambda: g.banda_oscura(BASE), "DARK_BORDER", 70),
    (lambda: g.hoja(300, desplazar=(-330, 0)), "CLIPPED_MARGIN", 85)])
def test_cortado_inclinado_o_sombra_solo_se_avisan(defecto, codigo, minimo):
    p = pagina(defecto())
    assert codigo in p["observaciones"] and codigo not in p["problemas"]
    assert minimo <= p["puntaje"] < 100
    assert pagina(defecto(), ocr=True)["estado"] == "ok"  # y si se lee, no impiden aprobar


def test_baja_resolucion_topa_el_puntaje_en_30():
    p = pagina(g.reducir(BASE, 300, 100), 100)
    assert p["puntaje"] == 30 and p["observaciones"] == ["LOW_DPI"] and p["dpi"] == 100


def test_el_puntaje_baja_al_empeorar_el_desenfoque():
    puntos = [pagina(g.desenfocar(BASE, s))["puntaje"] for s in (0.6, 2.2, 3.0)]
    assert puntos[0] > puntos[1] > puntos[2]


def test_blanca_y_negra():
    blanca = pagina(np.full_like(BASE, 245))
    assert (blanca["tipo"], blanca["puntaje"], blanca["problemas"]) == ("blanca", None, ["BLANK_PAGE"])
    negra = pagina(np.full_like(BASE, 8))
    assert (negra["puntaje"], negra["estado"], negra["problemas"]) == (1.0, "reject", ["BLACK_PAGE"])  # la escala empieza en 1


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
    pdf = g.pdf_de_imagenes([BASE, g.desenfocar(BASE, 6.0), BASE], 300)
    r = evaluar(pdf, "a.pdf", Config(), miniaturas=True)
    assert (r["estado"], r["peor_pagina"], r["escaneadas"]) == ("reject", 2, 3)
    assert r["puntaje"] == r["paginas_detalle"][1]["puntaje"] < r["paginas_detalle"][0]["puntaje"]
    assert "puntaje_medio" not in r and "legibilidad" not in r  # un solo numero
    assert r["paginas_detalle"][0]["miniatura"][:2] == b"\xff\xd8"  # JPEG


def test_pdf_digital_tambien_se_evalua():
    r = evaluar(g.pdf_digital("Contrato de prueba " * 8), "a.pdf", Config())
    p = r["paginas_detalle"][0]
    assert (p["origen"], p["tipo"], p["dpi"]) == ("digital", "escaneo", None)
    assert r["estado"] == "ok" and p["problemas"] == []
    assert p["notas"]["resolucion"] is None and p["notas"]["exposicion"] is None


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
    r = evaluar(g.pdf_de_imagenes([BASE] * 3, 300), "a.pdf", Config(paralelo_desde=99, ocr=False))
    assert all(p["ms"] < 400 for p in r["paginas_detalle"])


@pytest.mark.parametrize("dpi,estado", [(150, "reject"), (199, "reject"), (200, "ok"), (300, "ok")])
def test_sin_ocr_menos_de_200_ppp_siempre_se_rechaza(dpi, estado):
    p = pagina(g.reducir(BASE, 300, dpi), dpi)
    assert p["estado"] == estado and p["puntaje"] <= 100
    assert ("LOW_DPI" in p["observaciones"]) == (estado == "reject")
    if estado == "reject":
        assert p["puntaje"] <= 49


def test_texto_legible_se_reconoce():
    p = pagina(BASE, ocr=True)
    assert p["lectura"]["legibilidad"] >= 0.9 and p["estado"] == "ok"


def test_texto_ilegible_se_rechaza():
    p = pagina(g.ruido(g.desenfocar(BASE, 4), 60), ocr=True)
    assert p["estado"] == "reject" and "UNREADABLE_TEXT" in p["problemas"]


def test_el_ocr_atrapa_lo_que_las_medidas_de_imagen_no_ven():
    ilegible = g.ruido(g.desenfocar(BASE, 4), 60)
    assert pagina(ilegible)["estado"] == "ok"  # las medidas de imagen lo dejan pasar
    p = pagina(ilegible, ocr=True)
    assert p["estado"] == "reject" and "UNREADABLE_TEXT" in p["problemas"]


def test_si_el_ocr_lee_el_texto_el_desenfoque_no_rechaza():
    borrosa = g.desenfocar(BASE, 3.0)
    assert pagina(borrosa)["estado"] == "reject"
    p = pagina(borrosa, ocr=True)
    assert "BLURRY_TEXT" in p["problemas"] and p["estado"] == "warning"


def test_la_escala_se_ajusta_con_variables_de_entorno(monkeypatch):
    from evaluador_calidad import puntaje
    girada = g.girar(BASE, 3)
    normal = pagina(girada)["puntaje"]
    monkeypatch.setattr(puntaje, "PESOS", dict(puntaje.PESOS))
    monkeypatch.setattr(puntaje, "OBSERVACIONES", set(puntaje.OBSERVACIONES))
    monkeypatch.setenv("CALIDAD_PESO_INCLINACION", "6")
    monkeypatch.setenv("CALIDAD_OBSERVACIONES", "CLIPPED_MARGIN")
    puntaje._leer_escala()
    p = pagina(girada)
    assert p["puntaje"] < normal - 20 and "HEAVY_SKEW" in p["problemas"]


def test_rampa_invalida_da_un_error_claro(monkeypatch):
    from evaluador_calidad import puntaje
    monkeypatch.setattr(puntaje, "RAMPAS", dict(puntaje.RAMPAS))
    monkeypatch.setenv("CALIDAD_RAMPA_DPI", "100")
    with pytest.raises(ValueError, match="CALIDAD_RAMPA_DPI"):
        puntaje._leer_escala()


@pytest.mark.parametrize("dpi", [51, 100, 150])
def test_pocos_ppp_no_rechazan_si_el_texto_se_lee(dpi):
    p = pagina(g.reducir(BASE, 300, dpi), dpi, ocr=True)
    assert p["semaforo"] == "verde" and "LOW_DPI" in p["observaciones"]
    assert p["calculo"]["tope"] is None


def test_sin_ocr_el_minimo_de_ppp_sigue_topando_el_puntaje():
    p = pagina(g.reducir(BASE, 300, 150), 150, ocr=False)
    assert p["estado"] == "reject" and p["calculo"]["tope"] == 49 and "ppp" in p["calculo"]["tope_por"]


@pytest.mark.parametrize("radio,esperado", [(0.03, "verde"), (0.06, "amarillo"), (0.12, "amarillo")])
def test_los_reflejos_se_detectan_y_restan(radio, esperado):
    p = pagina(g.reflejo(BASE, radio=radio), ocr=True)
    assert "GLARE" in p["problemas"] and p["valores"]["reflejos"] > 0.01
    assert p["semaforo"] == esperado and p["lectura"]["legibilidad"] > 0.9  # se lee, pero hay reflejo


def test_el_reflejo_se_ubica_para_el_modo_prueba():
    p = pagina(g.reflejo(BASE, 0.6, 0.4, 0.06), ocr=True, depurar=True)
    x0, y0, x1, y1 = p["depuracion"]["reflejos"][0]
    assert x0 < 0.6 < x1 and y0 < 0.4 < y1


@pytest.mark.parametrize("hoja", [
    lambda: BASE,                                                         # normal
    lambda: np.clip(BASE.astype(int) + 10, 0, 255).astype("uint8"),      # escaner con papel blanco puro
    lambda: g.reducir(BASE, 300, 51),                                    # reescalado: halos finos junto a las letras
    lambda: g.quemar(BASE, 120)])                                        # toda la pagina clara
def test_sin_reflejos_no_hay_falsos_positivos(hoja):
    dpi = 51 if hoja().shape[0] < 600 else 300
    p = pagina(hoja(), dpi, ocr=False)
    assert "GLARE" not in p["problemas"] and p["valores"]["reflejos"] < 0.005


@pytest.mark.parametrize("visible", [True, False])
def test_la_capa_de_texto_no_cambia_la_medida(visible):
    pdf = g.pdf_de_imagenes([g.desenfocar(BASE, 2.2)], 300)
    quitar = lambda r: {k: v for k, v in r["paginas_detalle"][0].items() if k not in ("ms", "capa_texto")}
    con = evaluar(g.con_texto(pdf, visible=visible), "a.pdf", Config())
    assert quitar(con) == quitar(evaluar(pdf, "a.pdf", Config()))
    assert con["paginas_detalle"][0]["capa_texto"] and con["avisos"]


def test_texto_digital_sobre_fondo_liso_se_mide_con_su_texto():
    fondo = g.pdf_de_imagenes([np.full_like(BASE, 255)], 300)
    r = evaluar(g.con_texto(fondo), "a.pdf", Config())
    assert r["paginas_detalle"][0]["tipo"] == "escaneo" and r["puntaje"] is not None


def test_si_la_mitad_del_texto_no_se_detecta_no_sale_gratis():
    mitad = BASE.copy()
    mitad[BASE.shape[0] // 2:] = g.desenfocar(BASE, 7)[BASE.shape[0] // 2:]
    p = pagina(mitad, ocr=True)
    # Las lineas que el OCR si encuentra se leen perfecto; lo que falla es la cobertura.
    assert p["lectura"]["lectura"] > 0.9 and 0.4 < p["lectura"]["cobertura"] < 0.6
    assert p["lectura"]["legibilidad"] < 0.6 and p["estado"] == "reject"


def test_una_pagina_con_poco_texto_nitido_no_pierde_puntos():
    p = pagina(g.hoja(300, lineas=6), ocr=True)
    assert (p["estado"], p["problemas"]) == ("ok", []) and p["valores"]["contraste"] > 150


def test_el_puntaje_con_ocr_sigue_a_la_legibilidad():
    puntos = [pagina(g.desenfocar(BASE, s), ocr=True)["puntaje"] for s in (2.0, 5.5, 6.0)]
    assert puntos[0] > 90 > puntos[1] > 50 > puntos[2]


def test_el_documento_senala_las_paginas_ilegibles_y_su_semaforo():
    pdf = g.pdf_de_imagenes([BASE, g.desenfocar(BASE, 6.0), BASE], 300)
    r = evaluar(pdf, "a.pdf", Config())
    assert r["paginas_ilegibles"] == [2] and r["semaforo"] == "rojo"
    assert "reescanear" in r["etiqueta"].lower() or "escanearlo" in r["etiqueta"]
    assert [p["semaforo"] for p in r["paginas_detalle"]] == ["verde", "rojo", "verde"]


@pytest.mark.parametrize("puntos,estado,semaforo", [
    (100, "ok", "verde"), (80, "ok", "verde"), (79.9, "warning", "amarillo"),
    (50.1, "warning", "amarillo"), (50, "reject", "rojo"), (1, "reject", "rojo")])
def test_cortes_del_semaforo(puntos, estado, semaforo):
    from evaluador_calidad import puntaje
    e = puntaje.estado(puntos, 80, 50)
    assert (e, puntaje.SEMAFORO[e][0]) == (estado, semaforo)


def test_la_escala_va_de_1_a_100():
    from evaluador_calidad import puntaje
    n = {"lectura": 0.0, "resolucion": 0.0, "exposicion": 0.0, "nitidez": 0.0, "encuadre": 0.0,
         "inclinacion": 0.0, "tinta": 0.0}
    assert puntaje.puntaje(n) == 1.0
    sin_resolucion = {k: v for k, v in n.items() if k != "resolucion"}  # esa nota tiene su propio tope
    legible = puntaje.puntaje({**sin_resolucion, "lectura": 1.0})
    assert 100 * (1 - puntaje.IMAGEN_PERDIDA_MAX) <= legible < 60  # imagen pesima: casi todo el recorte


def test_lo_que_se_lee_perfecto_nunca_baja_de_amarillo_por_la_imagen():
    from evaluador_calidad import puntaje
    peor_imagen = {"lectura": 1.0, "exposicion": 0.0, "nitidez": 0.0, "encuadre": 0.0,
                   "inclinacion": 0.0, "tinta": 0.0}  # sin resolucion: el minimo de ppp es otra regla
    assert puntaje.estado(puntaje.puntaje(peor_imagen), 80, 50) == "warning"


def test_una_imagen_perfecta_no_salva_un_texto_que_no_se_lee():
    from evaluador_calidad import puntaje
    n = {"lectura": 0.45, "exposicion": 1.0, "nitidez": 1.0, "resolucion": 1.0, "encuadre": 1.0,
         "inclinacion": 1.0, "tinta": 1.0}
    assert puntaje.estado(puntaje.puntaje(n), 80, 50) == "reject"


def test_lectura_parcial_se_avisa_aunque_no_sea_ilegible():
    p = pagina(g.desenfocar(BASE, 5.5), ocr=True)
    assert "PARTIAL_TEXT" in p["problemas"] and p["semaforo"] == "amarillo"


def test_modo_prueba_trae_las_cajas_sin_cambiar_el_puntaje():
    mitad = BASE.copy()
    mitad[BASE.shape[0] // 2:] = g.desenfocar(BASE, 7)[BASE.shape[0] // 2:]
    pdf = g.pdf_de_imagenes([mitad], 300)
    normal = evaluar(pdf, "a.pdf", Config())["paginas_detalle"][0]
    prueba = evaluar(pdf, "a.pdf", Config(depurar=True))["paginas_detalle"][0]
    assert "depuracion" not in normal and prueba["puntaje"] == normal["puntaje"]
    d = prueba["depuracion"]
    assert d["imagen"][:2] == b"\xff\xd8" and len(d["lineas"]) == prueba["lectura"]["lineas"]
    assert len(d["lineas"][0]["caja"]) == 4 and d["lineas"][0]["texto"] and d["huecos"]
    assert "depuracion" not in prueba["lectura"]  # no se duplica


def test_el_desglose_explica_el_puntaje():
    p = pagina(g.girar(BASE, 3), ocr=True)
    c = p["calculo"]
    assert c["legibilidad"] == 1.0 and 0 < c["puntos_que_resta_la_imagen"] < 20
    assert c["puntos_sin_imagen"] - c["puntos_que_resta_la_imagen"] == pytest.approx(p["puntaje"], abs=0.2)
    assert pagina(g.reducir(BASE, 300, 150), 150, ocr=True)["calculo"]["tope"] is None
