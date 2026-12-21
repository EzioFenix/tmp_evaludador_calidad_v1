# Evaluador de calidad de escaneos V2

Sube PDF, DOCX, XLSX o imágenes por la interfaz web y obtén un **puntaje de 0 a 100 %** por página y por documento, con el motivo (códigos como `LOW_DPI`, `BLURRY_TEXT`, `HEAVY_SKEW`). Todo corre en **CPU** con Python (OpenCV + numpy + pypdfium2); además comprueba que el texto se lea con un OCR pequeño (RapidOCR, modelos PP-OCRv6 tiny en ONNX). Funciona en macOS, Linux y Windows.

## Uso

| | macOS / Linux | Windows (PowerShell) |
|---|---|---|
| Instalar (una vez) | `./setup.sh` | `.\setup.ps1` |
| Arrancar | `./run.sh` | `.\run.ps1` |

Requiere Python 3.12+. El entorno `.venv` es **uno solo, en la raíz del repositorio**, compartido por todas las versiones (`../requirements.txt`). Los modelos del OCR (6,6 MB) ya vienen incluidos en `backend/modelos/`; el setup sólo los descarga si faltan. Abre `http://127.0.0.1:8001`. Configuración opcional en `.env` (ver `.env.example`).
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

**Python** (instalar en tu proyecto con `pip install ruta/a/Evaluador_Calidad_V2/backend`):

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

1. **Embudo.** El archivo se valida por contenido (no por extensión; límites 25 MB / 60 páginas, PDF con contraseña o corrupto → 422). Cada página PDF se clasifica: *escaneo* (imagen cubre la página), *digital* (texto vectorial) o *vacía* (sin puntaje). **En V2 las digitales también se evalúan**: se rasterizan y se miden igual, pero sin resolución, exposición ni mínimo de tinta (papel blanco puro y poca tinta son normales). DOCX/XLSX siguen sin evaluarse: `na` con aviso, porque no hay forma de convertirlos a imagen sin LibreOffice.
2. **Se renderiza una sola vez** a ~150 dpi en gris (lado mayor ≤1800 px); todas las métricas salen de esa matriz. Página en blanco → `blank` sin puntaje; página negra → 0 (`BLACK_PAGE`).
3. **Seis submétricas** (0–1, rampas lineales en `puntaje.py`): resolución efectiva (dpi de la imagen incrustada), exposición/contraste (percentiles del histograma), nitidez por bloques (Laplaciano normalizado, sólo bloques con contenido), encuadre (tinta en el borde, sombras), inclinación (perfil de proyección, ±6°) y tinta/ruido (densidad Otsu; motas para 1 bit).
4. **Modo**: color / gris / bitonal (sólo si el PDF/imagen es de 1 bit). En bitonal no se mide nitidez y el ruido se cuenta como motas.
5. **Puntaje** = media geométrica ponderada (pesos de la tabla de la versión 2.1) con **topes duros** (dpi inservible → ≤30, **menos de 200 ppp → máximo 49 % (siempre `reject`, `LOW_DPI`; configurable con `CALIDAD_DPI_MINIMO`)**, exposición o nitidez en el piso → ≤35/40).
6. **Documento = peor página escaneada.** Estado: `ok` ≥80, `warning` 50–79, `reject` <50. También se reporta promedio y página peor.
7. **Rendimiento**: ~30–60 ms por página sin OCR y ~0,6 s con OCR (Mac Apple Silicon, página sintética). PDFs de ≥6 páginas se reparten en un pool persistente de procesos (`spawn`, `cv2.setNumThreads(1)`, seguro en Windows); si el pool falla, se evalúa en serie.

## Versión 2.1: un solo número y un semáforo

Cada página (y cada documento, que vale lo que su peor página) tiene **un puntaje de 1 a 100 %** y un semáforo:

| Semáforo | Puntaje | Significado |
|---|---|---|
| 🟢 Verde: **Legible** | 80 % o más | casi todo el texto se puede extraer |
| 🟡 Amarillo: **Posible lectura** | más de 50 % y menos de 80 % | una parte no se lee, o la imagen es mala: revisar |
| 🔴 Rojo: **Ilegible** | 50 % o menos | vuelve a escanearlo |

### Cómo se calcula

```
puntaje = 100 × legibilidad × (1 − pérdida por imagen)
```

