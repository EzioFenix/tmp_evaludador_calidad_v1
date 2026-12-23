# Revisor de escaneos V3

Versión rápida y sencilla: revisa **sólo la primera hoja** y entrega **un puntaje** (1 a 100), un color y
**una frase** con las dos cosas que más pesan, sin lenguaje técnico.

| Color | Puntaje | Qué hacer |
|---|---|---|
| 🟢 verde | 80 o más | Se lee |
| 🟡 amarillo | 51 a 79 | Posible lectura: revísalo |
| 🔴 rojo | 50 o menos | Vuelve a escanearlo |

## Uso

macOS / Linux: `./setup.sh` y luego `./run.sh`. Windows: `.\setup.ps1` y luego `.\run.ps1`.
Abre `http://127.0.0.1:8001` (el mismo puerto que V2: corre una a la vez o cambia `CALIDAD_PUERTO`).

El `.venv` es uno solo, en la raíz del repositorio. Los modelos del OCR vienen en `backend/modelos/`.

Por consola, con el Python del `.venv` y desde `backend/`:

```
python evaluar.py carpeta_o_archivo
 72  amarillo  contrato.pdf: Tiene brillos que tapan el texto.
```

Si la hoja viene de lado o de cabeza se detecta, se endereza antes de medir y se avisa sin quitar puntos.
El OCR lee en dos pasos: 9 líneas y, sólo si hay duda, otras 9.

La hoja se mide **limpia**: el texto (OCR) que repite lo que ya está en la imagen se quita antes de
medir. Pero en un visor ese PDF se ve doble, así que **nunca sale en verde** (máximo 79) y la frase lo dice.
El texto sobre papel en blanco, los formularios y las anotaciones son contenido y sí cuentan. Una capa
invisible (PDF buscable) no se menciona.

**Ver** (en cada PDF de la lista) muestra el original junto a la hoja sin texto doble, con la casilla
"Quitar texto doble" activada y varios métodos para compararlos. No cambia el puntaje ni el archivo.

Acepta PDF e imágenes. Word y Excel se rechazan porque no son escaneos.

## Cambios frente a V2

- Sólo la primera hoja (en un TIFF, el primer cuadro); no hay límite de páginas.
- Sin cajas, modo prueba, miniaturas, CSV ni procesos en paralelo.
- El OCR lee hasta 18 líneas a 150 ppp (V2: 24 a 200).
- Detecta hojas volteadas (90°, 180° y 270°).
- Fórmula propia (abajo). Escala configurable en `.env` (ver `.env.example`).

## Cómo se calcula el puntaje

| Qué se mide | Puntos |
|---|---|
| Seguridad del OCR en lo que extrajo (lo que no detectó no cuenta) | 65 |
| Reflejos | 12 |
| Nitidez | 10 |
| Exposición | 8 |
| Resolución | 1.5 |
| Tinta y ruido | 1.5 |
| Encuadre | 1 |
| Inclinación | 1 |

Si una medida no aplica (nitidez, reflejos y exposición en blanco y negro), sus puntos se reparten entre las
otras de los 35. Con menos de 3 líneas de texto no hay OCR que valga y se califica sólo la imagen.
