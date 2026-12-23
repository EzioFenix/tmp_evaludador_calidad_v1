# Revisor de escaneos V3 · modo dev

La misma revisión que [la V3](../Evaluador_Calidad_V3/README.md), mostrando **por qué** salió cada puntaje.
Usa su motor y su `.env`, sin copiarlos ni modificarlos, así que los resultados son los mismos.

**Para producción basta con borrar esta carpeta.** La V3 no depende de ella.

## Uso

Primero instala la V3 (`setup.ps1` o `setup.sh`). Luego `.\run.ps1` (Windows) o `./run.sh` y abre
`http://127.0.0.1:8002`. Puede correr a la vez que la V3 (8001). Otro puerto: `CALIDAD_DEV_PUERTO`.

## Qué muestra por archivo

- **Visualizaciones** (clic para agrandar): original, lo que se mide, líneas leídas con su confianza,
  cobertura, nitidez por bloque, reflejos y bordes.
- **Cómo salió el puntaje:** legibilidad, calidad de imagen, nota y peso de cada medida, puntos que quita.
- **Líneas leídas** (el texto que entendió el OCR), **tiempos** por paso, **valores crudos**, **log** y
  descarga del informe en JSON.

El log también queda en la consola y en `logs/dev.log` (medidas y tiempos, sin el texto de los documentos).
El informe en pantalla y el JSON **sí** contienen el contenido del documento: es solo para uso local.

Los tiempos incluyen un poco de más por la observación; para medir velocidad usa la V3.

## Pruebas

Desde esta carpeta, con el Python del `.venv`: `python -m pytest -q`.

Se engancha a funciones internas del motor (`traza.py`). Si la V3 cambia de nombres o de cuentas, las
pruebas lo avisan.