**1. Legibilidad (0 a 1): lo que manda.** Es la parte del texto que se puede extraer, y es el techo del puntaje: con legibilidad 0.8 y una imagen perfecta sale 80; con 0.5, 50.

- *Lectura de las líneas:* se detectan las líneas y se leen 24 con OCR (RapidOCR, PP-OCRv6 tiny): un tercio de las más pequeñas, un tercio de las medianas y un tercio de las grandes, cada tercio con el peso de cuántas líneas tiene. Cada línea vale 0 con confianza ≤0.5 y 1 con ≥0.9.
- *Cobertura:* el detector no encuentra el texto muy borroso y eso no puede salir gratis (sin esto, una página con la mitad borrosa daba 100 %). Se mira qué fracción de los bloques con contenido cae dentro de líneas detectadas (0 con ≤20 %, 1 con ≥85 %).
- legibilidad = lectura × cobertura. Con menos de 3 líneas detectadas no hay base para opinar y decide sólo la imagen.

**2. Pérdida por imagen (0 a 0.45).** La calidad de imagen es la media geométrica ponderada de estas notas, y resta hasta 45 puntos:

| Nota | Peso | Qué mide |
|---|---|---|
| reflejos | 3 | manchas brillantes saturadas (flash, luz directa) que borran el texto |
| nitidez | 2 | desenfoque |
| exposición | 2 | papel, contraste contra la tinta real, tinta quemada o pálida |
| resolución | 0.5 | ppp de la imagen (casi nada: si el texto se lee, la resolución da igual) |
| encuadre | 0.5 | tinta o sombra en los bordes (cortado) |
| inclinación | 0.5 | ángulo del texto |
| tinta y ruido | 0.5 | exceso de tinta, motas |

Lo que más resta son los **reflejos** (una mancha saturada del 4 % de la página o más lleva la nota a 0: unos 28 puntos, dejando el puntaje en amarillo), la nitidez y la exposición. Por eso una página que se lee perfecto **nunca baja de ~57 por la imagen** (queda amarilla, no roja), y una que no se lee **nunca sube a verde** por tener buena imagen. Una imagen terrible (nitidez o exposición en 0) con el texto leído al 100 % da unos 70: amarillo.

**Observaciones, no problemas:** cortado (`CLIPPED_MARGIN`), `DARK_BORDER`, `HEAVY_SKEW` e `INK_HEAVY` se avisan aparte (gris en la interfaz) y restan poco (entre 5 y 10 puntos).

**Códigos del motivo:** `UNREADABLE_TEXT` (legibilidad < 50 %), `PARTIAL_TEXT` (< 80 %), `LOW_DPI`, `BLURRY_TEXT`, `UNDEREXPOSED`, `OVEREXPOSED`, `LOW_CONTRAST`, etc.

**Los ppp bajos no rechazan si el texto se lee:** `LOW_DPI` (menos de 200 ppp) es sólo un aviso. Un escaneo a 51 ppp que el OCR lee casi completo sale verde (~84). El tope de 49 por ppp (`CALIDAD_DPI_MINIMO`; 0 lo desactiva) sólo se aplica cuando no se pudo medir la lectura (sin OCR, o con menos de 3 líneas de texto). Página negra = 1. Sin OCR (`CALIDAD_OCR=0`) el puntaje es sólo la media de la imagen, con los topes de V1.

**Reflejos (`GLARE`):** una mancha es una zona *densa* de píxeles casi blancos y más claros que el papel (se ignora el borde de 4 %, donde el fondo del escáner es blanco). Los halos finos que deja un escaneo de pocos ppp junto a las letras no cuentan: medido, sin reflejo la densidad llega a 0,28 y con reflejo a 0,55–0,96, y el corte está en 0,4. Si toda la página ya está saturada (papel blanco puro) no se considera reflejo. En el modo prueba los reflejos salen en amarillo. Límite conocido: un reflejo que cubre más de la mitad del papel se confunde con papel muy claro. Si el PDF trae texto (OCR) encima del escaneo, se quita antes de medir.

### Ejemplos (páginas sintéticas, 300 ppp)

