# Mejoras para versión 2.0

## 1. Un solo entorno virtual en la raíz

Hoy cada versión crea su propio `Evaluador_Calidad_V1/backend/.venv`. Queremos uno solo, compartido:

```
tmp_evaludador_calidad_v1/
├── .venv/                  ← único entorno
├── requirements.txt        ← dependencias de todas las versiones (con hashes)
├── setup.sh / setup.ps1    ← crean .venv e instalan
├── Evaluador_Calidad_V1/
└── Evaluador_Calidad_V2/
```

- Pasar `setup.*` a la raíz; `run.sh`/`run.ps1` de cada versión usan `../.venv` (o la raíz recibe la versión: `./run.sh v2`).
- `.gitignore` en la raíz con `.venv/`; borrar `backend/.venv`.
- Actualizar el README (rutas `backend/.venv/bin/python` → `.venv/bin/python`).
- Riesgo: si V1 y V2 algún día necesitan versiones distintas de una librería, no caben en el mismo entorno. Regla: V2 no sube versiones sin probar V1 también (las pruebas de ambas corren en el setup).

## 2. Detectar si un escaneo es *realmente legible*

### Por qué falla hoy

El puntaje mide la **calidad de la imagen**, no si el **texto se puede leer**:

1. **No mide el tamaño de la letra.** Usa los ppp, pero lo que importa es cuántos píxeles mide cada carácter. Letra de 6 pt a 300 ppp puede ser ilegible, y letra de 14 pt a 150 ppp puede leerse bien.
2. **Confía en los ppp declarados.** Una imagen de 100 ppp ampliada y guardada como 300 ppp pasa el control `LOW_DPI`.
3. **Mide todo a 150 ppp.** El detalle fino que decide si la letra pequeña se lee se pierde al reducir.
4. **La nitidez es el percentil 75 de los bloques**, así que basta con que una cuarta parte de la página esté nítida. Media página borrosa puede salir `ok`.
5. **El contraste es global** (percentiles de toda la página), no entre la tinta y el papel. Tinta tenue o de color en una hoja limpia pasa.
6. **No mide** compresión JPEG agresiva, letras rotas o empastadas, ni páginas giradas 90°/180°.
7. **Calibración sintética.** Las rampas se ajustaron con páginas generadas, nunca con escaneos reales etiquetados.

### Propuesta

**A. Una referencia de verdad, para saber si es legible o no**
- Carpeta `muestras/` con escaneos reales etiquetados a mano (`legible` / `ilegible`, o el éxito del sistema que los consume).
- Un script `calibrar.py` que evalúe la carpeta y muestre aciertos, falsos `ok` y falsos `reject`, y el umbral óptimo. Sin esto no se puede afirmar si una mejora ayuda.
- Opcional: OCR (Tesseract) como oráculo automático. La confianza media por palabra sirve para etiquetar lotes grandes sin revisarlos a mano. Sólo se usaría para calibrar, no en el camino normal: es lento y necesita un binario externo.

**B. Nueva submétrica de `legibilidad`, medida sobre el texto mismo**
- Detectar los caracteres (componentes conexos tras un umbral adaptativo, filtrados por tamaño y forma).
- **Altura de carácter en píxeles a resolución nativa** (no a 150 ppp). Por debajo de ~10 px es ilegible y desde ~20 px está bien. Esta medida combina los ppp y el tamaño de letra.
- **Contraste local tinta/papel** alrededor de cada carácter.
- **Letras rotas o empastadas**: proporción de fragmentos diminutos y de componentes fusionados.
- **Nitidez en los bordes del trazo**: ancho del borde relativo a la altura de la letra. Usar la mediana o la fracción de bloques borrosos, no el percentil 75.
- Nuevos códigos: `SMALL_TEXT`, `FAINT_TEXT`, `BROKEN_CHARS`, `UPSCALED`, `ROTATED`.
- Tope duro: si la legibilidad es mala, `reject` aunque el resto esté bien.

**C. Resolución real**: detectar ampliaciones artificiales (poca energía en altas frecuencias para los ppp declarados) y usar los ppp *efectivos*.

