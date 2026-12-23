const zona = document.querySelector("#zona");
const entrada = document.querySelector("#entrada");
const lista = document.querySelector("#lista");
const cola = [];
let visto = null;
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
    if (/\.pdf$/i.test(archivo.name)) {
      const ver = crear("button", "", "Ver");
      ver.type = "button";
      ver.addEventListener("click", () => abrir(archivo));
      fila.append(ver);
      if (!visto) abrir(archivo);  // el primer PDF se muestra solo
    }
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

const visor = document.querySelector("#visor");
const hojas = document.querySelector("#hojas");
const filtros = document.querySelector("#filtros");
const quitar = document.querySelector("#quitar");
const aviso = document.querySelector("#aviso");
const original = document.querySelector("#original");
const limpia = document.querySelector("#limpia");
let pedido = 0;

function mostrar(marco, blob) {
  if (marco.src.startsWith("blob:")) URL.revokeObjectURL(marco.src);
  marco.src = blob ? URL.createObjectURL(blob) : "about:blank";
}

function abrir(archivo) {
  visto = archivo;
  hojas.hidden = false;
  document.body.classList.add("viendo");
  mostrar(original, new Blob([archivo], { type: "application/pdf" }));
  limpiar();
  visor.scrollIntoView({ behavior: "smooth" });
}

async function limpiar() {
  const turno = ++pedido;
  filtros.disabled = !quitar.checked;
  if (!visto) {
    aviso.textContent = "Sube un PDF arriba para comparar.";
    return;
  }
  document.querySelector("#titulo").textContent = quitar.checked ? "Sin texto doble" : "Sin cambios";
  aviso.textContent = "";
  if (!quitar.checked) return mostrar(limpia, new Blob([visto], { type: "application/pdf" }));
  mostrar(limpia, null);
  aviso.textContent = "Preparando la vista…";
  const cuerpo = new FormData();
  cuerpo.append("archivo", visto);
  try {
    const respuesta = await fetch(`/api/vista?modo=${filtros.querySelector(":checked").value}`, { method: "POST", body: cuerpo });
    if (!respuesta.ok) throw new Error((await respuesta.json()).detail);
    const blob = await respuesta.blob();
    if (turno !== pedido) return;  // ya se pidió otra
    mostrar(limpia, blob);
    aviso.textContent = "";
  } catch (error) {
    if (turno === pedido) aviso.textContent = error.message || "No se pudo preparar la vista.";
  }
}

quitar.addEventListener("change", limpiar);
filtros.addEventListener("change", limpiar);
limpiar();