| Página | Puntaje | Semáforo |
|---|---|---|
| Limpia | 100 | 🟢 |
| Inclinada 3° / cortada / con sombra / sólo 2 líneas | 89–95 | 🟢 |
| Quemada o algo oscura, texto que se lee | 93–94 | 🟢 |
| Muy oscura, o muy pálida (el OCR aún lee todo) | 67–73 | 🟡 |
| Desenfoque 3 o 5 (el OCR lo lee todo) | 68–70 | 🟡 |
| Desenfoque 5,5 (se lee el 79 %) | 53 | 🟡 |
| Mitad de la página borrosa | 47 | 🔴 |
| Desenfoque 6, o borroso con ruido | 1 | 🔴 |
| 51 ppp que se lee casi todo | 84 | 🟢 |
| Reflejo de ~5 % de la página (el texto se lee) | 72 | 🟡 |
| Reflejo pequeño (~1 %) | 97 | 🟢 (con aviso `GLARE`) |
| 150 ppp sin OCR | 49 | 🔴 |

Sin OCR, la página con la mitad borrosa da 100 y el desenfoque con ruido da 81 (verde): por eso el OCR manda.

### Modo prueba 🧪 (activado por defecto en la interfaz)

Casilla arriba de la página. En el detalle de cada página muestra:

- la página con las **cajas del texto detectado**, en verde si se lee, ámbar si es dudosa y rojo si no se lee (línea gruesa = entra en la muestra del puntaje); en rosa, el **contenido que el detector no reconoció como texto** (es lo que baja la cobertura). **Haz clic en la página para ampliarla**: visor a pantalla completa con zoom (botones − / +, Ajustar, 100 %, 200 %, 300 %, o la rueda del ratón), arrastre para moverte y Esc para cerrar. Al pasar el cursor sobre una caja se ve el texto que extrajo el OCR y su confianza;
- el **cálculo**: legibilidad (lectura × cobertura) → puntos → lo que resta la imagen → tope, si lo hay;
- las líneas **peor leídas**, con el **texto que extrajo el OCR** y su confianza, para que juzgues tú si es legible;
- cuántas líneas se detectaron y qué legibilidad saldría si se leyeran **todas** (el puntaje usa sólo una muestra de 24).

Con `depurar=true` la API devuelve la página sin marcas (`depuracion.imagen`) y las cajas como coordenadas (`depuracion.lineas[].caja`, `depuracion.huecos`); la interfaz las dibuja encima como vectores. No cambia el puntaje; sólo agrega información (y cuesta más tiempo, porque lee todas las líneas). Por la API es `POST /api/evaluar?depurar=true`; sin ese parámetro no se devuelve nada de esto.

### Ajustar la escala

Todo está en `.env` (ver `.env.example`): `CALIDAD_UMBRAL_OK` (80) y `CALIDAD_UMBRAL_AVISO` (50), `CALIDAD_IMAGEN_PERDIDA_MAX` (0.45), los pesos `CALIDAD_PESO_*`, las rampas de confianza y de cobertura, `CALIDAD_RAMPA_*="malo,bueno"` y `CALIDAD_OBSERVACIONES`. Una rampa mal escrita da un error claro al arrancar. `GET /api/info` muestra los valores en uso.

**Ojo:** esto sale de páginas sintéticas. El OCR es más tolerante que una persona, y la cobertura puede penalizar páginas con fotos grandes (el detector no las toma por texto). Hay que calibrar con escaneos reales.

## Calibración (importante)

Las rampas y pesos se ajustaron con páginas **sintéticas** (`backend/tests/generador.py`), no con escaneos reales. Antes de fiarse de los umbrales: exporta el CSV con un lote real etiquetado (p. ej. "el detector de firmas acertó en esa página: sí/no") y ajusta `RAMPAS`/`PESOS` en `backend/evaluador_calidad/puntaje.py`, o ajusta una regresión logística sobre las seis notas.

## Limitaciones conocidas

- No detecta páginas giradas 90°/180°.
- "Bitonal" sólo se reconoce por metadatos de 1 bit; un escaneo en gris muy binarizado se trata como gris.
- Tinta de color claro (azul pálido) que se pierde al pasar a gris no se mide.
- Las pruebas pasan en macOS; la interfaz de V2 no se revisó en un navegador. En Windows sólo se comprobó que las dependencias con hash resuelven para win x64; no se ejecutó.

## Pruebas

`cd backend && ../../.venv/bin/python -m pytest` (Windows: `..\..\.venv\Scripts\python -m pytest`).
