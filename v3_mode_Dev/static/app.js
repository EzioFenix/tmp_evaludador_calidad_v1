const zona = document.querySelector("#zona");
const entrada = document.querySelector("#entrada");
const lista = document.querySelector("#lista");
const cola = [];
let ocupado = false;

// Todo se escribe con textContent: los nombres y el texto leído vienen de documentos ajenos.
function crear(etiqueta, clase = "", texto = "") {
  const el = document.createElement(etiqueta);
  el.className = clase;
  el.textContent = texto;
  return el;
}

function seccion(titulo, contenido, abierta = false) {
  const caja = crear("details");
  caja.open = abierta;
  caja.append(crear("summary", "", titulo), contenido);
  return caja;
}

function tabla(cabeceras, filas) {
  const t = crear("table");
  const encabezado = t.insertRow();
  for (const c of cabeceras) encabezado.append(crear("th", "", c));
  for (const fila of filas) {
    const tr = t.insertRow();
    for (const celda of fila) tr.append(crear("td", "", celda ?? "–"));
  }
  return t;
}

function vistas(dev) {
  const caja = crear("div", "vistas");
  for (const v of dev.vistas) {
    const figura = crear("figure");
    const imagen = crear("img");
    imagen.src = v.imagen;
    imagen.alt = v.titulo;
    imagen.addEventListener("click", () => figura.classList.toggle("grande"));
    const pie = crear("figcaption");
    pie.append(crear("strong", "", v.titulo), crear("small", "", v.nota));
    figura.append(imagen, pie);
    caja.append(figura);
  }
  return caja;
}

function calculo(dev) {
  const caja = crear("div");
  if (dev.calculo) {
    const c = dev.calculo;
    caja.append(tabla(["paso", "valor"], [
      ["legibilidad (0 a 1)", c.legibilidad],
      ["calidad de imagen (0 a 1)", c.calidad_imagen],
      ["puntos sin contar la imagen", c.puntos_sin_imagen],
      ["puntos que resta la imagen", c.puntos_que_resta_la_imagen],
      ["tope", c.tope === null ? null : `${c.tope} (${c.tope_por})`],
      ["puntaje", c.puntaje],
    ]));
    caja.append(tabla(["nota", "valor (0 a 1)", "peso", "puntos que quita"],
      dev.notas.map((n) => [n.nota, n.valor, n.peso, n.resta])));
  }
  caja.append(crear("p", "", `Códigos: ${dev.codigos.join(", ") || "ninguno"}`));
  return caja;
}

function detalle(r) {
  const dev = r.dev;
  const caja = crear("div", "dev");
  if (dev.vistas) {
    caja.append(seccion("Visualizaciones", vistas(dev), true));
    caja.append(seccion("Cómo salió el puntaje", calculo(dev), true));
    caja.append(seccion(`Líneas leídas (${dev.lineas.length} de ${dev.detectadas})`,
      tabla(["#", "confianza", "texto"], dev.lineas.map((l) => [l.n, l.confianza, l.texto]))));
    caja.append(seccion("Tiempos", tabla(["paso", "ms"], dev.tiempos)));
    caja.append(seccion("Valores crudos", crear("pre", "", JSON.stringify(dev.valores, null, 2))));
  }
  caja.append(seccion("Log", crear("pre", "", dev.log.join("\n")), !dev.vistas));
  if (dev.vistas) {
    const descarga = crear("a", "", "Descargar informe JSON");
    descarga.href = URL.createObjectURL(new Blob([JSON.stringify(r, null, 2)], { type: "application/json" }));
    descarga.download = `${r.archivo || "informe"}.dev.json`;
    caja.append(descarga);
  }
  return caja;
}

function agregar(archivos) {
  for (const archivo of archivos) {
    const fila = crear("li", "espera");
    const cabeza = crear("div", "cabeza");
    const numero = crear("b", "", "…");
    const texto = crear("span", "", "Revisando…");
    const resumen = crear("div");
    resumen.append(crear("small", "", archivo.name), texto);
    cabeza.append(numero, resumen);
    fila.append(cabeza);
    lista.append(fila);
    cola.push({ archivo, fila, numero, texto });
  }
  procesar();
}

async function procesar() {
  if (ocupado) return;
  ocupado = true;
  while (cola.length) {
    const { archivo, fila, numero, texto } = cola.shift();
    const cuerpo = new FormData();
    cuerpo.append("archivo", archivo);
    try {
      const respuesta = await fetch("/api/evaluar", { method: "POST", body: cuerpo });
      const r = await respuesta.json();
      fila.className = (respuesta.ok && r.semaforo) || "gris";
      numero.textContent = r.puntaje ?? "–";
      texto.textContent = respuesta.ok ? `${r.texto} (${r.milisegundos} ms)` : r.detail;
      if (r.dev) fila.append(detalle(r));
    } catch (error) {
      fila.className = "gris";
      numero.textContent = "–";
      texto.textContent = error.message || "No se pudo revisar el archivo.";
    }
  }
  ocupado = false;
}

entrada.addEventListener("change", () => { agregar(entrada.files); entrada.value = ""; });
zona.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") entrada.click(); });
for (const tipo of ["dragenter", "dragover", "dragleave", "drop"]) {
  zona.addEventListener(tipo, (e) => {
    e.preventDefault();
    zona.classList.toggle("encima", tipo === "dragenter" || tipo === "dragover");
  });
}
zona.addEventListener("drop", (e) => agregar(e.dataTransfer.files));