**D. Orientación 90°/180°** con el perfil de proyección o la asimetría de las letras.

### Orden sugerido
1. Entorno único (rápido, sin riesgo).
2. `muestras/` + `calibrar.py` (necesario para medir lo demás).
3. Altura de carácter + contraste local (la mayor ganancia).
4. Cambiar el percentil de nitidez, resolución real y orientación.
5. Recalibrar con las muestras reales.

## 3. PDF con texto OCR encima de la imagen (texto "doble")

El evaluador dibuja la página completa. Si la capa OCR es **invisible**, no se dibuja y no afecta. Si es **visible**, se pinta sobre el escaneo y contamina las métricas (tinta, nitidez, contraste).

- Quitar los objetos de texto antes de rasterizar una página clasificada como `escaneo`, para medir sólo la imagen (probado con pypdfium2 en una página de prueba).
- Avisar con un código `OCR_LAYER`.
- No usar la capa OCR existente como prueba de que se lee: puede venir mal reconocida.
- Cuidado: sellos o campos añadidos como texto real también se quitarían; para medir el escaneo es lo correcto.
- Falta comprobarlo con un archivo real que muestre el problema.

## 4. Comprobar la lectura con OCR

Idea: si un OCR puede leer la página, se da por buena.

- **GOT-OCR2.0 no conviene como juez.** Es un modelo generativo de ~580 M de parámetros: lento en CPU y puede completar o inventar texto plausible a partir de una imagen borrosa, es decir, "lee" lo que no se lee.
- **Mejor un OCR clásico pequeño con confianza:** RapidOCR (modelos PaddleOCR en ONNX, decenas de MB, CPU) o Tesseract. Devuelven una puntuación por línea o palabra.
- Regla propuesta: proporción de texto **detectado** que se reconoce con confianza alta. Sirve para detectar lo ilegible, no sólo para aprobar. Una sola palabra leída no basta.
- Usarlo sólo en los casos dudosos (`warning`), para no frenar todo.
- Ejecutarlo sobre la imagen sin la capa OCR (punto 3).
- Antes de decidir, comparar RapidOCR, Tesseract y GOT-OCR2.0 con las mismas muestras etiquetadas.

### Búsqueda del OCR más rápido (diciembre 2026)

- **Candidato principal:** RapidOCR + PP-OCRv6 tiny (ONNX, CPU). Unos 6 MB de modelos, incluye español. Sus autores lo dan como 3,9 veces más rápido que PP-OCRv5 mobile en CPU Intel Xeon.
- **Comparar contra:** Tesseract, que en una prueba de terceros fue mucho más rápido que PaddleOCR completo (0,36 s frente a ~10 s por página), pero no se comparó con PP-OCRv6 tiny.
- **Truco de velocidad:** detectar el texto y reconocer sólo una muestra de líneas (por ejemplo 15–20, incluidas las más pequeñas), no la página entera. Hay que medirlo.
- No hay una comparación pública fiable de todos en el mismo equipo: medir en esta Mac con las muestras.

## Estado (V2.1)

- Hecho: `.venv` único en la raíz, `Evaluador_Calidad_V2/`, RapidOCR + PP-OCRv6 tiny, se quita la capa de texto.
- Medido con páginas sintéticas: el OCR tarda ~0,6 s por página y es más tolerante que una persona.
- Pendiente: muestras reales y `calibrar.py`, altura de letra, resolución real, orientación 90°.
- V2.1: un solo puntaje de 1 a 100 y tres semáforos (verde ≥80, amarillo >50, rojo ≤50). Puntaje = 100 × legibilidad (lectura del OCR × cobertura) × (1 − pérdida por imagen, máx. 45 puntos). Cortado, sombras e inclinación son observaciones. Todo se ajusta con variables `CALIDAD_*` en `.env`.
- Los ppp bajos ya no rechazan si el texto se lee (51 ppp que se lee = verde); lo que resta son los reflejos y las zonas sobreexpuestas (`GLARE`).
- Pendiente: calibrar con escaneos reales (fotos, firmas y sellos bajan la cobertura).
