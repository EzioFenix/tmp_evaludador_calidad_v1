const zona = document.querySelector("#zona");
const entrada = document.querySelector("#entrada");
const lista = document.querySelector("#lista");
const cola = [];
let ocupado = false;

function crear(etiqueta, clase, texto) {
  const el = document.createElement(etiqueta);
  el.className = clase;
  el.textContent = texto;
  return el;
}

function agregar(archivos) {
  for (const archivo of archivos) {
    const fila = crear("li", "espera", "");
    const numero = crear("b", "", "…");
    const texto = crear("span", "", "Revisando…");
    const detalle = crear("div", "", "");
    detalle.append(crear("small", "", archivo.name), texto);
    fila.append(numero, detalle);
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
      if (!respuesta.ok) throw new Error(r.detail);
      fila.className = r.semaforo || "gris";
      numero.textContent = r.puntaje ?? "–";
      texto.textContent = r.texto;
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
