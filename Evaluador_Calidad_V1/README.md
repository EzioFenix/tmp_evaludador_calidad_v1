# Evaluador de calidad de escaneos V1

Sube PDF, DOCX, XLSX o imágenes por la interfaz web y obtén un **puntaje de 0 a 100 %** por página y por documento, con el motivo (códigos como `LOW_DPI`, `BLURRY_TEXT`, `HEAVY_SKEW`). Todo corre en **CPU** con Python (OpenCV + numpy + pypdfium2); no usa modelos de IA. Funciona en macOS, Linux y Windows.

## Uso

| | macOS / Linux | Windows (PowerShell) |
|---|---|---|
| Instalar (una vez) | `./setup.sh` | `.\setup.ps1` |
| Arrancar | `./run.sh` | `.\run.ps1` |

Requiere Python 3.12+. El entorno `.venv` está en la raíz del repositorio y lo comparten todas las versiones. Abre `http://127.0.0.1:8001`. Configuración opcional en `.env` (ver `.env.example`).
La interfaz permite arrastrar archivos o carpetas, ordena lo peor primero, filtra por estado y exporta un CSV con todas las submétricas (útil para calibrar).

API: `POST /api/evaluar` (campo `archivo`; `?miniaturas=false` las omite), `GET /api/info`, `GET /api/salud`.

## Integrarlo en otro sistema

**Línea de comandos** (archivos o carpetas; una línea JSON por archivo):

```bash
../.venv/bin/python backend/evaluar.py factura.pdf carpeta/
# Windows: ..\.venv\Scripts\python backend\evaluar.py factura.pdf carpeta\
```
Código de salida: `0` sin rechazos, `1` hay algún `reject`, `2` algún archivo no se pudo leer (o no se indicó ninguno).

**HTTP** (con `./run.sh` corriendo):

```bash
curl -F "archivo=@factura.pdf" "http://127.0.0.1:8001/api/evaluar?miniaturas=false"
```

**Python** (instalar en tu proyecto con `pip install ruta/a/Evaluador_Calidad_V1/backend`):

```python
from evaluador_calidad import evaluar, cerrar, DocumentoInvalido

if __name__ == "__main__":          # necesario: los PDF largos usan varios procesos
    with open("factura.pdf", "rb") as f:
        r = evaluar(f.read(), "factura.pdf")
    print(r["puntaje"], r["estado"], r["problemas"])
    cerrar()
```

`puntaje` es `None` cuando no hay nada escaneado que medir (`estado` `na` o `blank`). Un archivo ilegible lanza `DocumentoInvalido`.
`pip install` por sí solo usa rangos de versiones, no el archivo con hashes.

## Cómo puntúa

1. **Embudo.** El archivo se valida por contenido (no por extensión; límites 25 MB / 60 páginas, PDF con contraseña o corrupto → 422). Cada página PDF se clasifica: *escaneo* (imagen cubre la página), *digital* (texto vectorial, estado `na`) o *vacía*. DOCX/XLSX son digitales: `na` con aviso.
2. **Se renderiza una sola vez** a ~150 dpi en gris (lado mayor ≤1800 px); todas las métricas salen de esa matriz. Página en blanco → `blank` sin puntaje; página negra → 0 (`BLACK_PAGE`).
3. **Seis submétricas** (0–1, rampas lineales en `puntaje.py`): resolución efectiva (dpi de la imagen incrustada), exposición/contraste (percentiles del histograma), nitidez por bloques (Laplaciano normalizado, sólo bloques con contenido), encuadre (tinta en el borde, sombras), inclinación (perfil de proyección, ±6°) y tinta/ruido (densidad Otsu; motas para 1 bit).
4. **Modo**: color / gris / bitonal (sólo si el PDF/imagen es de 1 bit). En bitonal no se mide nitidez y el ruido se cuenta como motas.
5. **Puntaje** = media geométrica ponderada (resolución 2, exposición 2, nitidez 2, encuadre 1, inclinación 1, tinta 1) con **topes duros** (dpi inservible → ≤30, **menos de 200 ppp → máximo 49 % (siempre `reject`, `LOW_DPI`; configurable con `CALIDAD_DPI_MINIMO`)**, exposición o nitidez en el piso → ≤35/40).
6. **Documento = peor página escaneada.** Estado: `ok` ≥80, `warning` 50–79, `reject` <50. También se reporta promedio y página peor.
7. **Rendimiento**: ~30–60 ms por página. PDFs de ≥6 páginas se reparten en un pool persistente de procesos (`spawn`, `cv2.setNumThreads(1)`, seguro en Windows); si el pool falla, se evalúa en serie.

## Calibración (importante)

Las rampas y pesos se ajustaron con páginas **sintéticas** (`backend/tests/generador.py`), no con escaneos reales. Antes de fiarse de los umbrales: exporta el CSV con un lote real etiquetado (p. ej. "el detector de firmas acertó en esa página: sí/no") y ajusta `RAMPAS`/`PESOS` en `backend/evaluador_calidad/puntaje.py`, o ajusta una regresión logística sobre las seis notas.

## Limitaciones conocidas

- No detecta páginas giradas 90°/180°.
- "Bitonal" sólo se reconoce por metadatos de 1 bit; un escaneo en gris muy binarizado se trata como gris.
- Tinta de color claro (azul pálido) que se pierde al pasar a gris no se mide.
- Verificado en macOS (27 pruebas, UI en Chrome headless). En Windows sólo se comprobó que las dependencias con hash resuelven para win x64; no se ejecutó.

## Pruebas

`cd backend && ../../.venv/bin/python -m pytest` (Windows: `..\..\.venv\Scripts\python -m pytest`).
