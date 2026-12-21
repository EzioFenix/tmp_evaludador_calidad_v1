import io

from fastapi.testclient import TestClient

import generador as g
from app.main import app

BASE = g.hoja(300)


def subir(cliente, datos, nombre="a.pdf", **params):
    return cliente.post("/api/evaluar", params=params, files={"archivo": (nombre, datos)})


def test_evaluar_devuelve_puntaje_y_miniaturas():
    with TestClient(app) as cliente:
        r = subir(cliente, g.pdf_de_imagenes([BASE, g.desenfocar(BASE, 6.0)], 300))
        sin = subir(cliente, g.pdf_de_imagenes([BASE], 300), miniaturas="false")
    j = r.json()
    assert r.status_code == 200 and j["estado"] == "reject" and j["peor_pagina"] == 2
    assert j["paginas_detalle"][0]["miniatura"].startswith("data:image/jpeg;base64,")
    assert "miniatura" not in sin.json()["paginas_detalle"][0]


def test_errores():
    with TestClient(app) as cliente:
        assert subir(cliente, b"hola").status_code == 422
        assert subir(cliente, bytes(26 * 1024 * 1024)).status_code == 413


def test_info_salud_y_pagina():
    with TestClient(app) as cliente:
        assert cliente.get("/api/salud").json() == {"estado": "ok"}
        assert cliente.get("/api/info").json()["umbral_ok"] == 80
        assert "Evaluador" in cliente.get("/").text


def test_modo_prueba_por_la_api():
    with TestClient(app) as cliente:
        normal = subir(cliente, g.pdf_de_imagenes([BASE], 300), miniaturas="false").json()
        prueba = subir(cliente, g.pdf_de_imagenes([BASE], 300), miniaturas="false", depurar="true").json()
    assert "depuracion" not in normal["paginas_detalle"][0]
    d = prueba["paginas_detalle"][0]["depuracion"]
    assert d["imagen"].startswith("data:image/jpeg;base64,") and d["lineas"]
    assert prueba["puntaje"] == normal["puntaje"]


def test_la_interfaz_se_revalida_siempre():
    with TestClient(app) as cliente:
        for ruta in ("/", "/app.js", "/estilos.css"):
            assert cliente.get(ruta).headers["cache-control"] == "no-cache"
        assert "cache-control" not in cliente.get("/api/salud").headers
        assert 'id="depurar"' in cliente.get("/").text  # la casilla que app.js busca
