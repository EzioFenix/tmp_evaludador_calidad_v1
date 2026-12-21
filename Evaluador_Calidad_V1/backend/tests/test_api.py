import io

from fastapi.testclient import TestClient

import generador as g
from app.main import app

BASE = g.hoja(300)


def subir(cliente, datos, nombre="a.pdf", **params):
    return cliente.post("/api/evaluar", params=params, files={"archivo": (nombre, datos)})


def test_evaluar_devuelve_puntaje_y_miniaturas():
    with TestClient(app) as cliente:
        r = subir(cliente, g.pdf_de_imagenes([BASE, g.desenfocar(BASE, 3.0)], 300))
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
