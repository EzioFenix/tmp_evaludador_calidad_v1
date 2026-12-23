"""El modo dev observa sin cambiar nada, y sus mapas cuentan lo mismo que el motor."""
import sys

import numpy as np
import pytest
from fastapi.testclient import TestClient

import servidor  # pone el motor de la V3 en el camino de importación
import visuales
from evaluador_calidad import evaluar, metricas, ocr

sys.path.insert(0, str(servidor.V3 / "backend" / "tests"))
import generador as g  # noqa: E402

BASE = g.hoja(300)
CASOS = {"limpia": BASE, "borrosa": g.desenfocar(BASE, 6.0), "reflejo": g.reflejo(BASE, radio=0.12),
         "volteada": np.ascontiguousarray(np.rot90(BASE, 2)), "blanca": np.full_like(BASE, 250)}


@pytest.fixture(scope="module")
def cliente():
    with TestClient(servidor.app) as c:
        yield c


def subir(cliente, datos, nombre="a.pdf"):
    return cliente.post("/api/evaluar", files={"archivo": (nombre, datos)})


@pytest.mark.parametrize("caso", CASOS)
def test_mismo_resultado_que_produccion(cliente, caso):
    datos = g.pdf_de_imagenes([CASOS[caso]], 300)
    esperado = evaluar(datos, "a.pdf")
    recibido = subir(cliente, datos).json()
    for clave in ("puntaje", "semaforo", "estado", "texto"):
        assert recibido[clave] == esperado[clave]
    dev = recibido["dev"]
    assert dev["log"] and dev["vistas"][0]["imagen"].startswith("data:image/jpeg;base64,")


def test_informe_trae_vistas_lineas_y_calculo(cliente):
    dev = subir(cliente, g.pdf_de_imagenes([BASE], 300)).json()["dev"]
    assert [v["titulo"] for v in dev["vistas"]] == [
        "Original", "Lo que se mide", "Líneas leídas", "Cobertura", "Nitidez", "Reflejos y bordes"]
    assert dev["lineas"] and dev["lineas"][0]["texto"] and dev["calculo"]["puntaje"] == 100


def test_archivo_malo_devuelve_el_log(cliente):
    respuesta = subir(cliente, b"esto no es un pdf", "x.pdf")
    assert respuesta.status_code == 422 and respuesta.json()["dev"]["log"]


def test_los_mapas_cuentan_lo_mismo_que_el_motor():
    gris = g.reducir(g.desenfocar(BASE, 2.0), 300, 150)
    _, cajas = ocr.orientar(gris)
    contenido, cubierto = visuales.mapa_cobertura(gris, cajas)
    assert cubierto.sum() / contenido.sum() == pytest.approx(ocr._cobertura(gris, cajas))
    assert np.nanpercentile(visuales.mapa_nitidez(gris), 75) == pytest.approx(metricas.nitidez(gris)[0])
